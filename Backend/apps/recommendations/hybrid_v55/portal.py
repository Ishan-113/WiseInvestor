from collections import Counter, defaultdict
from datetime import date,timedelta
from types import SimpleNamespace
from math import fsum
from ..performance import matched_report
from ..performance.v55 import root as performance_root
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden
from django.shortcuts import render, redirect
from django.contrib import messages
from . import forward
from ..v55 import paper
from ..v55.portal import _analyst_kite_membership
from apps.organizations.researcher_views import _ResearcherWorkspaceBaseView
from ..options_radar.paper_report import private_report_allowed
from ..options_radar.portal import hybrid_publish_ids
from ..strategy_models import HybridResearchRun
from ..v55.rules import minute
from .reports import RULES, CAUTION, SCOPES


def comparison_context(request, organization, *, include_ledger=False):
    """Only the tenant's local, validated research results are comparable."""
    scope=request.GET.get("scope","archive")
    wallet=request.GET.get("wallet","100000")
    if scope not in SCOPES:scope="archive"
    if wallet not in ("20000","50000","100000","300000","500000"):wallet="100000"
    run=None
    reference_run=None
    if private_report_allowed(request):
        runs=HybridResearchRun.objects.filter(organization=organization,scope=scope,published=True)
        if not include_ledger:
            runs=runs.defer("ledger")
        run=runs.filter(capital=int(wallet)).order_by("-created_at").first()
        # The existing same-tenant research publication authorizes presentation
        # of the selected frozen local report, never a different capital's P&L.
        # For new reference capitals, a previous 1L record establishes the
        # existing research scope only. If the new snapshot is absent, the
        # selected scenario stays unavailable.
        reference_run=run
        if reference_run is None and wallet not in ("20000","100000"):
            reference_run=runs.filter(capital=100000).order_by("-created_at").first()
    report_error=False
    if reference_run is not None:
        # Keep the existing tenant-scoped published research authorization.
        # The local-only verified version is a presentation overlay, not a DB
        # publication, recommendation, strategy assignment or live signal.
        try:
            corrected=matched_report.ra_scenario(performance_root(),scope,wallet,include_ledger=include_ledger)
            if corrected is not None:
                # Display the selected pinned artifact period, not the legacy record dates.
                run=SimpleNamespace(**corrected)
        except (OSError,ValueError,KeyError):
            run=None
            report_error=True
    scope_label={"archive":"Broad original archive","archive common":"Matched archive (496 stocks)","kite":"Kite (496 stocks)"}[scope]
    original=run.summary.get("original_v55") if run else None
    comparison=None
    if original:
        hybrid=run.summary
        comparison={"original":original,"hybrid":hybrid,"delta":round(hybrid["net"]-original["net"],2),
                    "day_delta":hybrid["days"]-original["days"],
                    "years":[(y,original["years"].get(y),hybrid["years"].get(y)) for y in sorted(set(original["years"])|set(hybrid["years"]))]}
    return dict(run=run,scope=scope,wallet=wallet,scope_label=scope_label,comparison=comparison,
                report_error=report_error,matched_current=bool(run and run.version==matched_report.VERSION))


def daily_performance(ledger, page):
    """Group the selected Hybrid ledger. Never turn missing days into zero returns."""
    trades = defaultdict(list)
    for row in ledger:
        trades[row["date"]].append(row)
    days = Paginator(sorted(trades, reverse=True), 10).get_page(page)
    rows = []
    for key in days:
        entries = trades[key]
        net = None if any(t["reason"] == "pending" for t in entries) else round(fsum(t["net"] for t in entries), 2)
        rows.append({"day":date.fromisoformat(key), "entries":entries, "net":net})
    scale = max((abs(row["net"] or 0) for row in rows), default=0)
    for row in rows:
        row["width"] = round(100 * abs(row["net"]) / scale) if row["net"] and scale else 0
    days.object_list = rows
    return days


