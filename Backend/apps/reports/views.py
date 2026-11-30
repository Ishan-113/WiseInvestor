"""
Performance reporting service strictly separating live broker-verified executions
from historical admin-reported outcomes.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.portfolio.models import StrategyPnL
from apps.recommendations.models import Recommendation, RecommendationOutcome
from common.permissions import IsVerifiedUser
from common.utilities import success_response


def build_performance_report(*, user, period: str = "monthly") -> dict:
    now = datetime.now(timezone.utc)
    days = {"daily": 1, "weekly": 7, "monthly": 30}.get(period.lower(), 30)
    since = now - timedelta(days=days)

    live_pnls = list(
        StrategyPnL.objects.filter(
            trade_execution__user=user,
            trade_execution__initiated_at__gte=since,
        )
    )
    live_gross = sum((p.gross_realized_pnl for p in live_pnls), Decimal("0.00"))
    live_net = sum((p.net_realized_pnl for p in live_pnls), Decimal("0.00"))
    live_unrealized = sum((p.unrealized_pnl for p in live_pnls), Decimal("0.00"))

    historical_outcomes = list(
        RecommendationOutcome.objects.filter(
            recommendation__recommendation_type=Recommendation.RecommendationType.HISTORICAL,
            outcome_date__gte=since.date(),
        )
    )
    hist_net = sum((o.net_pnl for o in historical_outcomes), Decimal("0.00"))

    return {
        "period": period.lower(),
        "since": since.isoformat(),
        "until": now.isoformat(),
        "live_broker_verified": {
            "executions_count": len(live_pnls),
            "gross_realized_pnl": str(live_gross.quantize(Decimal("0.01"))),
            "net_realized_pnl": str(live_net.quantize(Decimal("0.01"))),
            "unrealized_pnl": str(live_unrealized.quantize(Decimal("0.01"))),
        },
        "historical_reported": {
            "label": "HISTORICAL (Admin Reported - Not Live User Executions)",
            "outcomes_count": len(historical_outcomes),
            "reported_net_pnl": str(hist_net.quantize(Decimal("0.01"))),
        },
    }


class PerformanceReportView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Reports"], summary="Daily/weekly/monthly performance report")
    def get(self, request):
        period = request.query_params.get("period", "monthly")
        return success_response(
            data=build_performance_report(user=request.user, period=period)
        )
