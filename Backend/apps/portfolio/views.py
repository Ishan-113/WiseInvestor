"""DRF API views for portfolio summary, positions, holdings, P&L, and broker sync."""
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.analytics import services as analytics_services
from apps.brokers.models import UserBrokerAccount
from apps.portfolio.models import Holding, Position, StrategyPnL
from apps.portfolio.serializers import (
    HoldingSerializer,
    PositionSerializer,
    StrategyPnLSerializer,
)
from common.permissions import IsVerifiedUser
from common.utilities import success_response


class PortfolioSummaryView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Portfolio"], summary="Consolidated portfolio summary")
    def get(self, request):
        summary = analytics_services.get_consolidated_portfolio_summary(request.user)
        return success_response(data=summary)


class PortfolioPositionsView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Portfolio"],
        summary="List open positions across connected brokers",
        responses={200: PositionSerializer(many=True)},
    )
    def get(self, request):
        qs = Position.objects.filter(user=request.user).select_related(
            "instrument__exchange", "user_broker_account__broker"
        )
        return success_response(data=PositionSerializer(qs, many=True).data)


class PortfolioHoldingsView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Portfolio"],
        summary="List holdings across connected brokers",
        responses={200: HoldingSerializer(many=True)},
    )
    def get(self, request):
        qs = Holding.objects.filter(user=request.user).select_related(
            "instrument__exchange", "user_broker_account__broker"
        )
        return success_response(data=HoldingSerializer(qs, many=True).data)


class PortfolioPnLView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Portfolio"], summary="Portfolio and strategy-level P&L breakdown")
    def get(self, request):
        summary = analytics_services.get_consolidated_portfolio_summary(request.user)
        strategies = StrategyPnL.objects.filter(
            trade_execution__user=request.user
        ).select_related("trade_execution__recommendation")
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
        accounts = UserBrokerAccount.objects.filter(
            user=request.user, is_connected=True
        ).select_related("broker")
        synced = []
        for account in accounts:
            synced.append(analytics_services.sync_broker_account_portfolio(account))
        return success_response(
            data={"synced_accounts": synced},
            message="Portfolio synchronized.",
        )
