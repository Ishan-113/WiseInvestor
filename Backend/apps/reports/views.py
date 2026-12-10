"""
Performance reporting service strictly separating live broker-verified executions
from historical admin-reported outcomes.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.analytics.services import _execution_org_q
from apps.organizations.context import resolve_organization_scope
from apps.portfolio.models import StrategyPnL
from apps.recommendations.models import Recommendation, RecommendationOutcome
from common.permissions import IsVerifiedUser, is_platform_super_admin
from common.utilities import success_response


def build_performance_report(
    *,
    user,
    period: str = "monthly",
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
) -> dict:
    now = datetime.now(timezone.utc)
    days = {"daily": 1, "weekly": 7, "monthly": 30}.get(period.lower(), 30)
    since = now - timedelta(days=days)

    live_qs = StrategyPnL.objects.filter(
        trade_execution__user=user,
        trade_execution__initiated_at__gte=since,
    )
    hist_qs = RecommendationOutcome.objects.filter(
        recommendation__recommendation_type=Recommendation.RecommendationType.HISTORICAL,
        outcome_date__gte=since.date(),
    )
    if organization is not None or standalone_only:
        live_qs = live_qs.filter(
            _execution_org_q(
                "trade_execution__",
                organization=organization,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )
        if organization is None:
            hist_qs = hist_qs.filter(recommendation__organization__isnull=True)
        elif include_unscoped:
            hist_qs = hist_qs.filter(
                Q(recommendation__organization=organization)
                | Q(recommendation__organization__isnull=True)
            )
        else:
            hist_qs = hist_qs.filter(recommendation__organization=organization)

    live_pnls = list(live_qs)
    live_gross = sum((p.gross_realized_pnl for p in live_pnls), Decimal("0.00"))
    live_net = sum((p.net_realized_pnl for p in live_pnls), Decimal("0.00"))
    live_unrealized = sum((p.unrealized_pnl for p in live_pnls), Decimal("0.00"))

    historical_outcomes = list(hist_qs)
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
        org, include_unscoped = resolve_organization_scope(request)
        return success_response(
            data=build_performance_report(
                user=request.user,
                period=period,
                organization=org,
                include_unscoped=include_unscoped,
                standalone_only=(org is None and not is_platform_super_admin(request.user)),
            )
        )
