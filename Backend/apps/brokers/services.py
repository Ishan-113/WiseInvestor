"""Business services for broker catalog, connection lifecycle, sync, and audit."""
from __future__ import annotations

import hashlib
import logging
import secrets
import threading
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.views.decorators.debug import sensitive_variables

from apps.brokers.hosted_login import redeem_receipt
from apps.brokers.models import (
    Broker,
    BrokerAuthSession,
    BrokerConnectionEvent,
    UserBrokerAccount,
)
from common.exceptions import (
    BrokerIntegrationError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from common.utilities import encrypt_secret
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerSessionExpiredError,
)
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.brokers.hosted_login import HOSTED_ADAPTERS

STATE_CACHE_PREFIX = "wiseinvestor:broker_connect:"
DEFAULT_STATE_TTL_SECONDS = 600
logger = logging.getLogger(__name__)
_STATE_LOCK = threading.RLock()


def _claim_single_use_state(state: str) -> bool:
    """Atomically claim a valid single-use state token across threads and workers."""
    claim_key = f"{STATE_CACHE_PREFIX}claimed:{state}"
    state_key = f"{STATE_CACHE_PREFIX}{state}"
    with _STATE_LOCK:
        claimed = cache.add(claim_key, 1, timeout=_state_timeout())
        if not claimed:
            return False
        cache.delete(state_key)
        return True


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _state_timeout() -> int:
    return int(
        getattr(settings, "BROKER_AUTH_STATE_TTL_SECONDS", DEFAULT_STATE_TTL_SECONDS)
    )


def _user_organization_ids(user) -> list[int]:
    from apps.organizations.models import OrganizationMembership

    return list(
        OrganizationMembership.objects.filter(
            user=user, is_active=True, organization__is_active=True
        )
        .order_by("-is_default", "organization_id")
        .values_list("organization_id", flat=True)
    )


def _organization_scope_q(
    organization=None, *, include_unscoped: bool = True, standalone_only: bool = False
) -> Q:
    """Filter accounts by organization, optionally including legacy unscoped rows."""
    if organization is None:
        return Q(organization__isnull=True) if standalone_only else Q()
    if include_unscoped:
        return Q(organization=organization) | Q(organization__isnull=True)
    return Q(organization=organization)


def resolve_active_broker(
    user, broker_code: str, *, organization=None, include_inactive: bool = False
) -> Broker | None:
    """Resolve a broker, preferring a tenant override over the global catalog."""
    cleaned_code = (broker_code or "").strip()
    if not cleaned_code:
        return None

    base_qs = Broker.objects.filter(broker_code__iexact=cleaned_code)
    if not include_inactive:
        base_qs = base_qs.filter(is_active=True)

    if organization is not None:
        org_broker = base_qs.filter(organization=organization).order_by("id").first()
        if org_broker is not None:
            return org_broker
        return base_qs.filter(organization__isnull=True).order_by("id").first()

    for org_id in _user_organization_ids(user):
        org_broker = base_qs.filter(organization_id=org_id).order_by("id").first()
        if org_broker is not None:
            return org_broker
    return base_qs.filter(organization__isnull=True).order_by("id").first()


def list_catalog_for_user(
    user,
    *,
    organization=None,
    include_inactive: bool = False,
) -> list[Broker]:
    """Return global and tenant catalog rows, de-duplicated by broker code."""
    org_ids = [organization.id] if organization is not None else _user_organization_ids(user)
    qs = Broker.objects.filter(
        Q(organization__isnull=True) | Q(organization_id__in=org_ids)
    )
    if not include_inactive:
        qs = qs.filter(is_active=True, is_public=True)

    rows = list(
        qs.select_related("organization").order_by(
            "display_order", "broker_name", "id"
        )
    )
    preferred_org_ids = org_ids or []
    rank = {org_id: index for index, org_id in enumerate(preferred_org_ids)}

    chosen: dict[str, Broker] = {}
    for row in rows:
        code = row.broker_code.upper()
        current = chosen.get(code)
        if current is None:
            chosen[code] = row
            continue
        # Prefer an organization override; otherwise keep the first stable row.
        row_rank = rank.get(row.organization_id, len(rank))
        current_rank = rank.get(current.organization_id, len(rank))
        if row.organization_id is not None and current.organization_id is None:
            chosen[code] = row
        elif row.organization_id is not None and row_rank < current_rank:
            chosen[code] = row

    return sorted(
        chosen.values(),
        key=lambda item: (
            item.display_order,
            item.broker_name.lower(),
            item.broker_code,
        ),
    )


def get_account_limit(user, *, organization=None) -> dict[str, Any]:
    """Resolve the broker-account allowance from the user's active subscription."""
    from apps.subscriptions.models import UserSubscription

    now = _now()
    active_subscription = (
        UserSubscription.objects.filter(
            user=user,
            status=UserSubscription.Status.ACTIVE,
            end_date__gt=now,
            subscription_plan__is_active=True,
        )
        .select_related("subscription_plan")
        .order_by("-subscription_plan__max_broker_accounts", "-end_date")
        .first()
    )

    if active_subscription is not None:
        plan_code = active_subscription.subscription_plan.plan_code
        if plan_code == "FREE":
            max_accounts = 9999
        else:
            max_accounts = max(0, active_subscription.subscription_plan.max_broker_accounts)
        source = "SUBSCRIPTION"
    else:
        max_accounts = max(
            9999, int(getattr(settings, "BROKER_DEFAULT_MAX_ACCOUNTS", 9999))
        )
        plan_code = None
        source = "DEFAULT"

    used_accounts = (
        UserBrokerAccount.objects.filter(user=user)
        .exclude(status=UserBrokerAccount.Status.DISCONNECTED)
        .count()
    )
    return {
        "max_accounts": max_accounts,
        "used_accounts": used_accounts,
        "remaining_accounts": max(0, max_accounts - used_accounts),
        "can_connect": used_accounts < max_accounts,
        "plan_code": plan_code,
        "source": source,
    }


def _ensure_account_allowed(
    *,
    user,
    broker: Broker,
    broker_client_id: str,
    reconnect_account: UserBrokerAccount | None = None,
) -> None:
    if (
        reconnect_account is not None
        and reconnect_account.status != UserBrokerAccount.Status.DISCONNECTED
    ):
        return
    if reconnect_account is None and broker_client_id:
        existing = UserBrokerAccount.objects.filter(
            user=user,
            broker=broker,
            broker_client_id=broker_client_id,
        ).first()
        if (
            existing is not None
            and existing.status != UserBrokerAccount.Status.DISCONNECTED
        ):
            return
    limit = get_account_limit(user)
    if not limit["can_connect"]:
        raise ValidationError(
            message=(
                "Broker account limit reached. Disconnect an account or upgrade "
                "your plan to connect another broker."
            ),
            code="BROKER_ACCOUNT_LIMIT_REACHED",
        )


def _build_authorization_url(
    broker: Broker, state: str, *, api_key: str = ""
) -> str:
    adapter_cls = BrokerAdapterFactory.get_adapter_class(broker.broker_code)
    return adapter_cls.build_authorization_url(
        state=state,
        login_url=broker.login_url,
        api_key=api_key,
        configuration=broker.configuration,
    )


def _log_event(
    *,
    event_type: str,
    user,
    account: UserBrokerAccount | None = None,
    organization=None,
    detail: dict[str, Any] | None = None,
    actor=None,
    ip_address: str | None = None,
) -> BrokerConnectionEvent:
    return BrokerConnectionEvent.objects.create(
        user=user,
        user_broker_account=account,
        organization=organization,
        actor=actor or user,
        event_type=event_type,
        detail=detail or {},
        ip_address=ip_address or None,
    )


