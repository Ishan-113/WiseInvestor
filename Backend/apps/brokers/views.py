"""DRF API views for broker catalog, connection lifecycle, sync, and settings."""
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.views import APIView

from apps.brokers import services
from apps.brokers.models import Broker
from apps.brokers.serializers import (
    BrokerAccountLimitSerializer,
    BrokerAccountSettingsSerializer,
    BrokerCallbackSerializer,
    BrokerConnectSerializer,
    BrokerConnectionEventSerializer,
    BrokerSerializer,
    UserBrokerAccountSerializer,
)
from apps.organizations.context import (
    resolve_organization_scope,
    resolve_request_organization,
)
from common.exceptions import BrokerIntegrationError, ValidationError
from common.permissions import IsAdminRole, IsVerifiedUser, is_platform_super_admin
from common.utilities import success_response
from integrations.brokers.exceptions import BrokerSessionExpiredError
from integrations.brokers.factory import BrokerAdapterFactory


def _request_organization(request):
    return resolve_request_organization(request, required=False, auto_single=True)


def _client_ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def _standalone_only(request, org) -> bool:
    return org is None and not is_platform_super_admin(request.user)


class BrokerListView(APIView):
    """List the broker catalog available to the authenticated user."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="List supported brokers",
        responses={200: BrokerSerializer(many=True)},
    )
    def get(self, request):
        include_inactive = request.query_params.get("include_inactive") == "true"
        organization, _ = resolve_organization_scope(request)
        brokers = services.list_catalog_for_user(
            request.user,
            organization=organization,
            include_inactive=include_inactive,
        )
        if not is_platform_super_admin(request.user):
            brokers = [broker for broker in brokers if broker.is_public]
        return success_response(data=BrokerSerializer(brokers, many=True).data)


class BrokerConnectView(APIView):
    """Initiate a broker connection flow."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Initiate broker connection",
        request=BrokerConnectSerializer,
    )
    def post(self, request):
        organization, _ = resolve_organization_scope(request)
        serializer = BrokerConnectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = services.initiate_broker_connection(
            user=request.user,
            broker_code=data["broker_code"],
            account_alias=data.get("account_alias", ""),
            broker_client_id=data.get("broker_client_id", ""),
            organization=organization,
            ip_address=_client_ip(request),
        )
        return success_response(
            data=result,
            message="Broker connection initiated.",
        )


class BrokerCallbackView(APIView):
    """Complete broker authentication callback and store encrypted tokens."""

    permission_classes = [IsVerifiedUser]

    def _complete(self, request, data: dict):
        account = services.complete_broker_callback(
            user=request.user,
            broker_code=data.get("broker_code", ""),
            state=data.get("state", ""),
            request_token=data.get("request_token", ""),
            client_id=data.get("client_id", ""),
            account_alias=data.get("account_alias", ""),
            callback_status=data.get("status", ""),
            action=data.get("action", ""),
            error=data.get("error", ""),
            error_message=data.get("error_description") or data.get("message", ""),
            organization=_request_organization(request),
            ip_address=_client_ip(request),
        )
        message = (
            "Broker account reconnected successfully."
            if getattr(account, "_was_reconnect", False)
            else "Broker account connected successfully."
        )
        return success_response(
            data=UserBrokerAccountSerializer(account).data,
            message=message,
        )

    @extend_schema(
        tags=["Brokers"],
        summary="Complete broker OAuth/token callback",
        parameters=[BrokerCallbackSerializer],
        responses={200: UserBrokerAccountSerializer},
    )
    def get(self, request):
        serializer = BrokerCallbackSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return self._complete(request, serializer.validated_data)

    @extend_schema(
        tags=["Brokers"],
        summary="Complete broker postback callback",
        request=BrokerCallbackSerializer,
        responses={200: UserBrokerAccountSerializer},
    )
    def post(self, request):
        serializer = BrokerCallbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._complete(request, serializer.validated_data)


