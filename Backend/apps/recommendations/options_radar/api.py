from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from django.utils import timezone
from django.db.models import F
from rest_framework.views import APIView
from common import api_schema as schema
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from apps.subscriptions.strategy_access import HasStrategyPlan
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from ..strategy_models import StrategyAssignment, StrategyDefinition, StrategyPreference, StrategyScan
from ..hybrid_v55.history_api import history_available


# Product names and short, non-sensitive descriptions only. The Hybrid research
# run is deliberately NOT a StrategyDefinition/assignment, signal or order.
V55 = "v55-long"
HYBRID = "v55-hybrid"
OPTIONS = "options-radar"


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
        organization=org, code__in=(V55, OPTIONS)
    ).values_list("code", "enabled"))
    # Match the established v55_selected() policy of PaperFeed/review APIs.
    # A new confirmed match still checks explicit assignment at onboarding.
    available = pref is None or (pref.completed and V55 in pref.codes)
    rows = [dict(code=V55, name="V55 Long", subtitle="NSE cash equity / Intraday",
                 description="Opening-session momentum and breakout strategy.",
                 available=available, details_available=available,
                 status="Available" if available else "Not available in this workspace"),
            dict(code=HYBRID, name="V55 Hybrid", subtitle="NSE cash equity / Intraday",
                 description="V55-first strategy with weighted fallback and compression breakout.",
                 available=assigned.get(HYBRID, {}).get("enabled") is True, details_available=history_available(request, org),
                 status="Not available for execution")]
    if OPTIONS in known:
        eligible = assigned.get(OPTIONS, {}).get("enabled") is True
        rows.append(dict(code=OPTIONS, name="Options Radar", subtitle="NSE options",
                         description="Options-chain analysis and defined-risk spread evaluation.",
                         available=eligible, details_available=False,
                         status="Not available for execution"))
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
        strategies=[dict(code=a.strategy.code,name=a.strategy.name,version=a.strategy.version,enabled=a.strategy.enabled)
                    for a in assignments.select_related("strategy")]
        catalog=display_catalog(request,org,pref,{row["code"]:row for row in strategies})
        rows=StrategyScan.objects.filter(strategy_id__in=assignments.values("strategy_id"),
            strategy__enabled=True,status="published",published_at__isnull=False,published_by__isnull=False,expires_at__gt=timezone.now(),version=F("strategy__version")
            ).select_related("strategy").order_by("-observed_at")[:100]
        signals=[dict(id=s.pk,strategy=s.strategy.code,strategy_name=s.strategy.name,version=s.version,
                      symbol=s.symbol,source=s.source,observed_at=s.observed_at.isoformat(),expires_at=s.expires_at.isoformat(),
                      result=s.result,execution_enabled=False) for s in rows]
        # Only published Recommendations can supply Hybrid rows, never scans or research ledgers.
        signals = [row for row in signals if row["strategy"] != HYBRID]
        hybrid = next((row for row in strategies if row["code"] == HYBRID and row["enabled"]), None)
        if hybrid:
            from ..hybrid_v55.review import HYBRID_PREFIX, review_is_current, publication_is_current
            from ..models import Recommendation
            from ..views import _get_subscriber_recommendations_qs, _recommendation_list_access

            now = timezone.now()
            accessible = _recommendation_list_access(request.user)
            recommendations = _get_subscriber_recommendations_qs(request).filter(
                organization=org, recommendation_code__startswith=HYBRID_PREFIX,
                recommendation_type=Recommendation.RecommendationType.LIVE,
                status__in=[Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE],
                published_at__lte=now, entry_start__lte=now, entry_end__gt=now,
            ).order_by("-published_at")[:100]
            signals.extend(dict(strategy=HYBRID, version=hybrid["version"], recommendation_id=rec.pk,
                                symbol=rec.underlying_symbol, expires_at=rec.entry_end.isoformat(),
                                execution_enabled=review_is_current(rec, request.user, now))
                           for rec in recommendations if accessible(rec) and publication_is_current(rec, now))
            from ..hybrid_v55.owner_preview import get_owner_preview_signals
            pub_syms = {row.get("symbol") for row in signals if row.get("strategy") == HYBRID}
            for preview_row in get_owner_preview_signals(request.user, org, now.astimezone(timezone.get_current_timezone()).date(), now, version=hybrid["version"]):
                if preview_row["symbol"] not in pub_syms:
                    signals.append(preview_row)
        response=success_response(data={"catalog":catalog,"strategies":strategies,"signals":signals})
        response["Cache-Control"]="private, no-store"
        return response
