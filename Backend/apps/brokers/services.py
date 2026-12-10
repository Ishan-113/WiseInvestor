"""Business services for broker catalog, connection lifecycle, sync, and audit."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q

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
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerSessionExpiredError,
)
from integrations.brokers.factory import BrokerAdapterFactory

STATE_CACHE_PREFIX = "wiseinvestor:broker_connect:"
DEFAULT_STATE_TTL_SECONDS = 600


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
        max_accounts = max(0, active_subscription.subscription_plan.max_broker_accounts)
        plan_code = active_subscription.subscription_plan.plan_code
        source = "SUBSCRIPTION"
    else:
        max_accounts = max(
            0, int(getattr(settings, "BROKER_DEFAULT_MAX_ACCOUNTS", 1))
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


def _build_authorization_url(broker: Broker, state: str) -> str:
    adapter_cls = BrokerAdapterFactory.get_adapter_class(broker.broker_code)
    return adapter_cls.build_authorization_url(
        state=state,
        login_url=broker.login_url,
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


def initiate_broker_connection(
    *,
    user,
    broker_code: str,
    account_alias: str = "",
    broker_client_id: str = "",
    organization=None,
    reconnect_account: UserBrokerAccount | None = None,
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
    if not BrokerAdapterFactory.is_registered(broker.broker_code):
        raise ValidationError(
            message=f"Adapter for broker '{broker.broker_code}' is not enabled yet.",
            code="BROKER_ADAPTER_UNAVAILABLE",
        )
    adapter_cls = BrokerAdapterFactory.get_adapter_class(broker.broker_code)
    if not adapter_cls.is_configured(broker.configuration):
        raise BrokerConfigurationError(
            message=f"{broker.broker_name} is missing required server-side API configuration.",
            code="BROKER_NOT_CONFIGURED",
        )

    clean_client_id = broker_client_id.strip()
    _ensure_account_allowed(
        user=user,
        broker=broker,
        broker_client_id=clean_client_id,
        reconnect_account=reconnect_account,
    )

    state_token = secrets.token_urlsafe(32)
    payload = {
        "user_id": user.id,
        "broker_id": broker.id,
        "broker_code": broker.broker_code,
        "organization_id": broker.organization_id
        or (organization.id if organization is not None else None),
        "reconnect_account_id": reconnect_account.id if reconnect_account is not None else None,
        "account_alias": account_alias.strip()[:100],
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
            "is_reconnect": reconnect_account is not None,
        },
        ip_address=ip_address,
    )

    return {
        "broker_id": broker.id,
        "broker_code": broker.broker_code,
        "broker_name": broker.broker_name,
        "connection_mode": broker.connection_mode,
        "adapter_ready": broker.adapter_ready,
        "state": state_token,
        "authorization_url": _build_authorization_url(broker, state_token),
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


def mark_account_session_expired(
    account: UserBrokerAccount,
    *,
    reason: str = "Broker session expired. Reconnect to continue.",
    code: str = "BROKER_SESSION_EXPIRED",
) -> None:
    """Transition an account to RECONNECT_REQUIRED and expire active sessions."""
    account.mark_reconnect_required(reason=reason, code=code)
    account.save(
        update_fields=[
            "status",
            "status_changed_at",
            "last_error",
            "last_error_code",
            "updated_at",
        ]
    )
    BrokerAuthSession.objects.filter(
        user_broker_account=account,
        authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
    ).update(authentication_status=BrokerAuthSession.AuthStatus.EXPIRED)
    _log_event(
        event_type=BrokerConnectionEvent.EventType.STATUS_CHANGED,
        user=account.user,
        account=account,
        organization=account.organization,
        detail={
            "status": account.status,
            "reason": code,
        },
    )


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
    state_organization_id: int | None = None
    expected_client_id = ""
    if state:
        state_payload = cache.get(f"{STATE_CACHE_PREFIX}{state}")
        if state_payload is None:
            raise ValidationError(
                message="Invalid or expired broker connection state.",
                code="INVALID_BROKER_STATE",
            )
        if state_payload.get("user_id") != user.id:
            raise PermissionDeniedError(
                message="Broker connection state does not belong to the current user.",
                code="BROKER_STATE_MISMATCH",
            )
        state_broker = _resolve_callback_broker(state_payload)
        if (
            broker_code
            and broker_code.strip().upper() != state_broker.broker_code.upper()
        ):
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
            raise PermissionDeniedError(
                message="Broker connection state does not match the active organization.",
                code="BROKER_ORGANIZATION_MISMATCH",
            )
        broker_code = state_broker.broker_code
        account_alias = account_alias or state_payload.get("account_alias", "")
        expected_client_id = state_payload.get("broker_client_id", "")
        client_id = client_id or expected_client_id
        reconnect_account_id = state_payload.get("reconnect_account_id")
        if state_broker.organization is not None:
            organization = state_broker.organization
        elif organization is None and state_organization_id is not None:
            from apps.organizations.models import Organization

            organization = Organization.objects.filter(
                id=state_organization_id, is_active=True
            ).first()
        # State tokens are single-use: consume before exchanging the token.
        cache.delete(f"{STATE_CACHE_PREFIX}{state}")
    elif not getattr(settings, "BROKER_ALLOW_STATELESS_CALLBACK", False):
        raise ValidationError(
            message="A valid broker connection state is required.",
            code="MISSING_BROKER_STATE",
        )

    if not broker_code:
        raise ValidationError(
            message="Either `state` or `broker_code` is required.",
            code="MISSING_BROKER_CODE",
        )

    broker = (
        state_broker
        if state_broker is not None
        else resolve_active_broker(
            user, broker_code, organization=organization, include_inactive=False
        )
    )
    if broker is None:
        raise NotFoundError(
            message=f"Active broker '{broker_code}' not found.",
            code="BROKER_NOT_FOUND",
        )
    if not broker.is_active:
        raise ValidationError(
            message=f"Broker '{broker.broker_name}' is not active.",
            code="BROKER_INACTIVE",
        )

    reconnect_target = None
    if reconnect_account_id is not None:
        reconnect_target = UserBrokerAccount.objects.filter(
            id=reconnect_account_id, user=user, broker=broker
        ).first()
        if reconnect_target is not None:
            if (
                organization is not None
                and reconnect_target.organization_id is not None
                and reconnect_target.organization_id != organization.id
            ):
                raise PermissionDeniedError(
                    message="Broker account does not belong to the active organization.",
                    code="BROKER_ORGANIZATION_MISMATCH",
                )
            if reconnect_target.broker_client_id:
                expected_client_id = reconnect_target.broker_client_id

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
            organization=organization,
            detail={
                "broker_code": broker.broker_code,
                "error_type": "CallbackDeclined",
                "callback_status": cb_status or cb_action or "error",
            },
            ip_address=ip_address,
        )
        raise BrokerIntegrationError(
            message="Broker authorization was cancelled or declined by provider.",
            code="BROKER_AUTHORIZATION_FAILED",
            status_code=400,
        )

    adapter = BrokerAdapterFactory.get_adapter_for_code(
        broker.broker_code, configuration=broker.configuration
    )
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
        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_FAILED,
            user=user,
            account=reconnect_target,
            organization=organization,
            detail={
                "broker_code": broker.broker_code,
                "error_type": type(exc).__name__,
                "error_code": exc.code,
            },
            ip_address=ip_address,
        )
        raise
    except Exception as exc:  # noqa: BLE001 - provider errors are normalized
        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_FAILED,
            user=user,
            account=reconnect_target,
            organization=organization,
            detail={
                "broker_code": broker.broker_code,
                "error_type": type(exc).__name__,
            },
            ip_address=ip_address,
        )
        raise BrokerIntegrationError(
            message="Broker authorization failed. Please try again.",
            code="BROKER_AUTHENTICATION_FAILED",
        ) from exc

    if (
        reconnect_target is not None
        and reconnect_target.broker_client_id
        and auth_result.client_id
        and auth_result.client_id.strip().upper()
        != reconnect_target.broker_client_id.strip().upper()
    ):
        _log_event(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_FAILED,
            user=user,
            account=reconnect_target,
            organization=organization,
            detail={
                "broker_code": broker.broker_code,
                "error_type": "IdentityMismatch",
                "error_code": "BROKER_IDENTITY_MISMATCH",
            },
            ip_address=ip_address,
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
            if (
                account is not None
                and organization is not None
                and account.organization_id is not None
                and account.organization_id != organization.id
            ):
                raise PermissionDeniedError(
                    message="Broker account does not belong to the active organization.",
                    code="BROKER_ORGANIZATION_MISMATCH",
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
            was_reconnect = account.status != UserBrokerAccount.Status.PENDING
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


def get_account_for_user(
    user,
    account_id: int,
    *,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    require_connected: bool = False,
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
    account = qs.first()
    if account is None:
        raise NotFoundError(
            "Broker account not found.", code="BROKER_ACCOUNT_NOT_FOUND"
        )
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
    accounts = list(qs)
    for account in accounts:
        if account.refresh_status():
            account.save(
                update_fields=[
                    "status",
                    "status_changed_at",
                    "last_error",
                    "last_error_code",
                    "updated_at",
                ]
            )
            BrokerAuthSession.objects.filter(
                user_broker_account=account,
                authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
            ).update(authentication_status=BrokerAuthSession.AuthStatus.EXPIRED)
            _log_event(
                event_type=BrokerConnectionEvent.EventType.STATUS_CHANGED,
                user=user,
                account=account,
                organization=account.organization,
                detail={
                    "status": account.status,
                    "reason": "TOKEN_EXPIRED",
                },
            )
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
    if account.refresh_status():
        account.save()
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
        mark_account_session_expired(
            account,
            reason="Broker session expired or was revoked. Reconnect to continue.",
            code="BROKER_SESSION_EXPIRED",
        )
        account.mark_sync_failure(reason="Broker session expired (reconnection required).")
        account.save(update_fields=["last_sync_status", "last_sync_error", "updated_at"])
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
        account.mark_sync_failure(reason=reason)
        account.save(update_fields=["last_sync_status", "last_sync_error", "updated_at"])
        _log_event(
            event_type=BrokerConnectionEvent.EventType.SYNC_FAILED,
            user=user,
            account=account,
            organization=account.organization,
            detail={"broker_code": account.broker.broker_code},
            ip_address=ip_address,
        )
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
