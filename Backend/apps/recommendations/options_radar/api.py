from math import isfinite
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from django.utils import timezone
from django.db.models import F, Q
from rest_framework.views import APIView
from common import api_schema as schema
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from apps.subscriptions.strategy_access import HasStrategyPlan
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from ..strategy_models import StrategyAssignment, StrategyDefinition, StrategyPreference, StrategyScan
from ..hybrid_v55.history_api import history_available
from ..hybrid_v55.engine import VERSION as HYBRID_VERSION
from ..hybrid_v55.publication import auto_publication_enabled, review_enabled, current_candidate
from ..hybrid_v55.order_review import assigned, current_review
from .engine import VERSION as RADAR_VERSION
from .service import LIVE_SOURCE, provider_approved


# Historical research records never grant live signal access or an order route.
V55 = "v55-long"
HYBRID = "v55-hybrid"
OPTIONS = "options-radar"


def _hybrid_plan(scan):
    result = scan.result
    if scan.source != "kite-hybrid-verified" or not isinstance(result, dict) or result.get("confirmed") is not True:
        return False
    prices = [result.get(k) for k in ("stop", "entry", "target")]
    try:
        return all(type(p) in (int, float) and isfinite(p) for p in prices) and 0 < prices[0] < prices[1] < prices[2]
    except OverflowError:
        return False


def display_catalog(request, org, pref, assigned):
    # The public simulation archive has the same verified/plan guard as this
    # endpoint and is available to standalone accounts. No tenant calls or
    # assigned signals are made available without organization membership.
    if org is None:
        if OrganizationMembership.objects.filter(user=request.user).exists():
            return []
        return [dict(code=V55, name="V55 Long", subtitle="NSE cash equity / Intraday",
                     description="Opening-session momentum and breakout strategy.",
                     available=False, details_available=True,
                     status="Historical backtest only; no organization selected")]
    if not org.is_active or not request.organization_membership:
        return []
    known = dict(StrategyDefinition.objects.filter(
        organization=org, code__in=(V55, HYBRID, OPTIONS)
    ).values_list("code", "enabled"))
    # Match the established v55_selected() policy of PaperFeed/review APIs.
    # A new confirmed match still checks explicit assignment at onboarding.
    available = pref is None or (pref.completed and V55 in pref.codes)
    hybrid_assignment = assigned.get(HYBRID, {})
    hybrid_available = bool(hybrid_assignment.get("enabled") is True and
                            hybrid_assignment.get("version") == HYBRID_VERSION)
    rows = [dict(code=V55, name="V55 Long", subtitle="NSE cash equity / Intraday",
                 description="Opening-session momentum and breakout strategy.",
                 available=available, details_available=available,
                 status="Available" if available else "Not available in this workspace"),
            dict(code=HYBRID, name="V55 Hybrid", subtitle="NSE cash equity / Intraday",
                 description="V55-first strategy with weighted fallback and compression breakout.",
                 available=hybrid_available, details_available=history_available(request, org),
                 status=(("Awaiting verified market signals" if auto_publication_enabled(org) else "Awaiting analyst-approved signals") if hybrid_available else
                         "Investor publication not enabled; analyst scanner is separate." if HYBRID not in known else
                         "Strategy not assigned or enabled"), execution_available=hybrid_available and review_enabled(org))]
    if OPTIONS in known:
        eligible = assigned.get(OPTIONS, {}).get("enabled") is True
        rows.append(dict(code=OPTIONS, name="Options Radar", subtitle="NSE options",
                         description="Options-chain analysis and defined-risk spread evaluation.",
                         available=eligible, details_available=False,
                         status="Awaiting analyst-approved signals" if eligible else "Strategy not assigned or enabled",
                         execution_available=False))
    # Preserve the existing assigned-strategy feed for future approved codes;
    # unassigned custom strategy names or private diagnostics are not cataloged.
    for code, entry in assigned.items():
        if code not in (V55, HYBRID, OPTIONS):
            rows.append(dict(code=code, name=entry["name"], subtitle="Strategy",
                             description="", available=entry["enabled"] is True,
                             details_available=False,
                             status="Not available for execution"))
    return rows


