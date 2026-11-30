"""Business services for connecting, authenticating, and managing broker accounts."""
import hashlib
import uuid
from datetime import datetime, timezone

from django.core.cache import cache
from django.db import transaction

from apps.brokers.models import Broker, BrokerAuthSession, UserBrokerAccount
from common.exceptions import NotFoundError, PermissionDeniedError, ValidationError
from integrations.brokers.factory import BrokerAdapterFactory


def _resolve_active_broker(user, broker_code: str) -> Broker | None:
    """Resolve active Broker preferring the user's active organizations."""
    from apps.organizations.models import OrganizationMembership

    cleaned_code = broker_code.strip()
    user_org_ids = list(
        OrganizationMembership.objects.filter(
            user=user, is_active=True, organization__is_active=True
        )
        .order_by("-is_default")
        .values_list("organization_id", flat=True)
    )
    if user_org_ids:
        org_broker = (
            Broker.objects.filter(
                organization_id__in=user_org_ids,
                broker_code__iexact=cleaned_code,
                is_active=True,
            )
            .order_by("id")
            .first()
        )
        if org_broker is not None:
            return org_broker
    return (
        Broker.objects.filter(broker_code__iexact=cleaned_code, is_active=True)
        .order_by("id")
        .first()
    )


def initiate_broker_connection(
    *,
    user,
    broker_code: str,
    account_alias: str = "",
    broker_client_id: str = "",
) -> dict:
    """
    Generate an OAuth/login state token and authorization URL for the user
    to authenticate with the requested broker.
    """
    broker = _resolve_active_broker(user, broker_code)
    if broker is None:
        raise NotFoundError(
            message=f"Active broker '{broker_code}' not found.",
            code="BROKER_NOT_FOUND",
        )

    if broker.broker_code not in BrokerAdapterFactory.supported_codes():
        raise ValidationError(
            message=f"Adapter for broker '{broker.broker_code}' is not enabled yet.",
            code="BROKER_ADAPTER_UNAVAILABLE",
        )

    state_token = uuid.uuid4().hex
    cache.set(
        f"wiseinvestor:broker_connect:{state_token}",
        {
            "user_id": user.id,
            "broker_code": broker.broker_code,
            "account_alias": account_alias.strip(),
            "broker_client_id": broker_client_id.strip(),
        },
        timeout=600,
    )

    auth_url = (
        f"{broker.login_url}?state={state_token}"
        if broker.login_url
        else f"/api/v1/brokers/callback/?state={state_token}&request_token=mock_token"
    )
    return {
        "broker_code": broker.broker_code,
        "broker_name": broker.broker_name,
        "state": state_token,
        "authorization_url": auth_url,
    }


def complete_broker_callback(
    *,
    user,
    broker_code: str = "",
    state: str = "",
    request_token: str = "",
    client_id: str = "",
    account_alias: str = "",
) -> UserBrokerAccount:
    """
    Exchange callback token/state via the BrokerAdapter, encrypt returned tokens,
    and persist `UserBrokerAccount` + `BrokerAuthSession`.
    """
    state_payload = None
    if state:
        state_payload = cache.get(f"wiseinvestor:broker_connect:{state}")
        if state_payload is None:
            raise ValidationError(
                message="Invalid or expired broker connection state.",
                code="INVALID_BROKER_STATE",
            )
        if state_payload["user_id"] != user.id:
            raise PermissionDeniedError(
                message="Broker connection state does not belong to the current user.",
                code="BROKER_STATE_MISMATCH",
            )
        broker_code = state_payload["broker_code"]
        account_alias = account_alias or state_payload.get("account_alias", "")
        client_id = client_id or state_payload.get("broker_client_id", "")

    if not broker_code:
        raise ValidationError(
            message="Either `state` or `broker_code` is required.",
            code="MISSING_BROKER_CODE",
        )

    broker = _resolve_active_broker(user, broker_code)
    if broker is None:
        raise NotFoundError(
            message=f"Active broker '{broker_code}' not found.",
            code="BROKER_NOT_FOUND",
        )

    adapter = BrokerAdapterFactory.get_adapter_for_code(
        broker.broker_code, configuration=broker.configuration
    )
    auth_result = adapter.authenticate(
        user,
        {
            "request_token": request_token or "sandbox_request_token",
            "client_id": client_id,
        },
    )

    now = datetime.now(timezone.utc)
    resolved_client_id = auth_result.client_id
    token_ref = hashlib.sha256(auth_result.access_token.encode("utf-8")).hexdigest()[:24]

    with transaction.atomic():
        account, _ = UserBrokerAccount.objects.get_or_create(
            user=user,
            broker=broker,
            broker_client_id=resolved_client_id,
            defaults={"account_alias": account_alias or f"{broker.broker_code}-{resolved_client_id}"},
        )
        if account_alias:
            account.account_alias = account_alias
        account.set_encrypted_tokens(
            access_token=auth_result.access_token,
            refresh_token=auth_result.refresh_token,
        )
        account.token_expiry = auth_result.expires_at
        account.is_connected = True
        account.last_authenticated_at = now
        account.last_sync_at = now
        account.save()

        BrokerAuthSession.objects.create(
            user_broker_account=account,
            session_date=now.date(),
            authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
            token_reference=token_ref,
            expires_at=auth_result.expires_at,
        )

    if state:
        cache.delete(f"wiseinvestor:broker_connect:{state}")

    return account