def get_zerodha_setup_info(
    *,
    user,
    request=None,
    account_id: int | None = None,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
) -> dict[str, Any]:
    """Return trusted callback URL, setup instructions, and user's Zerodha accounts."""
    from integrations.brokers.zerodha import ZerodhaBrokerAdapter

    broker = resolve_active_broker(
        user, "ZERODHA", organization=organization, include_inactive=True
    )
    callback_url = ""
    callback_url_configured = False
    callback_url_error = ""
    try:
        callback_url = ZerodhaBrokerAdapter.get_trusted_callback_url(
            request=request,
            configuration=broker.configuration if broker is not None else None,
        )
        callback_url_configured = True
    except BrokerConfigurationError as exc:
        callback_url_error = exc.message

    accounts_qs = (
        UserBrokerAccount.objects.select_related("broker", "organization")
        .filter(user=user, broker__broker_code__iexact="ZERODHA")
    )
    if organization is not None or standalone_only:
        accounts_qs = accounts_qs.filter(
            _organization_scope_q(
                organization,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )
    accounts = list(accounts_qs)
    for acc in accounts:
        refresh_account_session_status(acc)

    selected_account = None
    if account_id is not None:
        selected_account = get_account_for_user(
            user,
            account_id,
            organization=organization,
            include_unscoped=include_unscoped,
            standalone_only=standalone_only,
        )
        if selected_account.broker.broker_code.upper() != "ZERODHA":
            raise ValidationError(
                message="Selected broker account is not a Zerodha account.",
                code="INVALID_BROKER_ACCOUNT",
            )

    return {
        "broker": broker,
        "callback_url": callback_url,
        "callback_url_configured": callback_url_configured,
        "callback_url_error": callback_url_error,
        "developer_portal_url": "https://developers.kite.trade/",
        "docs_url": (
            broker.docs_url
            if broker is not None and broker.docs_url
            else "https://kite.trade/docs/connect/v3/"
        ),
        "accounts": accounts,
        "selected_account": selected_account,
    }


def save_zerodha_credentials(
    *,
    user,
    api_key: str,
    api_secret: str,
    account_id: int | None = None,
    account_alias: str = "",
    broker_client_id: str = "",
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    ip_address: str | None = None,
) -> UserBrokerAccount:
    """Encrypt and save per-user Kite Connect credentials on a UserBrokerAccount."""
    broker = resolve_active_broker(
        user, "ZERODHA", organization=organization, include_inactive=True
    )
    if broker is None:
        raise NotFoundError(
            message="Broker 'ZERODHA' not found.",
            code="BROKER_NOT_FOUND",
        )
    if not broker.is_active:
        raise ValidationError(
            message=f"Broker '{broker.broker_name}' is not active on this platform.",
            code="BROKER_INACTIVE",
        )
    if broker.organization_id is not None and (
        organization is None or broker.organization_id != organization.id
    ):
        raise PermissionDeniedError(
            message="Broker is not available in the active organization.",
            code="BROKER_ORGANIZATION_MISMATCH",
        )
    if not BrokerAdapterFactory.is_registered(broker.broker_code):
        raise ValidationError(
            message=f"Adapter for broker '{broker.broker_code}' is not enabled yet.",
            code="BROKER_ADAPTER_UNAVAILABLE",
        )

    cleaned_key = (api_key or "").strip()
    cleaned_secret = (api_secret or "").strip()
    if cleaned_key and any(ch.isspace() for ch in cleaned_key):
        raise ValidationError(
            message="API Key must contain no whitespace.",
            code="INVALID_BROKER_CREDENTIALS",
        )
    if cleaned_secret and any(ch.isspace() for ch in cleaned_secret):
        raise ValidationError(
            message="API Secret must contain no whitespace.",
            code="INVALID_BROKER_CREDENTIALS",
        )

    clean_alias = (account_alias or "").strip()[:100]
    clean_client_id = (broker_client_id or "").strip().upper()[:100]

    with transaction.atomic():
        account: UserBrokerAccount | None = None
        if account_id is not None:
            account = get_account_for_user(
                user,
                account_id,
                organization=organization,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
            account = UserBrokerAccount.objects.select_for_update().get(id=account.id)
            if account.broker.broker_code.upper() != "ZERODHA":
                raise ValidationError(
                    message="Credentials can only be updated on a Zerodha broker account.",
                    code="INVALID_BROKER_ACCOUNT",
                )
            if account.status == UserBrokerAccount.Status.DISCONNECTED:
                _ensure_account_allowed(
                    user=user,
                    broker=broker,
                    broker_client_id=account.broker_client_id,
                    reconnect_account=account,
                )
        elif clean_client_id:
            existing = (
                UserBrokerAccount.objects.select_for_update()
                .filter(user=user, broker=broker, broker_client_id=clean_client_id)
                .first()
            )
            if existing is not None:
                if (
                    organization is not None
                    and existing.organization_id is not None
                    and existing.organization_id != organization.id
                ) or (
                    standalone_only and existing.organization_id is not None
                ):
                    raise PermissionDeniedError(
                        message="Broker account does not belong to the active organization.",
                        code="BROKER_ORGANIZATION_MISMATCH",
                    )
                account = existing
                if account.status == UserBrokerAccount.Status.DISCONNECTED:
                    _ensure_account_allowed(
                        user=user,
                        broker=broker,
                        broker_client_id=clean_client_id,
                        reconnect_account=account,
                    )

        if account is None:
            _ensure_account_allowed(
                user=user,
                broker=broker,
                broker_client_id=clean_client_id,
            )
            fallback_org_ids = _user_organization_ids(user)
            resolved_org_id = (
                broker.organization_id
                or (organization.id if organization is not None else None)
                or (fallback_org_ids[0] if fallback_org_ids and broker.broker_code.upper() not in HOSTED_ADAPTERS else None)
            )
            primary_qs = UserBrokerAccount.objects.filter(user=user).exclude(
                status=UserBrokerAccount.Status.DISCONNECTED
            )
            if resolved_org_id is not None:
                primary_qs = primary_qs.filter(
                    Q(organization_id=resolved_org_id) | Q(organization__isnull=True)
                )
            account = UserBrokerAccount(
                user=user,
                broker=broker,
                organization_id=resolved_org_id,
                broker_client_id=(
                    clean_client_id or f"PENDING-{uuid.uuid4().hex[:12].upper()}"
                ),
                account_alias=clean_alias or "Zerodha Kite",
                status=UserBrokerAccount.Status.PENDING,
                is_primary=not primary_qs.exists(),
                sync_enabled=True,
            )
        else:
            if clean_alias:
                account.account_alias = clean_alias
            if clean_client_id and (
                not account.broker_client_id
                or account.broker_client_id.upper().startswith("PENDING-")
            ):
                conflict = (
                    UserBrokerAccount.objects.filter(
                        user=user, broker=broker, broker_client_id=clean_client_id
                    )
                    .exclude(id=account.id)
                    .exists()
                )
                if conflict:
                    raise ValidationError(
                        message=f"Zerodha client ID {clean_client_id} is already configured on another account.",
                        code="DUPLICATE_BROKER_ACCOUNT",
                    )
                account.broker_client_id = clean_client_id

        had_credentials = account.has_credentials
        if not had_credentials and (not cleaned_key or not cleaned_secret):
            raise ValidationError(
                message="Both API Key and API Secret are required when configuring Zerodha credentials.",
                code="INVALID_BROKER_CREDENTIALS",
            )

        credentials_changed = account.update_encrypted_credentials(
            api_key=cleaned_key, api_secret=cleaned_secret
        )
        account.sync_enabled = True
        account.save()

        if credentials_changed:
            BrokerAuthSession.objects.filter(
                user_broker_account=account,
                authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
            ).update(authentication_status=BrokerAuthSession.AuthStatus.EXPIRED)

        _log_event(
            event_type=(
                BrokerConnectionEvent.EventType.CREDENTIALS_UPDATED
                if credentials_changed
                else BrokerConnectionEvent.EventType.SETTINGS_UPDATED
            ),
            user=user,
            account=account,
            organization=account.organization,
            detail={
                "broker_code": broker.broker_code,
                "credential_version": account.credential_version,
                "masked_api_key": account.masked_api_key,
                "is_replacement": had_credentials and credentials_changed,
                "credentials_preserved": had_credentials and not credentials_changed,
            },
            ip_address=ip_address,
        )
        account._credentials_preserved = had_credentials and not credentials_changed
    return account


def _broker_session_reference(account: UserBrokerAccount) -> str:
    """Identify an encrypted session generation without retaining a token in OAuth state."""
    return hashlib.sha256((account.access_token_encrypted or "").encode("utf-8")).hexdigest()


def initiate_broker_connection(
    *,
    user,
    broker_code: str,
    account_id: int | None = None,
    account_alias: str = "",
    broker_client_id: str = "",
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    reconnect_account: UserBrokerAccount | None = None,
    request=None,
    ip_address: str | None = None,
) -> dict[str, Any]:
    """Create a single-use state token and broker authorization URL."""
    broker = resolve_active_broker(
        user, broker_code, organization=organization, include_inactive=True
    )
    if broker is None:
        raise NotFoundError(
            message=f"Broker '{broker_code}' not found.",
            code="BROKER_NOT_FOUND",
        )
    if not broker.is_active:
        raise ValidationError(
            message=f"Broker '{broker.broker_name}' is not active on this platform.",
            code="BROKER_INACTIVE",
        )
    if broker.organization_id is not None and (
        organization is None or broker.organization_id != organization.id
    ):
        raise PermissionDeniedError(
            message="Broker is not available in the active organization.",
            code="BROKER_ORGANIZATION_MISMATCH",
        )
    if broker.effective_connection_mode == Broker.ConnectionMode.CREDENTIALS:
        raise ValidationError(
            message=f"Broker '{broker.broker_name}' uses direct credential authentication.",
            code="INVALID_CONNECTION_MODE",
        )
    if not BrokerAdapterFactory.is_registered(broker.broker_code):
        raise ValidationError(
            message=f"Adapter for broker '{broker.broker_code}' is not enabled yet.",
            code="BROKER_ADAPTER_UNAVAILABLE",
        )
    adapter_cls = BrokerAdapterFactory.get_adapter_class(broker.broker_code)
    if not adapter_cls.is_configured(broker.configuration):
        issues: list[str] = []
        validator = getattr(adapter_cls, "validate_configuration", None)
        if callable(validator):
            valid, detected = validator(broker.configuration)
            if not valid and isinstance(detected, list):
                issues = detected
        if issues:
            logger.warning(
                "Broker %s configuration validation failed: %s",
                broker.broker_code,
                "; ".join(issues),
            )
            raise BrokerConfigurationError(
                message=(
                    f"{broker.broker_name} is missing or has invalid runtime API configuration: "
                    + " ".join(issues)
                ),
                code="BROKER_NOT_CONFIGURED",
            )
        raise BrokerConfigurationError(
            message=f"{broker.broker_name} is missing required runtime API configuration.",
            code="BROKER_NOT_CONFIGURED",
        )

    if reconnect_account is None and account_id is not None:
        reconnect_account = get_account_for_user(
            user,
            account_id,
            organization=organization,
            include_unscoped=include_unscoped,
            standalone_only=standalone_only,
        )
        if reconnect_account.broker.broker_code.upper() != broker.broker_code.upper():
            raise ValidationError(
                message="Selected broker account does not match the requested broker.",
                code="INVALID_BROKER_ACCOUNT",
            )

    from integrations.brokers.upstox_personal import is_personal_upstox
    if is_personal_upstox(reconnect_account):
        raise ValidationError(message="Reconnect this local personal Upstox account through its own API app setup.",code="UPSTOX_PERSONAL_FLOW_REQUIRED")

    clean_client_id = broker_client_id.strip()
    if (
        not clean_client_id
        and reconnect_account is not None
        and reconnect_account.broker_client_id
        and not reconnect_account.broker_client_id.upper().startswith("PENDING-")
    ):
        clean_client_id = reconnect_account.broker_client_id.strip()

    _ensure_account_allowed(
        user=user,
        broker=broker,
        broker_client_id=clean_client_id,
        reconnect_account=reconnect_account,
    )

    account_api_key = ""
    if broker.broker_code.upper() == "ZERODHA":
        if reconnect_account is None or not reconnect_account.has_credentials:
            raise ValidationError(
                message="Save your Kite Connect API Key and API Secret before connecting Zerodha.",
                code="BROKER_CREDENTIALS_REQUIRED",
            )
        # Validate trusted callback configuration before issuing OAuth state.
        adapter_cls.get_trusted_callback_url(
            request=request, configuration=broker.configuration
        )
        account_api_key = reconnect_account.get_api_key()

    state_token = secrets.token_urlsafe(32)
    payload = {
        "user_id": user.id,
        "broker_id": broker.id,
        "broker_code": broker.broker_code,
        "organization_id": broker.organization_id
        or (organization.id if organization is not None else None),
        "broker_account_id": reconnect_account.id if reconnect_account is not None else None,
        "reconnect_account_id": reconnect_account.id if reconnect_account is not None else None,
        "credential_version": (
            reconnect_account.credential_version if reconnect_account is not None else None
        ),
        "session_reference": (
            _broker_session_reference(reconnect_account) if reconnect_account is not None else None
        ),
        "account_alias": (
            account_alias.strip()
            or (reconnect_account.account_alias if reconnect_account is not None else "")
        )[:100],
        "broker_client_id": clean_client_id[:100],
        "created_at": _now().isoformat(),
    }
    cache.set(f"{STATE_CACHE_PREFIX}{state_token}", payload, timeout=_state_timeout())

    _log_event(
        event_type=BrokerConnectionEvent.EventType.CONNECTION_INITIATED,
        user=user,
        account=reconnect_account,
        organization=organization,
        detail={
            "broker_code": broker.broker_code,
            "account_alias": payload["account_alias"],
            "broker_client_id_present": bool(clean_client_id),
            "is_reconnect": bool(
                reconnect_account is not None
                and reconnect_account.last_authenticated_at is not None
            ),
            "credential_version": payload["credential_version"],
        },
        ip_address=ip_address,
    )

    return {
        "broker_id": broker.id,
        "broker_code": broker.broker_code,
        "broker_name": broker.broker_name,
        "account_id": reconnect_account.id if reconnect_account is not None else None,
        "credential_version": payload["credential_version"],
        "connection_mode": broker.effective_connection_mode,
        "adapter_ready": broker.adapter_ready,
        "state": state_token,
        "authorization_url": _build_authorization_url(
            broker, state_token, api_key=account_api_key
        ),
        "expires_in_seconds": _state_timeout(),
    }


def _resolve_callback_broker(payload: dict[str, Any]) -> Broker:
    broker_id = payload.get("broker_id")
    if broker_id:
        broker = (
            Broker.objects.select_related("organization")
            .filter(id=broker_id)
            .first()
        )
        if broker is not None:
            return broker
    broker_code = payload.get("broker_code", "")
    broker = (
        Broker.objects.select_related("organization")
        .filter(broker_code__iexact=broker_code)
        .order_by("organization_id", "id")
        .first()
    )
    if broker is None:
        raise NotFoundError(
            message=f"Broker '{broker_code}' not found.",
            code="BROKER_NOT_FOUND",
        )
    return broker


def broker_session_matches(current: UserBrokerAccount, observed: UserBrokerAccount) -> bool:
    """True if a broker response still belongs to the current connected session."""
    return (
        current.is_connected
        and current.status == UserBrokerAccount.Status.CONNECTED
        and current.credential_version == observed.credential_version
        and current.access_token_encrypted == observed.access_token_encrypted
    )


def mark_account_sync_failed(account: UserBrokerAccount, *, reason: str, ip_address: str | None = None) -> bool:
    """Do not attach failures from retired sessions to a new broker connection."""
    with transaction.atomic():
        current = UserBrokerAccount.objects.select_for_update().get(pk=account.pk)
        if not broker_session_matches(current, account):
            return False
        current.mark_sync_failure(reason=reason)
        current.save(update_fields=["last_sync_status", "last_sync_error", "updated_at"])
        _log_event(
            event_type=BrokerConnectionEvent.EventType.SYNC_FAILED,
            user=current.user,
            account=current,
            organization=current.organization,
            detail={"broker_code": current.broker.broker_code},
            ip_address=ip_address,
        )
    return True


def mark_account_session_expired(
    account: UserBrokerAccount,
    *,
    reason: str = "Broker session expired. Reconnect to continue.",
    code: str = "BROKER_SESSION_EXPIRED",
    sync_failure_reason: str = "",
) -> bool:
    """Expire only the session that actually failed, not a newer connection."""
    with transaction.atomic():
        current = UserBrokerAccount.objects.select_for_update().get(pk=account.pk)
        if not broker_session_matches(current, account):
            return False
        current.mark_reconnect_required(reason=reason, code=code)
        fields = ["status", "status_changed_at", "last_error", "last_error_code", "updated_at"]
        if sync_failure_reason:
            current.mark_sync_failure(reason=sync_failure_reason)
            fields.extend(["last_sync_status", "last_sync_error"])
        current.save(update_fields=fields)
        BrokerAuthSession.objects.filter(
            user_broker_account=current,
            authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
        ).update(authentication_status=BrokerAuthSession.AuthStatus.EXPIRED)
        _log_event(
            event_type=BrokerConnectionEvent.EventType.STATUS_CHANGED,
            user=current.user,
            account=current,
            organization=current.organization,
            detail={"status": current.status, "reason": code},
        )
    return True


def refresh_account_session_status(account: UserBrokerAccount) -> None:
    """Persist local expiry conditionally and reload the account if it changed."""
    if account.status == UserBrokerAccount.Status.CONNECTED and account.is_token_expired:
        mark_account_session_expired(account)
        account.refresh_from_db()


def complete_broker_callback(
    *,
    user,
    broker_code: str = "",
    state: str = "",
    request_token: str = "",
    client_id: str = "",
    account_alias: str = "",
    callback_status: str = "",
    action: str = "",
    error: str = "",
    error_message: str = "",
    organization=None,
    ip_address: str | None = None,
) -> UserBrokerAccount:
    """Exchange an authorization callback, encrypt tokens, and persist the account."""
    state_payload = None
    state_broker: Broker | None = None
    reconnect_account_id: int | None = None
    state_credential_version: int | None = None
    state_session_reference: str | None = None
    state_organization_id: int | None = None
    expected_client_id = ""
    reconnect_target: UserBrokerAccount | None = None
    callback_failure_audited = False

    def safe_bound_account() -> UserBrokerAccount | None:
        if (
            not isinstance(state_payload, dict)
            or state_payload.get("user_id") != user.id
        ):
            return None
        account_id = state_payload.get("broker_account_id") or state_payload.get(
            "reconnect_account_id"
        )
        try:
            account_id = int(account_id)
        except (TypeError, ValueError):
            return None
        query = UserBrokerAccount.objects.filter(id=account_id, user=user)
        bound_broker_id = state_payload.get("broker_id")
        if bound_broker_id is not None:
            query = query.filter(broker_id=bound_broker_id)
        account = query.select_related("broker", "organization").first()
        if account is None:
            return None
        state_org_id = state_payload.get("organization_id")
        if (
            state_org_id is not None
            and account.organization_id is not None
            and account.organization_id != state_org_id
        ):
            return None
        if (
            organization is not None
            and account.organization_id is not None
            and account.organization_id != organization.id
        ):
            return None
        return account

    def record_callback_failure(
        failure_code: str,
        *,
        account: UserBrokerAccount | None = None,
        broker: Broker | None = None,
    ) -> None:
        nonlocal callback_failure_audited
        if callback_failure_audited:
            return
        audit_account = account or safe_bound_account()
        audit_broker = broker or state_broker
        detail = {"failure_code": failure_code}
        if audit_broker is not None:
            detail["broker_code"] = audit_broker.broker_code
        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_FAILED,
            user=user,
            account=audit_account,
            organization=(
                audit_account.organization if audit_account is not None else organization
            ),
            detail=detail,
            ip_address=ip_address,
        )
        callback_failure_audited = True

    if state:
        state_payload = cache.get(f"{STATE_CACHE_PREFIX}{state}")
        if not isinstance(state_payload, dict):
            record_callback_failure("INVALID_BROKER_STATE")
            raise ValidationError(
                message="Invalid or expired broker connection state.",
                code="INVALID_BROKER_STATE",
            )
        if state_payload.get("user_id") != user.id:
            record_callback_failure("BROKER_STATE_MISMATCH")
            raise PermissionDeniedError(
                message="Broker connection state does not belong to the current user.",
                code="BROKER_STATE_MISMATCH",
            )
        try:
            state_broker = _resolve_callback_broker(state_payload)
        except NotFoundError:
            record_callback_failure("BROKER_NOT_FOUND")
            raise
        if (
            broker_code
            and broker_code.strip().upper() != state_broker.broker_code.upper()
        ):
            record_callback_failure("BROKER_CODE_MISMATCH")
            raise ValidationError(
                message="Broker connection state does not match the requested broker.",
                code="BROKER_CODE_MISMATCH",
            )
        state_organization_id = (
            state_broker.organization_id or state_payload.get("organization_id")
        )
        if (
            organization is not None
            and state_organization_id is not None
            and organization.id != state_organization_id
        ):
            record_callback_failure("BROKER_ORGANIZATION_MISMATCH")
            raise PermissionDeniedError(
                message="Broker connection state does not match the active organization.",
                code="BROKER_ORGANIZATION_MISMATCH",
            )
        broker_code = state_broker.broker_code
        if broker_code.upper() in HOSTED_ADAPTERS and (
            (organization.id if organization is not None else None) != state_organization_id
        ):
            record_callback_failure("BROKER_ORGANIZATION_MISMATCH")
            raise PermissionDeniedError(
                message="Broker connection state does not match the active organization.",
                code="BROKER_ORGANIZATION_MISMATCH",
            )
        account_alias = account_alias or state_payload.get("account_alias", "")
        expected_client_id = state_payload.get("broker_client_id", "")
        client_id = client_id or expected_client_id
        reconnect_account_id = (
            state_payload.get("broker_account_id")
            or state_payload.get("reconnect_account_id")
        )
        state_credential_version = state_payload.get("credential_version")
        state_session_reference = state_payload.get("session_reference")
        if state_broker.organization is not None:
            organization = state_broker.organization
        elif organization is None and state_organization_id is not None:
            from apps.organizations.models import Organization

            organization = Organization.objects.filter(
                id=state_organization_id, is_active=True
            ).first()

        if state_broker.broker_code.upper() == "ZERODHA" and reconnect_account_id is None:
            record_callback_failure("INVALID_BROKER_STATE")
            raise ValidationError(
                message="Invalid Zerodha connection state: missing broker account binding.",
                code="INVALID_BROKER_STATE",
            )

        if reconnect_account_id is not None:
            reconnect_target = UserBrokerAccount.objects.filter(
                id=reconnect_account_id, user=user, broker=state_broker
            ).first()
            if reconnect_target is None:
                record_callback_failure("BROKER_ACCOUNT_NOT_FOUND")
                raise NotFoundError(
                    message="Broker account bound to this connection state was not found.",
                    code="BROKER_ACCOUNT_NOT_FOUND",
                )
            if (
                organization is not None
                and reconnect_target.organization_id is not None
                and reconnect_target.organization_id != organization.id
            ):
                record_callback_failure("BROKER_ORGANIZATION_MISMATCH")
                raise PermissionDeniedError(
                    message="Broker account does not belong to the active organization.",
                    code="BROKER_ORGANIZATION_MISMATCH",
                )
            if (
                state_credential_version is not None
                and reconnect_target.credential_version != state_credential_version
            ):
                record_callback_failure(
                    "BROKER_CREDENTIALS_CHANGED", account=reconnect_target
                )
                raise ValidationError(
                    message="Broker credentials or connection changed after login started. Please initiate connection again.",
                    code="BROKER_CREDENTIALS_CHANGED",
                )
            if (
                state_broker.broker_code.upper() == "ZERODHA"
                and not reconnect_target.has_credentials
            ):
                record_callback_failure(
                    "BROKER_CREDENTIALS_REQUIRED", account=reconnect_target
                )
                raise ValidationError(
                    message="Zerodha credentials are missing for this account.",
                    code="BROKER_CREDENTIALS_REQUIRED",
                )

        # State tokens are single-use: atomically claim before exchanging the token.
        if not _claim_single_use_state(state):
            record_callback_failure("INVALID_BROKER_STATE")
            raise ValidationError(
                message="Invalid or expired broker connection state.",
                code="INVALID_BROKER_STATE",
            )
        if reconnect_target is not None and state_session_reference != _broker_session_reference(reconnect_target):
            record_callback_failure("BROKER_CREDENTIALS_CHANGED", account=reconnect_target)
            raise ValidationError(
                message="Broker credentials or connection changed after login started. Please initiate connection again.",
                code="BROKER_CREDENTIALS_CHANGED",
            )
    elif not getattr(settings, "BROKER_ALLOW_STATELESS_CALLBACK", False):
        record_callback_failure("MISSING_BROKER_STATE")
        raise ValidationError(
            message="A valid broker connection state is required.",
            code="MISSING_BROKER_STATE",
        )

    if not broker_code:
        record_callback_failure("MISSING_BROKER_CODE")
        raise ValidationError(
            message="Either `state` or `broker_code` is required.",
            code="MISSING_BROKER_CODE",
        )

    try:
        broker = (
            state_broker
            if state_broker is not None
            else resolve_active_broker(
                user, broker_code, organization=organization, include_inactive=False
            )
        )
    except Exception:
        record_callback_failure("BROKER_NOT_FOUND", account=reconnect_target)
        raise
    if broker is None:
        record_callback_failure("BROKER_NOT_FOUND")
        raise NotFoundError(
            message=f"Active broker '{broker_code}' not found.",
            code="BROKER_NOT_FOUND",
        )
    if not broker.is_active:
        record_callback_failure("BROKER_INACTIVE", account=reconnect_target, broker=broker)
        raise ValidationError(
            message=f"Broker '{broker.broker_name}' is not active.",
            code="BROKER_INACTIVE",
        )

    if reconnect_target is None and reconnect_account_id is not None:
        reconnect_target = UserBrokerAccount.objects.filter(
            id=reconnect_account_id, user=user, broker=broker
        ).first()
    from integrations.brokers.upstox_personal import is_personal_upstox
    if is_personal_upstox(reconnect_target):
        raise ValidationError(message="This personal Upstox account requires its own API app setup.",code="UPSTOX_PERSONAL_FLOW_REQUIRED")
    if reconnect_target is not None:
        if (
            organization is not None
            and reconnect_target.organization_id is not None
            and reconnect_target.organization_id != organization.id
        ):
            record_callback_failure(
                "BROKER_ORGANIZATION_MISMATCH", broker=broker
            )
            raise PermissionDeniedError(
                message="Broker account does not belong to the active organization.",
                code="BROKER_ORGANIZATION_MISMATCH",
            )
        if (
            reconnect_target.broker_client_id
            and not reconnect_target.broker_client_id.upper().startswith("PENDING-")
        ):
            expected_client_id = reconnect_target.broker_client_id

    if expected_client_id.upper().startswith("PENDING-"):
        expected_client_id = ""
    if (client_id or "").strip().upper().startswith("PENDING-"):
        client_id = ""

    cb_status = (callback_status or "").strip().lower()
    cb_action = (action or "").strip().lower()
    cb_error = (error or error_message or "").strip()
    if (
        cb_status in {"error", "failed", "failure", "cancelled", "canceled"}
        or cb_action == "cancel"
        or cb_error
    ):
        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_FAILED,
            user=user,
            account=reconnect_target,
            organization=(
                reconnect_target.organization
                if reconnect_target is not None
                else organization
            ),
            detail={
                "broker_code": broker.broker_code,
                "failure_code": "BROKER_AUTHORIZATION_FAILED",
            },
            ip_address=ip_address,
        )
        callback_failure_audited = True
        raise BrokerIntegrationError(
            message="Broker authorization was cancelled or declined by provider.",
            code="BROKER_AUTHORIZATION_FAILED",
            status_code=400,
        )

    if broker.broker_code.upper() == "ZERODHA" and (
        reconnect_target is None or not reconnect_target.has_credentials
    ):
        record_callback_failure(
            "BROKER_CREDENTIALS_REQUIRED", account=reconnect_target, broker=broker
        )
        raise ValidationError(
            message="Save your Kite Connect API Key and API Secret before connecting Zerodha.",
            code="BROKER_CREDENTIALS_REQUIRED",
        )

    try:
        adapter = BrokerAdapterFactory.get_adapter_for_code(
            broker.broker_code,
            client_id=(
                ""
                if reconnect_target is None
                or reconnect_target.broker_client_id.upper().startswith("PENDING-")
                else reconnect_target.broker_client_id
            ),
            api_key=reconnect_target.get_api_key() if reconnect_target is not None else "",
            api_secret=(
                reconnect_target.get_api_secret() if reconnect_target is not None else ""
            ),
            configuration=broker.configuration,
        )
    except Exception:
        record_callback_failure(
            "BROKER_CONFIGURATION_ERROR", account=reconnect_target, broker=broker
        )
        raise
    if broker.broker_code.upper() in HOSTED_ADAPTERS:
        try:
            request_token = redeem_receipt(state=state, receipt=request_token)
        except ValidationError as exc:
            record_callback_failure(exc.code, account=reconnect_target, broker=broker)
            raise
    try:
        auth_result = adapter.authenticate(
            user,
            {
                "request_token": request_token,
                "client_id": client_id,
                "expected_client_id": expected_client_id,
                "state": state,
                "callback_status": callback_status,
                "action": action,
                "error": error,
                "error_message": error_message,
            },
        )
    except BrokerIntegrationError as exc:
        record_callback_failure(
            exc.code or "BROKER_AUTHENTICATION_FAILED",
            account=reconnect_target,
            broker=broker,
        )
        raise
    except Exception as exc:  # noqa: BLE001 - provider errors are normalized
        record_callback_failure(
            "BROKER_AUTHENTICATION_FAILED",
            account=reconnect_target,
            broker=broker,
        )
        raise BrokerIntegrationError(
            message="Broker authorization failed. Please try again.",
            code="BROKER_AUTHENTICATION_FAILED",
        ) from exc

    if (
        reconnect_target is not None
        and reconnect_target.broker_client_id
        and not reconnect_target.broker_client_id.upper().startswith("PENDING-")
        and auth_result.client_id
        and auth_result.client_id.strip().upper()
        != reconnect_target.broker_client_id.strip().upper()
    ):
        record_callback_failure(
            "BROKER_IDENTITY_MISMATCH",
            account=reconnect_target,
            broker=broker,
        )
        raise ValidationError(
            message="Authenticated broker user does not match the linked account.",
            code="BROKER_IDENTITY_MISMATCH",
        )

    resolved_client_id = (
        (auth_result.client_id or client_id or "").strip()
        or f"{broker.broker_code}-{user.id}"
    )
    token_ref = hashlib.sha256(
        auth_result.access_token.encode("utf-8")
    ).hexdigest()[:24]
    was_reconnect = False

    with transaction.atomic():
        account = None
        if reconnect_account_id is not None:
            reconnect_qs = UserBrokerAccount.objects.select_for_update().filter(
                id=reconnect_account_id, user=user, broker=broker
            )
            account = reconnect_qs.first()
            if account is None:
                raise NotFoundError(
                    message="Broker account bound to this connection state was not found.",
                    code="BROKER_ACCOUNT_NOT_FOUND",
                )
            if (
                organization is not None
                and account.organization_id is not None
                and account.organization_id != organization.id
            ):
                raise PermissionDeniedError(
                    message="Broker account does not belong to the active organization.",
                    code="BROKER_ORGANIZATION_MISMATCH",
                )
            if (
                (state_credential_version is not None
                 and account.credential_version != state_credential_version)
                or state_session_reference != _broker_session_reference(account)
            ):
                raise ValidationError(
                    message="Broker credentials or connection changed after login started. Please initiate connection again.",
                    code="BROKER_CREDENTIALS_CHANGED",
                )
        if account is None:
            account = (
                UserBrokerAccount.objects.select_for_update()
                .filter(
                    user=user,
                    broker=broker,
                    broker_client_id=resolved_client_id,
                )
                .first()
            )
        if is_personal_upstox(account):
            raise ValidationError(message="Hosted OAuth cannot replace a local personal account.",code="UPSTOX_PERSONAL_FLOW_REQUIRED")
        if account is not None and broker.broker_code.upper() in HOSTED_ADAPTERS and (
            account.organization_id != state_organization_id
        ):
            raise PermissionDeniedError(
                message="This broker account is linked under another organization.",
                code="BROKER_ORGANIZATION_MISMATCH",
            )
        if account is None or account.status == UserBrokerAccount.Status.DISCONNECTED:
            limit = get_account_limit(user)
            if not limit["can_connect"]:
                raise ValidationError(
                    message=(
                        "Broker account limit reached. Disconnect an account or "
                        "upgrade your plan to connect another broker."
                    ),
                    code="BROKER_ACCOUNT_LIMIT_REACHED",
                )
        if account is None:
            fallback_org_ids = _user_organization_ids(user)
            resolved_org_id = (
                broker.organization_id
                or state_organization_id
                or (organization.id if organization is not None else None)
                or (fallback_org_ids[0] if fallback_org_ids else None)
            )
            account = UserBrokerAccount(
                user=user,
                broker=broker,
                organization_id=resolved_org_id,
                broker_client_id=resolved_client_id,
                status=UserBrokerAccount.Status.PENDING,
            )
            primary_qs = UserBrokerAccount.objects.filter(user=user).exclude(
                status=UserBrokerAccount.Status.DISCONNECTED
            )
            if resolved_org_id is not None:
                primary_qs = primary_qs.filter(
                    Q(organization_id=resolved_org_id) | Q(organization__isnull=True)
                )
            account.is_primary = not primary_qs.exists()
        else:
            if (
                not account.broker_client_id
                or account.broker_client_id.upper().startswith("PENDING-")
            ):
                existing = (
                    UserBrokerAccount.objects.select_for_update()
                    .filter(user=user, broker=broker, broker_client_id=resolved_client_id)
                    .exclude(pk=account.pk)
                    .first()
                )
                if existing is not None:
                    # A removed Zerodha link still owns its identity and order history.
                    # Only a fresh broker-confirmed login from a new pending row
                    # can restore that same owner's removed link in the same scope.
                    reusable = (
                        broker.broker_code == "ZERODHA"
                        and bool((auth_result.client_id or "").strip())
                        and account.status == UserBrokerAccount.Status.PENDING
                        and account.is_connected is False
                        and account.last_authenticated_at is None
                        and account.has_credentials
                        and state_credential_version is not None
                        and existing.organization_id == account.organization_id == state_organization_id
                        and existing.is_removed_from_connections
                        and not existing.is_connected
                        and not existing.api_key_encrypted and not existing.api_secret_encrypted
                        and not existing.access_token_encrypted and not existing.refresh_token_encrypted
                    )
                    if not reusable:
                        raise ValidationError(
                            message="This broker account is already linked. Reconnect the existing account instead.",
                            code="DUPLICATE_BROKER_ACCOUNT",
                        )

                    existing.api_key_encrypted = account.api_key_encrypted
                    existing.api_secret_encrypted = account.api_secret_encrypted
                    existing.credential_version += 1
                    existing.credentials_configured_at = account.credentials_configured_at
                    existing.is_primary = account.is_primary or existing.is_primary
                    existing.last_sync_at = None
                    existing.last_sync_status = UserBrokerAccount.SyncStatus.NEVER
                    existing.last_sync_error = ""

                    account.mark_disconnected()
                    account.api_key_encrypted = ""
                    account.api_secret_encrypted = ""
                    account.credential_version += 1
                    account.credentials_configured_at = None
                    account.token_expiry = None
                    account.metadata = {**(account.metadata or {}), account.REMOVED_CONNECTION_KEY: True}
                    account.save()
                    account = existing
                else:
                    account.broker_client_id = resolved_client_id

            was_reconnect = account.last_authenticated_at is not None
            if (
                account.status == UserBrokerAccount.Status.DISCONNECTED
                and not UserBrokerAccount.objects.filter(user=user, is_primary=True)
                .exclude(id=account.id)
                .exclude(status=UserBrokerAccount.Status.DISCONNECTED)
                .exists()
            ):
                account.is_primary = True

        effective_alias = (account_alias or account.account_alias or "").strip()[:100]
        if not effective_alias:
            effective_alias = f"{broker.broker_code}-{resolved_client_id}"[:100]

        account.mark_connected(
            access_token=auth_result.access_token,
            refresh_token=auth_result.refresh_token,
            expires_at=auth_result.expires_at,
            account_alias=effective_alias,
        )
        account.sync_enabled = True
        if auth_result.profile_metadata:
            existing_meta = dict(account.metadata or {})
            existing_meta["profile"] = auth_result.profile_metadata
            account.metadata = existing_meta
        account.save()

        BrokerAuthSession.objects.create(
            user_broker_account=account,
            session_date=_now().date(),
            authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
            token_reference=token_ref,
            expires_at=auth_result.expires_at,
        )

        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_SUCCEEDED,
            user=user,
            account=account,
            organization=account.organization,
            detail={"broker_code": broker.broker_code},
            ip_address=ip_address,
        )
        _log_event(
            event_type=(
                BrokerConnectionEvent.EventType.ACCOUNT_RECONNECTED
                if was_reconnect
                else BrokerConnectionEvent.EventType.ACCOUNT_CONNECTED
            ),
            user=user,
            account=account,
            organization=account.organization,
            detail={
                "broker_code": broker.broker_code,
                "account_alias": account.account_alias,
            },
            ip_address=ip_address,
        )

    account._was_reconnect = was_reconnect  # transient hint for API messaging
    return account


