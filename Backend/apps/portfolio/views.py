"""DRF API views for portfolio summary, positions, holdings, P&L, and broker sync."""
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.analytics import services as analytics_services
from apps.analytics.services import _account_relation_q, _execution_org_q
from apps.brokers import services as broker_services
from apps.brokers.models import BrokerConnectionEvent, UserBrokerAccount
from apps.organizations.context import resolve_organization_scope
from apps.portfolio.models import Holding, Position, StrategyPnL
from apps.portfolio.serializers import (
    HoldingSerializer,
    PositionSerializer,
    StrategyPnLSerializer,
)
from common.exceptions import BrokerIntegrationError, NotFoundError, ValidationError
from common.permissions import IsVerifiedUser, is_platform_super_admin
from common.utilities import success_response
from integrations.brokers.exceptions import BrokerSessionExpiredError


def _standalone_only(request, org) -> bool:
    return org is None and not is_platform_super_admin(request.user)


def _filter_optional_account(qs, request):
    raw_id = request.query_params.get("user_broker_account")
    if not raw_id:
        return qs
    try:
        account_id = int(raw_id)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            message="`user_broker_account` must be a positive integer.",
            code="INVALID_BROKER_ACCOUNT_ID",
        ) from exc
    return qs.filter(user_broker_account_id=account_id)


class PortfolioSummaryView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Portfolio"], summary="Consolidated portfolio summary")
    def get(self, request):
        org, include_unscoped = resolve_organization_scope(request)
        summary = analytics_services.get_consolidated_portfolio_summary(
            request.user,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=_standalone_only(request, org),
        )
        return success_response(data=summary)


class PortfolioPositionsView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Portfolio"],
        summary="List open positions across connected brokers",
        responses={200: PositionSerializer(many=True)},
    )
    def get(self, request):
        org, include_unscoped = resolve_organization_scope(request)
        standalone_only = _standalone_only(request, org)
        qs = Position.objects.filter(user=request.user).select_related(
            "instrument__exchange", "user_broker_account__broker"
        )
        if org is not None or standalone_only:
            qs = qs.filter(
                _account_relation_q(
                    "user_broker_account__",
                    organization=org,
                    include_unscoped=include_unscoped,
                    standalone_only=standalone_only,
                )
            )
        qs = _filter_optional_account(qs, request)
        return success_response(data=PositionSerializer(qs, many=True).data)


class PortfolioHoldingsView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Portfolio"],
        summary="List holdings across connected brokers",
        responses={200: HoldingSerializer(many=True)},
    )
    def get(self, request):
        org, include_unscoped = resolve_organization_scope(request)
        standalone_only = _standalone_only(request, org)
        qs = Holding.objects.filter(user=request.user).select_related(
            "instrument__exchange", "user_broker_account__broker"
        )
        if org is not None or standalone_only:
            qs = qs.filter(
                _account_relation_q(
                    "user_broker_account__",
                    organization=org,
                    include_unscoped=include_unscoped,
                    standalone_only=standalone_only,
                )
            )
        qs = _filter_optional_account(qs, request)
        return success_response(data=HoldingSerializer(qs, many=True).data)


class PortfolioPnLView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Portfolio"], summary="Portfolio and strategy-level P&L breakdown")
    def get(self, request):
        org, include_unscoped = resolve_organization_scope(request)
        standalone_only = _standalone_only(request, org)
        summary = analytics_services.get_consolidated_portfolio_summary(
            request.user,
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=standalone_only,
        )
        strategies = StrategyPnL.objects.filter(
            trade_execution__user=request.user
        ).select_related("trade_execution__recommendation")
        if org is not None or standalone_only:
            strategies = strategies.filter(
                _execution_org_q(
                    "trade_execution__",
                    organization=org,
                    include_unscoped=include_unscoped,
                    standalone_only=standalone_only,
                )
            )
        return success_response(
            data={
                "portfolio": summary,
                "strategies": StrategyPnLSerializer(strategies, many=True).data,
            }
        )


