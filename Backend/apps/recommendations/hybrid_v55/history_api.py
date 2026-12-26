"""Read-only, direct-local investor view of the pinned Hybrid evidence.

The tenant's published research run authorizes presentation only. Never create
assignments, execution permissions, recommendations or signals here.
"""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from collections import defaultdict
from decimal import Decimal

from django.core.paginator import Paginator
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.views import APIView

from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from apps.subscriptions.strategy_access import HasStrategyPlan
from common import api_schema as schema
from common.permissions import IsVerifiedUser
from common.utilities import success_response

from ..options_radar.paper_report import private_report_allowed
from ..performance import matched_report
from ..performance.v55 import root as performance_root
from ..strategy_models import HybridResearchRun


STRATEGY = "v55-hybrid"
CAPITAL = 100000
PAGE_SIZE = 20


def history_available(request, org):
    """Published tenant scope authorizes the pinned matched overlay, not the stored run itself."""
    return bool(org and org.is_active and request.user.is_active and private_report_allowed(request)
                and OrganizationMembership.objects.filter(
                    user=request.user, organization=org, is_active=True,
                    role__role_name__in=("USER", "ORG_MEMBER"),
                    signup_plan__in=("SILVER", "GOLD", "PLATINUM")).exists()
                and HybridResearchRun.objects.filter(
                    organization=org, scope="archive", capital=CAPITAL,
                    published=True).exists())


def _clock(minute):
    minutes = 9 * 60 + 15 + minute
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _money(value):
    return float(Decimal(str(value)).quantize(Decimal(".01")))


def _daily_rows(ledger):
    groups = defaultdict(list)
    for row in ledger:
        groups[row["date"]].append(row)
    running = Decimal(0)
    days = []
    for day, rs in sorted(groups.items()):
        net = sum((Decimal(str(r["net"])) for r in rs), Decimal(0))
        running += net
        days.append(dict(date=day, trades=len(rs), wins=sum(r["net"] > 0 for r in rs),
                         losses=sum(r["net"] < 0 for r in rs),
                         net=_money(net), running_net=_money(running),
                         trade_rows=_trade_rows(rs)))
    return list(reversed(days))


def _trade_rows(ledger):
    return [dict(date=r["date"], ticker=r["ticker"], arm=r["arm"],
                 entry_time=_clock(r["minute"]), exit_time=_clock(r["exit_minute"]),
                 entry=r["entry"], stop=r["stop"], target=r["target"],
                 shares=r["shares"], reason=r["reason"], gross=r["gross"],
                 fees=r["fee"], net=r["net"])
            for r in sorted(ledger, key=lambda r: (
                r["date"], r["minute"], r["exit_minute"], r["ticker"]), reverse=True)]


class HybridHistory(APIView):
    permission_classes = [IsVerifiedUser, HasStrategyPlan]

    @extend_schema(
        responses={200: schema.success("HybridHistory",
            strategy=serializers.CharField(),
            kind=serializers.CharField(),
            reference_capital=serializers.IntegerField(),
            summary=serializers.DictField(required=False),
            rows=serializers.ListField(child=serializers.DictField(), required=False),
            pagination=serializers.DictField(required=False))},
    )
    def get(self, request):
        org = resolve_request_organization(request, required=True)
        if not history_available(request, org):
            raise PermissionDenied("Hybrid historical evidence unavailable for this workspace.")
        kind = request.query_params.get("kind", "summary")
        if kind not in ("summary", "days", "trades"):
            raise ValidationError("Unsupported Hybrid history type.")
        try:
            page = int(request.query_params.get("page", "1"))
            if page < 1:
                raise ValueError("Invalid page")
        except ValueError as exc:
            raise ValidationError("Invalid page.") from exc
        try:
            scenario = matched_report.ra_scenario(
                performance_root(), "archive", CAPITAL, include_ledger=kind != "summary")
            if scenario is None:
                raise NotFound("Verified Hybrid historical evidence is unavailable.")
            h = scenario["summary"]
            if not h["comparison_manifest_checked"]:
                raise ValueError("Unverified comparison manifest")
            summary = dict(
                capital=h["capital"], net=h["net"], trades=h["trades"],
                days=h["days"], wins=h["wins"], losses=h["losses"],
                win_rate=h["win_rate"], drawdown=h["dd"], fees=h["fees"],
                pending=h["pending"], archive_sessions=h["baseline_manifest_sessions"],
                equity_points=h["equity_points"], start=str(scenario["start"]),
                end=str(scenario["end"]), report_version=scenario["version"],
                cost_model=matched_report.COST_MODEL,
                limitations=("Verified local matched replay; separate from the stored legacy research run "
                             "and any forward records. " + matched_report.LIMITATIONS),
            )
            data = dict(strategy=STRATEGY, kind=kind, reference_capital=CAPITAL)
            if kind == "summary":
                data["summary"] = summary
            else:
                ledger = scenario["ledger"]
                if len(ledger) != summary["trades"]:
                    raise ValueError("Invalid ledger count")
                rows = _daily_rows(ledger) if kind == "days" else _trade_rows(ledger)
                search = request.query_params.get("search", "").strip().upper()[:80]
                if search:
                    rows = [r for r in rows if search in
                            f"{r['date']} {r.get('ticker', '')}".upper()]
                paginator = Paginator(rows, PAGE_SIZE)
                current = paginator.get_page(page)
                data.update(rows=list(current.object_list),
                            pagination=dict(page=current.number, pages=paginator.num_pages,
                                            count=paginator.count, page_size=PAGE_SIZE))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise ValidationError("Verified Hybrid historical evidence is unavailable.") from exc
        response = success_response(data=data)
        response["Cache-Control"] = "private, no-store"
        return response
