"""DRF API views for broker listing, connection, callback, and account management."""
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.views import APIView

from apps.brokers import services
from apps.brokers.models import Broker, UserBrokerAccount
from apps.brokers.serializers import (
    BrokerCallbackSerializer,
    BrokerConnectSerializer,
    BrokerSerializer,
    UserBrokerAccountSerializer,
)
from common.exceptions import NotFoundError
from common.permissions import IsAdminRole, IsVerifiedUser
from common.utilities import success_response
from integrations.brokers.factory import BrokerAdapterFactory


class BrokerListView(APIView):
    """List supported brokers active on the platform."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Brokers"], summary="List supported brokers", responses={200: BrokerSerializer(many=True)})
    def get(self, request):
        include_all = request.query_params.get("include_inactive") == "true"
        qs = Broker.objects.all() if include_all else Broker.objects.filter(is_active=True)
        return success_response(data=BrokerSerializer(qs, many=True).data)


class BrokerConnectView(APIView):
    """Initiate a broker connection flow."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Initiate broker connection",
        request=BrokerConnectSerializer,
    )
    def post(self, request):
        serializer = BrokerConnectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = services.initiate_broker_connection(
            user=request.user,
            broker_code=data["broker_code"],
            account_alias=data.get("account_alias", ""),
            broker_client_id=data.get("broker_client_id", ""),
        )
        return success_response(
            data=result,
            message="Broker connection initiated.",
        )


class BrokerCallbackView(APIView):
    """Complete broker authentication callback and store encrypted access tokens."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Complete broker OAuth/token callback",
        parameters=[BrokerCallbackSerializer],
        responses={200: UserBrokerAccountSerializer},
    )
    def get(self, request):
        serializer = BrokerCallbackSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        account = services.complete_broker_callback(
            user=request.user,
            broker_code=data.get("broker_code", ""),
            state=data.get("state", ""),
            request_token=data.get("request_token", ""),
            client_id=data.get("client_id", ""),
            account_alias=data.get("account_alias", ""),
        )
        return success_response(
            data=UserBrokerAccountSerializer(account).data,
            message="Broker account connected successfully.",
        )


class UserBrokerAccountListView(APIView):
    """List connected broker accounts owned by the authenticated user."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="List connected broker accounts",
        responses={200: UserBrokerAccountSerializer(many=True)},
    )
    def get(self, request):
        accounts = UserBrokerAccount.objects.filter(user=request.user).select_related("broker")
        return success_response(data=UserBrokerAccountSerializer(accounts, many=True).data)


class UserBrokerAccountDetailView(APIView):
    """Inspect or disconnect a connected broker account."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Brokers"],
        summary="Get connected broker account details",
        responses={200: UserBrokerAccountSerializer},
    )
    def get(self, request, account_id: int):
        account = (
            UserBrokerAccount.objects.filter(id=account_id, user=request.user)
            .select_related("broker")
            .first()
        )
        if account is None:
            raise NotFoundError("Broker account not found.", code="BROKER_ACCOUNT_NOT_FOUND")
        return success_response(data=UserBrokerAccountSerializer(account).data)

    @extend_schema(tags=["Brokers"], summary="Disconnect broker account")
    def delete(self, request, account_id: int):
        account = UserBrokerAccount.objects.filter(
            id=account_id, user=request.user
        ).first()
        if account is None:
            raise NotFoundError("Broker account not found.", code="BROKER_ACCOUNT_NOT_FOUND")
        account.clear_tokens()
        account.save(
            update_fields=[
                "access_token_encrypted",
                "refresh_token_encrypted",
                "is_connected",
                "updated_at",
            ]
        )
        return success_response(
            message="Broker account disconnected.",
            status_code=status.HTTP_200_OK,
        )


class UserBrokerAccountFundsView(APIView):
    """Fetch available cash and margin balances from the broker adapter."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Brokers"], summary="Fetch broker account funds")
    def get(self, request, account_id: int):
        account = (
            UserBrokerAccount.objects.filter(
                id=account_id, user=request.user, is_connected=True
            )
            .select_related("broker")
            .first()
        )
        if account is None:
            raise NotFoundError(
                "Connected broker account not found.", code="BROKER_ACCOUNT_NOT_FOUND"
            )
        adapter = BrokerAdapterFactory.get_adapter_for_account(account)
        funds = adapter.get_funds()
        return success_response(
            data={
                "account_id": account.id,
                "broker_code": account.broker.broker_code,
                "available_cash": str(funds.available_cash),
                "utilized_margin": str(funds.utilized_margin),
                "total_balance": str(funds.total_balance),
                "collateral": str(funds.collateral),
                "currency": funds.currency,
            }
        )


class AdminBrokerListCreateView(APIView):
    """Admin management of broker configurations."""

    permission_classes = [IsAdminRole]

    @extend_schema(tags=["Admin - Brokers"], summary="List all brokers (Admin)")
    def get(self, request):
        qs = Broker.objects.select_related("organization").all()
        org = getattr(request, "organization", None)
        if org is not None:
            qs = qs.filter(organization=org)
        return success_response(data=BrokerSerializer(qs, many=True).data)