class PortfolioSyncView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Portfolio"], summary="Synchronize positions & holdings from connected brokers")
    def post(self, request):
        organization, include_unscoped = resolve_organization_scope(request)
        standalone_only = _standalone_only(request, organization)
        accounts = UserBrokerAccount.objects.filter(
            user=request.user, is_connected=True
        ).select_related("broker")
        if organization is not None or standalone_only:
            accounts = accounts.filter(
                _account_relation_q(
                    "",
                    organization=organization,
                    include_unscoped=include_unscoped,
                    standalone_only=standalone_only,
                )
            )

        requested_account_id = (
            request.data.get("user_broker_account_id")
            if isinstance(request.data, dict)
            else None
        )
        if requested_account_id is not None:
            try:
                account_id = int(requested_account_id)
            except (TypeError, ValueError) as exc:
                raise ValidationError(
                    message="`user_broker_account_id` must be a positive integer.",
                    code="INVALID_BROKER_ACCOUNT_ID",
                ) from exc
            accounts = accounts.filter(id=account_id)
            if not accounts.exists():
                raise NotFoundError(
                    message="Connected broker account not found in the active organization.",
                    code="BROKER_ACCOUNT_NOT_FOUND",
                )
        synced = []
        skipped = []
        failed = []
        single_account_mode = requested_account_id is not None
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
            if not account.sync_enabled or not account.is_usable:
                skipped.append(account.id)
                continue
            try:
                synced.append(analytics_services.sync_broker_account_portfolio(account))
            except BrokerSessionExpiredError as exc:
                broker_services.mark_account_session_expired(
                    account,
                    reason="Broker session expired or was revoked. Reconnect to continue.",
                    code="BROKER_SESSION_EXPIRED",
                )
                account.mark_sync_failure(reason="Broker session expired (reconnection required).")
                account.save(update_fields=["last_sync_status", "last_sync_error", "updated_at"])
                if single_account_mode:
                    raise ValidationError(
                        message="Broker session has expired. Reconnect before syncing.",
                        code="BROKER_RECONNECT_REQUIRED",
                    ) from exc
                skipped.append(account.id)
                failed.append(
                    {
                        "account_id": account.id,
                        "broker_code": account.broker.broker_code,
                        "code": "BROKER_RECONNECT_REQUIRED",
                        "message": exc.message,
                    }
                )
            except Exception as exc:  # noqa: BLE001 - isolate partial multi-account failures
                reason = f"Portfolio sync failed ({type(exc).__name__})."
                account.mark_sync_failure(reason=reason)
                account.save(update_fields=["last_sync_status", "last_sync_error", "updated_at"])
                BrokerConnectionEvent.objects.create(
                    user=request.user,
                    user_broker_account=account,
                    organization=account.organization,
                    actor=request.user,
                    event_type=BrokerConnectionEvent.EventType.SYNC_FAILED,
                    detail={"broker_code": account.broker.broker_code},
                )
                if single_account_mode:
                    if isinstance(exc, (BrokerIntegrationError, ValidationError)):
                        raise
                    raise BrokerIntegrationError(
                        message="Unable to synchronize portfolio data from the broker.",
                        code="BROKER_SYNC_FAILED",
                    ) from exc
                skipped.append(account.id)
                failed.append(
                    {
                        "account_id": account.id,
                        "broker_code": account.broker.broker_code,
                        "code": getattr(exc, "code", "BROKER_SYNC_FAILED"),
                        "message": (
                            exc.message
                            if isinstance(exc, BrokerIntegrationError)
                            else "Unable to synchronize portfolio data from the broker."
                        ),
                    }
                )
        return success_response(
            data={
                "synced_accounts": synced,
                "skipped_account_ids": skipped,
                "failed_accounts": failed,
            },
            message="Portfolio synchronized.",
        )