class AssignedStrategySignals(APIView):
    """Read-only investor feed. Catalog metadata does not grant access."""
    permission_classes=[IsVerifiedUser, HasStrategyPlan]

    @extend_schema(
        responses={200: schema.success("AssignedSignals",
            catalog=serializers.ListField(child=serializers.DictField()),
            strategies=serializers.ListField(child=serializers.DictField()),
            signals=serializers.ListField(child=serializers.DictField()))},
    )
    def get(self,request):
        org=resolve_request_organization(request,required=False)
        if org is None:
            response=success_response(data={"catalog":display_catalog(request, None, None, {}),"strategies":[],"signals":[]})
            response["Cache-Control"]="private, no-store"
            return response
        assignments=StrategyAssignment.objects.filter(membership__user=request.user,
            membership__is_active=True,membership__organization=org, membership__organization__is_active=True,
            strategy__organization=org,enabled=True)
        pref = StrategyPreference.objects.filter(membership__user=request.user, membership__organization=org, membership__is_active=True).first()
        if pref is not None:
            assignments = assignments.filter(strategy__code__in=pref.codes[:2] if pref.completed else [])
        # A historical run or arbitrary version must not grant Hybrid feed access.
        assignments = assignments.filter(~Q(strategy__code=HYBRID) | Q(strategy__version=HYBRID_VERSION))
        strategies=[dict(code=a.strategy.code,name=a.strategy.name,version=a.strategy.version,enabled=a.strategy.enabled)
                    for a in assignments.select_related("strategy")]
        catalog=display_catalog(request,org,pref,{row["code"]:row for row in strategies})
        clock=timezone.now()
        if not assigned(request.user, org):
            assignments=assignments.exclude(strategy__code=HYBRID)
        rows=StrategyScan.objects.filter(strategy_id__in=assignments.values("strategy_id"),
            strategy__enabled=True,status="published",published_at__lte=clock,observed_at__lte=clock,published_by__isnull=False,expires_at__gt=clock,version=F("strategy__version")
            ).filter(~Q(strategy__code=HYBRID) | Q(source="kite-hybrid-verified", result__confirmed=True))
        if provider_approved(org):
            rows=rows.filter(~Q(strategy__code=OPTIONS) | Q(source=LIVE_SOURCE, version=RADAR_VERSION, result__verified_live=True, result__confirmed=True))
        else:
            rows=rows.exclude(strategy__code=OPTIONS)
        rows=rows.select_related("strategy").order_by("-observed_at")
        # Hybrid entries must be current-version published normalized trade plans;
        # this is a read-only feed, not an execution or market-data permission.
        signals=[]
        for s in rows[:100]:
            if s.strategy.code==HYBRID and (not _hybrid_plan(s) or
                    (auto_publication_enabled(s.strategy.organization) and not current_candidate(s,clock))):
                continue
            rec=current_review(s,request.user,clock) if s.strategy.code==HYBRID else None
            result=s.result
            if rec:
                leg=rec.legs.get()
                result=dict(result, entry=float(leg.entry_price_max), stop=float(leg.stop_loss_price),
                            target=float(leg.target_price), execution_available=True)
            signals.append(dict(id=s.pk,strategy=s.strategy.code,strategy_name=s.strategy.name,version=s.version,
                symbol=s.symbol,source=s.source,observed_at=s.observed_at.isoformat(),expires_at=s.expires_at.isoformat(),
                result=result,execution_enabled=bool(rec),live_review_id=rec.pk if rec else None))
        if any(signal["strategy"] == HYBRID for signal in signals):
            for item in catalog:
                if item["code"] == HYBRID:
                    item["status"] = "Published signals available"
        response=success_response(data={"catalog":catalog,"strategies":strategies,"signals":signals})
        response["Cache-Control"]="private, no-store"
        return response