class UserBrokerAccountListView(APIView):
    """List connected broker accounts owned by the authenticated user."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="List connected broker accounts",
        responses={200: UserBrokerAccountSerializer(many=True)},
    )
    def get(self, request):
        org, include_unscoped = resolve_organization_scope(request)
        accounts = services.list_accounts_for_user(
            request.user,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        return success_response(
            data=UserBrokerAccountSerializer(accounts, many=True).data
        )


class UserBrokerAccountDetailView(APIView):
    """Inspect, update settings, or disconnect a broker account."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Get connected broker account details",
        responses={200: UserBrokerAccountSerializer},
    )
    def get(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        account = services.get_account_for_user(
            request.user,
            account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        if account.refresh_status():
            account.save()
        return success_response(data=UserBrokerAccountSerializer(account).data)

    @extend_schema(
        tags=["Brokers"],
        summary="Update broker account settings",
        request=BrokerAccountSettingsSerializer,
        responses={200: UserBrokerAccountSerializer},
    )
    def patch(self, request, account_id: int):
        serializer = BrokerAccountSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org, include_unscoped = resolve_organization_scope(request)
        account = services.update_broker_account_settings(
            user=request.user,
            account_id=account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
            account_alias=serializer.validated_data.get("account_alias"),
            sync_enabled=serializer.validated_data.get("sync_enabled"),
            is_primary=serializer.validated_data.get("is_primary"),
            ip_address=_client_ip(request),
        )
        return success_response(
            data=UserBrokerAccountSerializer(account).data,
            message="Broker account settings updated.",
        )

    @extend_schema(tags=["Brokers"], summary="Disconnect broker account")
    def delete(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        account = services.disconnect_broker_account(
            user=request.user,
            account_id=account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
            ip_address=_client_ip(request),
        )
        return success_response(
            data=UserBrokerAccountSerializer(account).data,
            message="Broker account disconnected.",
            status_code=status.HTTP_200_OK,
        )


class UserBrokerAccountSyncView(APIView):
    """Read a fresh broker snapshot and update the account sync status."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Brokers"], summary="Sync broker account snapshot")
    def post(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        result = services.sync_broker_account(
            user=request.user,
            account_id=account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
            ip_address=_client_ip(request),
        )
        return success_response(
            data=result,
            message="Broker account synced.",
        )


class UserBrokerAccountReconnectView(APIView):
    """Start a fresh authorization flow for an existing broker account."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Brokers"], summary="Reconnect broker account")
    def post(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        account = services.get_account_for_user(
            request.user,
            account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        result = services.initiate_broker_connection(
            user=request.user,
            broker_code=account.broker.broker_code,
            account_alias=account.account_alias,
            broker_client_id=account.broker_client_id,
            organization=org,
            reconnect_account=account,
            ip_address=_client_ip(request),
        )
        return success_response(
            data=result,
            message="Broker reconnect initiated.",
        )


class UserBrokerAccountEventsView(APIView):
    """List the audit trail for one broker account."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="List broker account audit events",
        responses={200: BrokerConnectionEventSerializer(many=True)},
    )
    def get(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        events = services.list_account_events(
            user=request.user,
            account_id=account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        return success_response(
            data=BrokerConnectionEventSerializer(events, many=True).data
        )


class UserBrokerAccountFundsView(APIView):
    """Fetch available cash and margin balances from the broker adapter."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Brokers"], summary="Fetch broker account funds")
    def get(self, request, account_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        account = services.get_account_for_user(
            request.user,
            account_id,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
            require_connected=True,
        )
        if account.refresh_status():
            account.save()
        if not account.is_usable:
            raise ValidationError(
                message="Broker session has expired. Reconnect before fetching funds.",
                code="BROKER_RECONNECT_REQUIRED",
            )
        adapter = BrokerAdapterFactory.get_adapter_for_account(account)
        try:
            funds = adapter.get_funds()
        except BrokerSessionExpiredError as exc:
            services.mark_account_session_expired(
                account,
                reason="Broker session expired or was revoked. Reconnect to continue.",
                code="BROKER_RECONNECT_REQUIRED",
            )
            raise ValidationError(
                message="Broker session has expired. Reconnect before fetching funds.",
                code="BROKER_RECONNECT_REQUIRED",
            ) from exc
        except BrokerIntegrationError:
            raise
        except Exception as exc:  # noqa: BLE001 - normalize provider failures
            raise BrokerIntegrationError(
                message="Unable to fetch funds from the broker.",
                code="BROKER_FUNDS_FAILED",
            ) from exc
        return success_response(
            data={
                "account_id": account.id,
                "broker_code": account.broker.broker_code,
                "available_cash": str(funds.available_cash),
                "utilized_margin": str(funds.utilized_margin),
                "total_balance": str(funds.total_balance),
                "collateral": str(funds.collateral),
                "currency": funds.currency,
                "segments": funds.segments,
            }
        )


class BrokerAccountLimitView(APIView):
    """Expose the account allowance and current usage for the user's plan."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Get broker account limit and usage",
        responses={200: BrokerAccountLimitSerializer},
    )
    def get(self, request):
        return success_response(
            data=services.get_account_limit(
                request.user, organization=_request_organization(request)
            )
        )


class AdminBrokerListCreateView(APIView):
    """Admin read-only view of all broker configurations in the active tenant."""

    permission_classes = [IsAdminRole]

    @extend_schema(tags=["Admin - Brokers"], summary="List all brokers (Admin)")
    def get(self, request):
        qs = Broker.objects.select_related("organization").all()
        org = getattr(request, "organization", None)
        if org is not None and not is_platform_super_admin(request.user):
            qs = qs.filter(organization=org)
        return success_response(data=BrokerSerializer(qs, many=True).data)