@sensitive_variables()
def connect_with_credentials(
    *,
    user,
    broker_code: str,
    access_token: str,
    personal_oauth: dict | None = None,
    dhan_consent_expires_at: datetime | None = None,
    groww_approval: tuple[str, str, datetime] | None = None,
    account_id: int | None = None,
    account_alias: str = "",
    broker_client_id: str = "",
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    ip_address: str | None = None,
) -> UserBrokerAccount:
    """Verify and connect a CREDENTIALS-mode broker (e.g. DhanHQ) using user credentials."""
    broker = resolve_active_broker(
        user, broker_code, organization=organization, include_inactive=True
    )
    if broker is None:
        raise NotFoundError(
            message=f"Broker '{broker_code}' not found.",
            code="BROKER_NOT_FOUND",
        )
    if not broker.is_active:
        raise ValidationError(
            message=f"Broker '{broker.broker_name}' is not active on this platform.",
            code="BROKER_INACTIVE",
        )
    if broker.organization_id is not None and (
        organization is None or broker.organization_id != organization.id
    ):
        raise PermissionDeniedError(
            message="Broker is not available in the active organization.",
            code="BROKER_ORGANIZATION_MISMATCH",
        )
    if broker.effective_connection_mode != Broker.ConnectionMode.CREDENTIALS:
        raise ValidationError(
            message=f"Broker '{broker.broker_name}' uses OAuth redirect authorization.",
            code="INVALID_CONNECTION_MODE",
        )
    if not BrokerAdapterFactory.is_registered(broker.broker_code):
        raise ValidationError(
            message=f"Adapter for broker '{broker.broker_code}' is not enabled yet.",
            code="BROKER_ADAPTER_UNAVAILABLE",
        )
    adapter_cls = BrokerAdapterFactory.get_adapter_class(broker.broker_code)
    if not adapter_cls.is_configured(broker.configuration):
        valid, issues = (
            adapter_cls.validate_configuration(broker.configuration)
            if hasattr(adapter_cls, "validate_configuration")
            else (False, [])
        )
        detail = (" " + " ".join(issues)) if not valid and issues else ""
        raise BrokerConfigurationError(
            message=f"{broker.broker_name} runtime configuration is invalid.{detail}",
            code="BROKER_NOT_CONFIGURED",
        )

    if broker.broker_code == "GROWW" and (broker.organization_id is None or not broker_client_id.strip()):
        raise ValidationError(message="Select an organization and enter your Groww client ID.",
                              code="INVALID_BROKER_CREDENTIALS")

    cleaned_token = (access_token or "").strip()
    mode_flag = {"SHOONYA": "personal_oauth", "ANGELONE": "personal_2fa", "ALICEBLUE": "personal_oauth"}.get(broker.broker_code)
    personal = mode_flag is not None
    if personal != bool(personal_oauth) or (
        personal and ((broker.configuration or {}).get(mode_flag) is not True
                      or (broker.broker_code in {"ANGELONE", "ALICEBLUE"} and broker.organization_id is None))
    ):
        raise ValidationError(message="Invalid broker credentials flow.", code="INVALID_BROKER_CREDENTIALS")
    if not personal and (not cleaned_token or any(ch.isspace() for ch in cleaned_token)):
        raise ValidationError(
            message="Access token must be non-empty and contain no whitespace.",
            code="INVALID_BROKER_CREDENTIALS",
        )

    clean_client_id = (broker_client_id or "").strip()
    clean_alias = (account_alias or "").strip()[:100]

    reconnect_target: UserBrokerAccount | None = None
    expected_client_id = ""
    if account_id is not None:
        reconnect_target = get_account_for_user(
            user,
            account_id,
            organization=organization,
            include_unscoped=include_unscoped,
            standalone_only=standalone_only,
        )
        if (
            reconnect_target.broker.broker_code.upper() != broker.broker_code.upper()
            or (broker.broker_code == "ANGELONE" and reconnect_target.broker_id != broker.pk)
        ):
            raise ValidationError(
                message="Selected broker account does not match the requested broker.",
                code="INVALID_BROKER_ACCOUNT",
            )
        if (
            reconnect_target.broker_client_id
            and not reconnect_target.broker_client_id.upper().startswith("PENDING-")
        ):
            expected_client_id = reconnect_target.broker_client_id.strip()
            if not clean_client_id:
                clean_client_id = expected_client_id

    _ensure_account_allowed(
        user=user,
        broker=broker,
        broker_client_id=clean_client_id,
        reconnect_account=reconnect_target,
    )

    _log_event(
        event_type=BrokerConnectionEvent.EventType.CONNECTION_INITIATED,
        user=user,
        account=reconnect_target,
        organization=organization,
        detail={
            "broker_code": broker.broker_code,
            "account_alias": clean_alias,
            "broker_client_id_present": bool(clean_client_id),
            "is_reconnect": bool(
                reconnect_target is not None
                and reconnect_target.last_authenticated_at is not None
            ),
            "connection_mode": Broker.ConnectionMode.CREDENTIALS,
        },
        ip_address=ip_address,
    )

    adapter = BrokerAdapterFactory.get_adapter_for_code(
        broker.broker_code,
        client_id=clean_client_id or expected_client_id,
        configuration=broker.configuration,
    )
    if broker.broker_code == "SHOONYA" and personal:
        adapter.bind_member_egress(user.pk, broker.organization_id or getattr(organization, "pk", None))
    try:
        auth_result = adapter.authenticate(
            user,
            {
                "client_id": clean_client_id,
                "expected_client_id": expected_client_id,
                "access_token": cleaned_token,
                **(personal_oauth or {}),
                "dhan_consent_expires_at": dhan_consent_expires_at,
                "groww_approval_expires_at": groww_approval[2] if groww_approval else None,
            },
        )
    except (BrokerIntegrationError, ValidationError) as exc:
        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_FAILED,
            user=user,
            account=reconnect_target,
            organization=(
                reconnect_target.organization
                if reconnect_target is not None
                else organization
            ),
            detail={
                "broker_code": broker.broker_code,
                "failure_code": exc.code or "BROKER_AUTHENTICATION_FAILED",
            },
            ip_address=ip_address,
        )
        raise
    except Exception as exc:  # noqa: BLE001
        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_FAILED,
            user=user,
            account=reconnect_target,
            organization=(
                reconnect_target.organization
                if reconnect_target is not None
                else organization
            ),
            detail={
                "broker_code": broker.broker_code,
                "failure_code": "BROKER_AUTHENTICATION_FAILED",
            },
            ip_address=ip_address,
        )
        raise BrokerIntegrationError(
            message="Broker credential verification failed. Please check your Client ID and Access Token.",
            code="BROKER_AUTHENTICATION_FAILED",
        ) from exc

    resolved_client_id = (
        (auth_result.client_id or clean_client_id or expected_client_id).strip()
        or f"{broker.broker_code}-{user.id}"
    )
    if (
        reconnect_target is not None
        and expected_client_id
        and resolved_client_id.upper() != expected_client_id.upper()
    ):
        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_FAILED,
            user=user,
            account=reconnect_target,
            organization=reconnect_target.organization,
            detail={
                "broker_code": broker.broker_code,
                "failure_code": "BROKER_IDENTITY_MISMATCH",
            },
            ip_address=ip_address,
        )
        raise ValidationError(
            message="Authenticated broker user does not match the linked account.",
            code="BROKER_IDENTITY_MISMATCH",
        )

    token_ref = hashlib.sha256(
        auth_result.access_token.encode("utf-8")
    ).hexdigest()[:24]
    was_reconnect = False

    with transaction.atomic():
        account = None
        if reconnect_target is not None:
            account = UserBrokerAccount.objects.select_for_update().get(
                id=reconnect_target.id
            )
            if (
                account.credential_version != reconnect_target.credential_version
                or account.access_token_encrypted != reconnect_target.access_token_encrypted
            ):
                raise ValidationError(
                    message="Broker credentials or connection changed during verification. Please reconnect again.",
                    code="BROKER_CREDENTIALS_CHANGED",
                )
        if account is None:
            account = (
                UserBrokerAccount.objects.select_for_update()
                .filter(
                    user=user,
                    broker=broker,
                    broker_client_id=resolved_client_id,
                )
                .first()
            )
        if (
            dhan_consent_expires_at is not None
            and account is not None
            and account.organization_id != getattr(organization, "pk", None)
        ):
            raise PermissionDeniedError(
                message="Switch to the workspace where this Dhan account was originally linked.",
                code="BROKER_ORGANIZATION_MISMATCH",
            )
        if account is None or account.status == UserBrokerAccount.Status.DISCONNECTED:
            limit = get_account_limit(user)
            if not limit["can_connect"]:
                raise ValidationError(
                    message=(
                        "Broker account limit reached. Disconnect an account or "
                        "upgrade your plan to connect another broker."
                    ),
                    code="BROKER_ACCOUNT_LIMIT_REACHED",
                )
        if account is None:
            fallback_org_ids = _user_organization_ids(user)
            resolved_org_id = (
                broker.organization_id
                or (organization.id if organization is not None else None)
                or (fallback_org_ids[0] if fallback_org_ids else None)
            )
            account = UserBrokerAccount(
                user=user,
                broker=broker,
                organization_id=resolved_org_id,
                broker_client_id=resolved_client_id,
                status=UserBrokerAccount.Status.PENDING,
            )
            primary_qs = UserBrokerAccount.objects.filter(user=user).exclude(
                status=UserBrokerAccount.Status.DISCONNECTED
            )
            if resolved_org_id is not None:
                primary_qs = primary_qs.filter(
                    Q(organization_id=resolved_org_id) | Q(organization__isnull=True)
                )
            account.is_primary = not primary_qs.exists()
        else:
            if (
                not account.broker_client_id
                or account.broker_client_id.upper().startswith("PENDING-")
            ):
                duplicate_exists = (
                    UserBrokerAccount.objects.filter(
                        user=user,
                        broker=broker,
                        broker_client_id=resolved_client_id,
                    )
                    .exclude(id=account.id)
                    .exists()
                )
                if duplicate_exists:
                    raise ValidationError(
                        message=(
                            f"Broker account {resolved_client_id} is already linked. "
                            "Reconnect the existing account instead."
                        ),
                        code="DUPLICATE_BROKER_ACCOUNT",
                    )
                account.broker_client_id = resolved_client_id

            was_reconnect = account.last_authenticated_at is not None
            if (
                account.status == UserBrokerAccount.Status.DISCONNECTED
                and not UserBrokerAccount.objects.filter(user=user, is_primary=True)
                .exclude(id=account.id)
                .exclude(status=UserBrokerAccount.Status.DISCONNECTED)
                .exists()
            ):
                account.is_primary = True

        effective_alias = (clean_alias or account.account_alias or "").strip()[:100]
        if not effective_alias:
            effective_alias = f"{broker.broker_code}-{resolved_client_id}"[:100]

        if broker.broker_code == "GROWW" and groww_approval:
            account.set_encrypted_credentials(api_key=groww_approval[0], api_secret=groww_approval[1])
        account.mark_connected(
            access_token=auth_result.access_token,
            refresh_token=auth_result.refresh_token,
            expires_at=auth_result.expires_at,
            account_alias=effective_alias,
        )
        if broker.broker_code == "ANGELONE":
            # SmartAPI requires this app key on portfolio requests. Never keep the PIN or OTP.
            account.api_key_encrypted = encrypt_secret(personal_oauth["api_key"])
            account.api_secret_encrypted = ""
        account.sync_enabled = True
        if auth_result.profile_metadata:
            existing_meta = dict(account.metadata or {})
            existing_meta["profile"] = auth_result.profile_metadata
            account.metadata = existing_meta
        account.save()

        BrokerAuthSession.objects.create(
            user_broker_account=account,
            session_date=_now().date(),
            authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
            token_reference=token_ref,
            expires_at=auth_result.expires_at,
        )

        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_SUCCEEDED,
            user=user,
            account=account,
            organization=account.organization,
            detail={
                "broker_code": broker.broker_code,
                "connection_mode": Broker.ConnectionMode.CREDENTIALS,
            },
            ip_address=ip_address,
        )
        _log_event(
            event_type=(
                BrokerConnectionEvent.EventType.ACCOUNT_RECONNECTED
                if was_reconnect
                else BrokerConnectionEvent.EventType.ACCOUNT_CONNECTED
            ),
            user=user,
            account=account,
            organization=account.organization,
            detail={
                "broker_code": broker.broker_code,
                "account_alias": account.account_alias,
            },
            ip_address=ip_address,
        )

    account._was_reconnect = was_reconnect
    return account


