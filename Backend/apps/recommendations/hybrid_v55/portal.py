from collections import Counter
from datetime import date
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
        for t in trades.object_list:
            t["display_date"]=date.fromisoformat(t["date"])
            t["entry_time"]=minute(t["minute"])
            t["exit_time"]=minute(t["exit_minute"])
        counts=Counter("Compression breakout" if t.get("arm")=="new compression" else "Weighted Risky / V55" for t in run.ledger) if run else {}
        forward_state=forward.read_state(self.organization.pk,paper.now().date())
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
        import json
        from django.conf import settings
        from ..models import Recommendation
        from ..v55.review import auto_publication_status
        from . import features
        from .review import HYBRID_PREFIX
        today = paper.now().date()
        hybrid_live_enabled = bool(getattr(settings, "HYBRID_KITE_PIPELINE_ENABLED", False))
        hybrid_auto_status = auto_publication_status(self.organization, "hybrid")
        strict_eligible_count = total_mapped_count = ineligible_count = None
        manifest_file = features.cache_root() / f"strict_eligible_{today.isoformat()}.json"
        try:
            data = json.loads(manifest_file.read_text(encoding="utf8"))
            eligible, total = data["strict_validated_count"], data["total_mapped_universe"]
            if (data["validated_as_of"] == today.isoformat() and data["manifest_label"] == "STRICT_ELIGIBLE_V55_HYBRID"
                    and type(eligible) is int and type(total) is int and 0 <= eligible <= total
                    and isinstance(data["validated_symbols"], dict) and len(data["validated_symbols"]) == eligible):
                strict_eligible_count, total_mapped_count, ineligible_count = eligible, total, total - eligible
        except (OSError, ValueError, TypeError, KeyError):
            pass
        published_calls = list(
            Recommendation.objects.filter(
                organization=self.organization,
                recommendation_code__startswith=f"{HYBRID_PREFIX}{today.isoformat()}-",
                status=Recommendation.Status.PUBLISHED,
            )
            .order_by("-published_at", "-created_at")[:20]
        )
        kite_connected = bool(
            (forward_state.get("counts") or {}).get("mapped")
            or forward_state.get("status") in ("running", "complete")
        )
        diagnostic_report = _diagnostic_scanner_report(self.organization.pk, today, request.GET)
        response = render(request, "organization/recommendations/hybrid_v55.html", {
            **self.get_context_data(), "active_nav": "org_strategy_desk", "page_title": "V55 Hybrid",
            **context, "trades": trades, "current_model": "hybrid",
            "rules": RULES, "caution": CAUTION, "counts": dict(counts),
            "forward_state": forward_state, "forward_shortlist": forward_shortlist,
            "forward_arm_counts": dict(forward_arm_counts), "archived_replay": archived_replay, "replay_day": replay_day,
            "hybrid_live_enabled": hybrid_live_enabled, "hybrid_auto_status": hybrid_auto_status,
            "total_mapped_count": total_mapped_count, "strict_eligible_count": strict_eligible_count, "ineligible_count": ineligible_count,
            "published_calls": published_calls, "today_date": today, "kite_connected": kite_connected,
            "diagnostic_report": diagnostic_report,
            "forward_controls": bool(_analyst_kite_membership(request.user, self.organization))})
        response["Cache-Control"]="private, no-store"
        return response


def _diagnostic_scanner_report(org_id, day, params):
    raw = forward.read_diagnostic_report(org_id, day)
    if not raw:
        return None
    query = (params.get("stock") or "").strip().upper()[:50]
    selected = (params.get("group") or "").strip()
    group_order = [
        "Strict-eligible opening candidates",
        "Insufficient history (<200 sessions)",
        "Opening momentum rejected",
        "Stale / missing opening quotes",
    ]
    grouped = {}
    filtered = []
    for row in raw["records"]:
        if not isinstance(row, dict) or not isinstance(row.get("symbol"), str):
            continue
        grp = str(row.get("group") or "Other")
        grouped.setdefault(grp, []).append(row)
        if (not selected or grp == selected) and (not query or query in row["symbol"].upper()):
            filtered.append(row)
    ordered_groups = [
        (g, grouped[g]) for g in group_order if g in grouped
    ] + [
        (g, rows) for g, rows in grouped.items() if g not in group_order
    ]
    page = Paginator(filtered, 20).get_page(params.get("diag_page"))
    counts = raw["counts"]
    stale = int(counts.get("stale") or 0)
    recovered = int(counts.get("recovered") or 0)
    qr = raw.get("quote_recovery") or {
        "initial_count": stale + recovered,
        "recovered_count": recovered,
        "remaining_count": stale,
        "recovered_symbols": [],
        "initial_reasons": {},
        "retry_deadline": (raw.get("sources") or {}).get("attempt_0922_at") or "",
    }
    return {
        "is_retrospective": bool(raw.get("is_retrospective", True)),
        "incomplete_coverage": bool(raw.get("incomplete_coverage", True)),
        "caption": f"{day.strftime('%b %d')} · Captured opening data · {stale} quotes excluded · Diagnostic only",
        "quote_recovery": qr,
        "sources": raw.get("sources") or {},
        "counts": counts,
        "groups": [(g, len(rows), rows) for g, rows in ordered_groups],
        "query": query,
        "selected": selected,
        "page": page,
        "filtered": bool(query or selected or params.get("diag_page")),
    }


