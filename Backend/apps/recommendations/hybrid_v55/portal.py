from collections import Counter
from datetime import date
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden
from django.shortcuts import render
from apps.organizations.researcher_views import _ResearcherWorkspaceBaseView
from ..options_radar.paper_report import private_report_allowed
from ..strategy_models import HybridResearchRun
from ..v55.rules import minute
from .reports import RULES, CAUTION, SCOPES


def comparison_context(request, organization, *, include_ledger=False):
    """Only the tenant's local, validated research results are comparable."""
    scope=request.GET.get("scope","archive")
    wallet=request.GET.get("wallet","100000")
    if scope not in SCOPES:scope="archive"
    if wallet not in ("20000","100000"):wallet="100000"
    run=None
    if private_report_allowed(request):
        runs=HybridResearchRun.objects.filter(organization=organization,scope=scope,capital=int(wallet),published=True)
        if not include_ledger:
            runs=runs.defer("ledger")
        run=runs.order_by("-created_at").first()
    scope_label={"archive":"Broad original archive","archive common":"Matched archive (496 stocks)","kite":"Kite (496 stocks)"}[scope]
    original=run.summary.get("original_v55") if run else None
    comparison=None
    if original:
        hybrid=run.summary
        comparison={"original":original,"hybrid":hybrid,"delta":round(hybrid["net"]-original["net"],2),
                    "day_delta":hybrid["days"]-original["days"],
                    "years":[(y,original["years"].get(y),hybrid["years"].get(y)) for y in sorted(set(original["years"])|set(hybrid["years"]))]}
    return dict(run=run,scope=scope,wallet=wallet,scope_label=scope_label,comparison=comparison)


class HybridResearchDesk(_ResearcherWorkspaceBaseView):
    required_permissions = ("recommendations.view_recommendation","recommendations.add_recommendation")

    def get(self,request,organization_slug):
        if not private_report_allowed(request):
            return HttpResponseForbidden("Local research only.")
        context=comparison_context(request,self.organization,include_ledger=True)
        run=context["run"]
        trades=Paginator(list(reversed(run.ledger)) if run else [],10).get_page(request.GET.get("page"))
        for t in trades.object_list:
            t["display_date"]=date.fromisoformat(t["date"])
            t["entry_time"]=minute(t["minute"])
            t["exit_time"]=minute(t["exit_minute"])
        counts=Counter("Compression breakout" if t.get("arm")=="new compression" else "Weighted Risky / V55" for t in run.ledger) if run else {}
        response=render(request,"organization/recommendations/hybrid_v55.html",{
            **self.get_context_data(),"active_nav":"org_strategy_desk","page_title":"V55 Hybrid",
            **context,"trades":trades,"current_model":"hybrid",
            "rules":RULES,"caution":CAUTION,"counts":dict(counts)})
        response["Cache-Control"]="private, no-store"
        return response