def get_account_for_user(
    user,
    account_id: int,
    *,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    require_connected: bool = False,
    lock: bool = False,
) -> UserBrokerAccount:
    qs = UserBrokerAccount.objects.select_related("broker", "organization").filter(
        id=account_id, user=user
    )
    if organization is not None or standalone_only:
        qs = qs.filter(
            _organization_scope_q(
                organization,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )
    if require_connected:
        qs = qs.filter(is_connected=True)
    if lock:
        qs = qs.select_for_update(of=("self",))
    account = qs.first()
    if account is None:
        raise NotFoundError(
            "Broker account not found.", code="BROKER_ACCOUNT_NOT_FOUND"
        )
    if require_connected:
        from common.middleware import local_pilot_request
        from integrations.brokers.upstox_personal import is_personal_upstox, pilot_denied, pilot_membership
        if is_personal_upstox(account) and (not local_pilot_request() or not pilot_membership(user.pk, account.organization_id)):
            raise pilot_denied()
    return account


def list_accounts_for_user(
    user,
    *,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
) -> list[UserBrokerAccount]:
    qs = UserBrokerAccount.objects.select_related(
        "broker", "organization"
    ).filter(user=user)
    if organization is not None or standalone_only:
        qs = qs.filter(
            _organization_scope_q(
                organization,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )
    accounts = [account for account in qs if not account.is_removed_from_connections]
    for account in accounts:
        refresh_account_session_status(account)
    return accounts


def disconnect_broker_account(
    *,
    user,
    account_id: int,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    ip_address: str | None = None,
) -> UserBrokerAccount:
    with transaction.atomic():
        account = get_account_for_user(
            user,
            account_id,
            organization=organization,
            include_unscoped=include_unscoped,
            standalone_only=standalone_only,
            lock=True,
        )
        was_primary = account.is_primary
        if account.access_token_encrypted and BrokerAdapterFactory.is_registered(
            account.broker.broker_code
        ):
            try:
                adapter = BrokerAdapterFactory.get_adapter_for_account(account)
                adapter.invalidate_session()
            except Exception:
                pass
        account.mark_disconnected()
        # Invalidate any OAuth state issued before this explicit disconnect.
        account.credential_version += 1
        if account.broker.broker_code == "GROWW":
            account.api_key_encrypted = ""
            account.api_secret_encrypted = ""
            account.credentials_configured_at = None
        account.save()

        if was_primary:
            effective_org = organization or account.organization
            replacement_qs = (
                UserBrokerAccount.objects.filter(
                    user=user, status=UserBrokerAccount.Status.CONNECTED
                )
                .exclude(id=account.id)
            )
            if effective_org is not None:
                replacement_qs = replacement_qs.filter(
                    _organization_scope_q(
                        effective_org, include_unscoped=include_unscoped
                    )
                )
            replacement = replacement_qs.order_by(
                "-last_authenticated_at", "id"
            ).first()
            if replacement is not None:
                replacement.is_primary = True
                replacement.save(update_fields=["is_primary", "updated_at"])

        BrokerAuthSession.objects.filter(
            user_broker_account=account,
            authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
        ).update(authentication_status=BrokerAuthSession.AuthStatus.EXPIRED)

        _log_event(
            event_type=BrokerConnectionEvent.EventType.ACCOUNT_DISCONNECTED,
            user=user,
            account=account,
            organization=account.organization,
            detail={"broker_code": account.broker.broker_code},
            ip_address=ip_address,
        )
    return account


@transaction.atomic
def remove_disconnected_broker_account(
    *,
    user,
    account_id: int,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    ip_address: str | None = None,
) -> UserBrokerAccount:
    account = get_account_for_user(
        user,
        account_id,
        organization=organization,
        include_unscoped=include_unscoped,
        standalone_only=standalone_only,
        lock=True,
    )
    if account.status != UserBrokerAccount.Status.DISCONNECTED or account.is_connected:
        raise ValidationError(
            message="Disconnect the broker account before removing it.",
            code="BROKER_ACCOUNT_MUST_BE_DISCONNECTED",
        )
    if account.is_removed_from_connections:
        return account

    # Keep the account row for order and audit history, not for credentials.
    account.metadata = {**(account.metadata or {}), account.REMOVED_CONNECTION_KEY: True}
    account.api_key_encrypted = ""
    account.api_secret_encrypted = ""
    account.credential_version += 1
    account.credentials_configured_at = None
    account.clear_tokens()
    account.token_expiry = None
    account.save(update_fields=[
        "metadata", "api_key_encrypted", "api_secret_encrypted", "credential_version",
        "credentials_configured_at", "access_token_encrypted", "refresh_token_encrypted",
        "token_expiry", "updated_at",
    ])
    _log_event(
        event_type=BrokerConnectionEvent.EventType.SETTINGS_UPDATED,
        user=user,
        account=account,
        organization=account.organization,
        detail={"action": "REMOVE_DISCONNECTED_LINK"},
        ip_address=ip_address,
    )
    return account


def sync_broker_account(
    *,
    user,
    account_id: int,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    ip_address: str | None = None,
) -> dict[str, Any]:
    account = get_account_for_user(
        user,
        account_id,
        organization=organization,
        include_unscoped=include_unscoped,
        standalone_only=standalone_only,
        require_connected=True,
    )
    refresh_account_session_status(account)
    if account.status == UserBrokerAccount.Status.RECONNECT_REQUIRED:
        raise ValidationError(
            message="Broker session has expired. Reconnect before syncing.",
            code="BROKER_RECONNECT_REQUIRED",
        )
    if account.status != UserBrokerAccount.Status.CONNECTED:
        raise ValidationError(
            message="Broker account is not connected.",
            code="BROKER_ACCOUNT_NOT_CONNECTED",
        )

    adapter = BrokerAdapterFactory.get_adapter_for_account(account)
    try:
        profile = adapter.get_profile()
        funds = adapter.get_funds()
        holdings = adapter.get_holdings()
        positions_breakdown = adapter.get_positions_breakdown()
    except BrokerSessionExpiredError as exc:
        if mark_account_session_expired(
            account,
            reason="Broker session expired or was revoked. Reconnect to continue.",
            code="BROKER_SESSION_EXPIRED",
            sync_failure_reason="Broker session expired (reconnection required).",
        ):
            _log_event(
                event_type=BrokerConnectionEvent.EventType.SYNC_FAILED,
                user=user,
                account=account,
                organization=account.organization,
                detail={
                    "broker_code": account.broker.broker_code,
                    "reason": "BROKER_SESSION_EXPIRED",
                },
                ip_address=ip_address,
            )
        raise ValidationError(
            message="Broker session has expired. Reconnect before syncing.",
            code="BROKER_RECONNECT_REQUIRED",
        ) from exc
    except Exception as exc:  # noqa: BLE001 - provider errors are normalized
        reason = f"Broker sync failed ({type(exc).__name__})."
        mark_account_sync_failed(account, reason=reason, ip_address=ip_address)
        if isinstance(exc, BrokerIntegrationError):
            raise
        raise BrokerIntegrationError(
            message="Unable to fetch portfolio data from the broker.",
            code="BROKER_SYNC_FAILED",
        ) from exc

    from apps.analytics.services import sync_broker_account_portfolio

    sync_result = sync_broker_account_portfolio(
        account,
        profile=profile,
        funds=funds,
        holdings_data=holdings,
        positions_breakdown=positions_breakdown,
    )
    net_positions = positions_breakdown.get("net", [])
    day_positions = positions_breakdown.get("day", [])
    caps = adapter.get_capabilities(account.broker.configuration)

    _log_event(
        event_type=BrokerConnectionEvent.EventType.ACCOUNT_SYNCED,
        user=user,
        account=account,
        organization=account.organization,
        detail={
            "broker_code": account.broker.broker_code,
            "holdings_count": len(holdings),
            "positions_count": len(net_positions),
            "net_positions_count": len(net_positions),
            "day_positions_count": len(day_positions),
        },
        ip_address=ip_address,
    )
    return {
        "account_id": account.id,
        "broker_code": account.broker.broker_code,
        "broker_name": account.broker.broker_name,
        "client_id": profile.client_id,
        "profile_name": profile.name,
        "read_only": not caps.orders,
        "funds": {
            "available_cash": str(funds.available_cash),
            "utilized_margin": str(funds.utilized_margin),
            "total_balance": str(funds.total_balance),
            "collateral": str(funds.collateral),
            "currency": funds.currency,
            "segments": funds.segments,
        },
        "holdings_count": sync_result["holdings_synced"],
        "positions_count": sync_result["positions_synced"],
        "net_positions_count": len(net_positions),
        "day_positions_count": len(day_positions),
        "synced_at": account.last_sync_at,
    }


def update_broker_account_settings(
    *,
    user,
    account_id: int,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    account_alias: str | None = None,
    sync_enabled: bool | None = None,
    is_primary: bool | None = None,
    ip_address: str | None = None,
) -> UserBrokerAccount:
    account = get_account_for_user(
        user,
        account_id,
        organization=organization,
        include_unscoped=include_unscoped,
        standalone_only=standalone_only,
    )
    changed: dict[str, Any] = {}

    if account_alias is not None:
        cleaned = account_alias.strip()
        if not cleaned:
            raise ValidationError(
                message="Account alias cannot be empty.",
                code="INVALID_ACCOUNT_ALIAS",
            )
        if len(cleaned) > 100:
            raise ValidationError(
                message="Account alias must be 100 characters or fewer.",
                code="INVALID_ACCOUNT_ALIAS",
            )
        account.account_alias = cleaned
        changed["account_alias"] = cleaned

    if sync_enabled is not None:
        if sync_enabled and account.status == UserBrokerAccount.Status.DISCONNECTED:
            raise ValidationError(
                message="Reconnect the account before enabling sync.",
                code="BROKER_ACCOUNT_NOT_CONNECTED",
            )
        account.sync_enabled = bool(sync_enabled)
        changed["sync_enabled"] = account.sync_enabled

    if is_primary is not None:
        if is_primary and account.status == UserBrokerAccount.Status.DISCONNECTED:
            raise ValidationError(
                message="A disconnected account cannot be the primary account.",
                code="BROKER_ACCOUNT_NOT_CONNECTED",
            )
        with transaction.atomic():
            if is_primary:
                effective_org = organization or account.organization
                clear_qs = UserBrokerAccount.objects.filter(
                    user=user, is_primary=True
                ).exclude(id=account.id)
                if effective_org is not None:
                    clear_qs = clear_qs.filter(
                        _organization_scope_q(
                            effective_org, include_unscoped=include_unscoped
                        )
                    )
                clear_qs.update(is_primary=False)
            account.is_primary = bool(is_primary)
            changed["is_primary"] = account.is_primary
            account.save()
    else:
        account.save()

    _log_event(
        event_type=BrokerConnectionEvent.EventType.SETTINGS_UPDATED,
        user=user,
        account=account,
        organization=account.organization,
        detail=changed,
        ip_address=ip_address,
    )
    return account


def list_account_events(
    *,
    user,
    account_id: int,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
) -> list[BrokerConnectionEvent]:
    account = get_account_for_user(
        user,
        account_id,
        organization=organization,
        include_unscoped=include_unscoped,
        standalone_only=standalone_only,
    )
    return list(
        BrokerConnectionEvent.objects.filter(user_broker_account=account)
        .select_related("actor")
        .order_by("-created_at", "-id")[:100]
    )