class HybridResearchDesk(_ResearcherWorkspaceBaseView):
    required_permissions = ("recommendations.view_recommendation","recommendations.add_recommendation")

    def post(self,request,organization_slug):
        if not private_report_allowed(request) or not _analyst_kite_membership(request.user,self.organization):
            return HttpResponseForbidden("Local research analyst only.")
        action=request.POST.get("action")
        if action=="run_paper" and set(request.POST)<={"csrfmiddlewaretoken","action","capital"}:
            try:capital=int(request.POST.get("capital","100000"))
            except (TypeError,ValueError):capital=0
            error=forward.start_scan(self.organization,request.user,capital)
        elif action=="prepare_market_candidate" and set(request.POST)<={"csrfmiddlewaretoken","action","symbol"}:
            from django.core.exceptions import ValidationError
            from .publication import prepare_candidate
            try:
                prepare_candidate(self.organization,request.user,request.POST.get("symbol",""),paper.now())
                messages.success(request,"Candidate prepared for analyst publication review. No order or publication.")
                return redirect(request.path + "#hybrid-publication")
            except ValidationError as exc:
                error=exc.messages[0]
        elif action=="stop_paper" and set(request.POST)<={"csrfmiddlewaretoken","action"}:
            error=forward.stop_scan(self.organization)
        else:return HttpResponseForbidden("Only private paper controls are available.")
        if error:messages.error(request,error)
        return redirect(request.path)

    def get(self,request,organization_slug):
        if not private_report_allowed(request):
            return HttpResponseForbidden("Local research only.")
        context=comparison_context(request,self.organization,include_ledger=True)
        run=context["run"]
        trades=Paginator(list(reversed(run.ledger)) if run else [],10).get_page(request.GET.get("page"))
        days = daily_performance(run.ledger if run else [], request.GET.get("days"))
        for t in trades.object_list + [entry for day in days for entry in day["entries"]]:
            t["display_date"]=date.fromisoformat(t["date"])
            t["entry_time"]=minute(t["minute"])
            t["exit_time"]=minute(t["exit_minute"])
        counts=Counter("Compression breakout" if t.get("arm")=="new compression" else "Weighted Risky / V55" for t in run.ledger) if run else {}
        clock=paper.now()
        forward_state=forward.read_state(self.organization.pk,clock.date())
        long_arm_signals=forward.inherited_long_observations(self.organization,clock,forward_state)
        from ..v55.portal import journal
        refresh=forward_state.get("status") in ("running","stopping") or (forward_state.get("status")!="not_started" and (journal(self.organization)/f"{clock.date()}.lock").exists())
        from .publication import CODE, VERSION, SOURCE, market_plan, auto_publication_enabled
        from ..strategy_models import StrategyDefinition,StrategyScan
        from django.core.exceptions import ValidationError
        definition=StrategyDefinition.objects.filter(organization=self.organization, code=CODE, version=VERSION).first()
        publication_configured=bool(definition and definition.enabled)
        automatic_publication=bool(publication_configured and auto_publication_enabled(self.organization))
        published_rows=[]
        published_count=0
        fresh_publication_count=0
        if definition:
            begin=clock.replace(hour=0,minute=0,second=0,microsecond=0)
            today_published=StrategyScan.objects.filter(strategy=definition,version=VERSION,source=SOURCE,
                status="published",published_at__gte=begin,published_at__lt=begin+timedelta(days=1),
                published_by__isnull=False)
            published_count=today_published.count()
            fresh_publication_count=today_published.filter(expires_at__gt=clock).count()
            published_rows=list(today_published.order_by("-observed_at")[:10])
        records = StrategyScan.objects.filter(strategy__organization=self.organization,
                                              strategy__code=CODE).select_related("strategy").order_by("-observed_at", "-pk")
        signals = Paginator(records, 20).get_page(request.GET.get("signals_page"))
        from apps.marketdata.local_kite_quotes import session_status
        controls = bool(_analyst_kite_membership(request.user, self.organization))
        can_review = controls and publication_configured and not automatic_publication
        publish_ids = hybrid_publish_ids(records, clock) if can_review else set()
        reviewable_symbols=[]
        if can_review:
            for row in forward_state["entries"]:
                symbol=row.get("ticker") if isinstance(row,dict) else None
                if symbol and (not definition.symbols or symbol in definition.symbols):
                    try:
                        market_plan(self.organization,symbol,clock)
                    except ValidationError:
                        continue
                    reviewable_symbols.append(symbol)
        forward_shortlist=Paginator(forward_state.get("shortlist",[]),10).get_page(request.GET.get("forward_page"))
        forward_arm_counts=Counter(t.get("arm","Unspecified") for t in forward_state["entries"] if isinstance(t,dict))
        replay_day=request.GET.get("replay_day","")
        archived_replay=None
        if replay_day and context["wallet"]=="20000" and context["matched_current"] and run:
            try:
                selected_day=date.fromisoformat(replay_day)
                if selected_day.isoformat()==replay_day and run.start<=selected_day<=run.end:
                    rows=[t for t in run.ledger if t["date"]==replay_day]
                    if rows and all(t["reason"]!="pending" for t in rows):
                        archived_replay=dict(day=selected_day,trades=rows,net=round(fsum(t["net"] for t in rows),2))
            except (ValueError,TypeError,KeyError,OverflowError):pass
        response=render(request,"organization/recommendations/hybrid_v55.html",{
            **self.get_context_data(),"active_nav":"org_strategies" if controls else "org_strategy_desk","page_title":"V55 Hybrid",
            **context,"trades":trades,"current_model":"hybrid",
            "rules":(RULES[:-1]+("0.5% modeled risk, whole shares, maximum three entries; no account allocation or cumulative daily turnover cap in this historical simulation.",) if context["matched_current"] else RULES),"caution":CAUTION,"counts":dict(counts),
            "forward_state":forward_state,"forward_shortlist":forward_shortlist,"reviewable_symbols":reviewable_symbols,
            "publication_configured":publication_configured,"automatic_publication":automatic_publication,
            "published_rows":published_rows,"published_count":published_count,"fresh_publication_count":fresh_publication_count,
            "forward_arm_counts":dict(forward_arm_counts),"long_arm_signals":long_arm_signals,"review_count":len(long_arm_signals)+len(forward_state["entries"]),"archived_replay":archived_replay,"replay_day":replay_day,
            "feed":session_status(org_id=self.organization.pk) if controls else None,
            "forward_controls":controls,"refresh":refresh,"days":days,"signals":signals,
            "hybrid_publish_ids":publish_ids,"signals_open":bool(publish_ids or request.GET.get("signals_page"))})
        response["Cache-Control"]="private, no-store"
        return response


