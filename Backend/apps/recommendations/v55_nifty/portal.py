"""Private analyst desk. Browser polling is a CSRF-protected write."""
from datetime import datetime, time, timedelta
from decimal import Decimal
import json
import logging

import requests
from django.contrib import messages
from django.db.models import F
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render

from apps.organizations.researcher_views import _ResearcherWorkspaceBaseView
from ..options_radar.paper_report import private_report_allowed
from ..v55 import paper
from ..v55.portal import _analyst_kite_membership
from ..v55.scheduler import trading_day
from . import engine, market, research
from .models import NiftyPaperSession

logger = logging.getLogger(__name__)


def configuration(post):
    cfg = dict(engine.DEFAULTS)
    for field, lower, upper in (
        ("capital", 1000, 10000000), ("risk_bps", 1, 200), ("spread_bps", 1, 500),
        ("slippage_bps", 0, 100), ("charges_bps", 1, 500),
    ):
        cfg[field] = int(post.get(field, cfg[field]))
        if not lower <= cfg[field] <= upper:
            raise ValueError(f"{field} must be between {lower} and {upper}")
    for field, choices in (("expiry_mode", ("weekly", "monthly")), ("strike_mode", ("all", "ATM", "ITM"))):
        cfg[field] = post.get(field, cfg[field])
        if cfg[field] not in choices:
            raise ValueError(f"Invalid {field}")
    return cfg


def poll(session, start, now):
    if not session.active:
        return
    state = session.state
    query = NiftyPaperSession.objects.filter(pk=session.pk, revision=session.revision, active=True)
    if now >= start + timedelta(minutes=375):
        query.update(active=False, revision=session.revision + 1,
                     state=dict(state, status="Closed"))
        return
    if not start <= now:
        return
    if state.get("requested_at"):
        interval = 75 if state.get("poll_in_progress") else 12
        if engine.stamp(state["requested_at"]) > now - timedelta(seconds=interval):
            return
    state.update(requested_at=now.isoformat(), poll_in_progress=True)
    if not query.update(revision=session.revision + 1, state=state):
        return
    try:
        quotes, at, boundary = market.observe(session.organization_id, state, start)
        minute = paper.offset(at)
        within_confirmation = timedelta(0) <= at - boundary <= timedelta(seconds=55)
        if state.get("entry_boundary") != boundary.isoformat():
            state.update(entry_boundary=boundary.isoformat(), evaluated_symbols=[])
        bars = state.get("bars", {})
        entry_issue = ("NIFTY underlying quote missing or stale" if state.get("underlying") is None else
                       "Confirmation quote arrived outside the 55-second execution window"
                       if not within_confirmation else "")
        engine.apply(state, quotes, bars, at, minute, entry_issue=entry_issue, boundary=boundary)
        status = "Monitoring PAPER"
    except (ValueError, KeyError, TypeError, TimeoutError, RuntimeError, requests.RequestException) as exc:
        logger.info("Nifty PAPER market observation failed (%s)", type(exc).__name__)
        status = "Market data unavailable"
        reason = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, requests.RequestException) else status
        state["rows"] = []
        bar_map = state.get("bars") if isinstance(state.get("bars"), dict) else {}
        for contract in state.get("contracts", []):
            bars = bar_map.get(contract["symbol"])
            state["rows"].append(dict(
                contract, reason=reason, decision_at=paper.now().isoformat(), quote_at=None,
                last_trade_at=None, quote_fresh=False, trade_fresh=False,
                bid_depth=[], ask_depth=[], candle_boundary=state.get("bar_boundary"),
                completed_candle_count=len(bars) if isinstance(bars, list) else 0,
            ))
        state["issue"] = reason
    else:
        state.pop("issue", None)
    history = state.setdefault("report", [])
    if state.get("rows"):
        history.append(dict(at=paper.now().isoformat(), rows=state["rows"]))
    state.update(status=status, poll_in_progress=False)
    NiftyPaperSession.objects.filter(pk=session.pk, revision=session.revision + 1, active=True).update(state=state)


class NiftyPaperDesk(_ResearcherWorkspaceBaseView):
    required_permissions = ("recommendations.view_recommendation", "recommendations.add_recommendation")

    def dispatch(self, request, *args, **kwargs):
        response = super().dispatch(request, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def allowed(self, request):
        return private_report_allowed(request) and _analyst_kite_membership(request.user, self.organization)

    def sessions(self):
        return NiftyPaperSession.objects.filter(organization=self.organization)

    def get(self, request, organization_slug):
        if not self.allowed(request):
            return HttpResponseForbidden("Local organization research analyst only.")
        now = paper.now()
        session = self.sessions().order_by("-day").first()
        if request.GET.get("day"):
            try:
                day = datetime.strptime(request.GET["day"], "%Y-%m-%d").date()
            except ValueError:
                return HttpResponse(status=400)
            session = self.sessions().filter(day=day).first()
        state = session.state if session else {}
        session_version = state.get("version", engine.VERSION)
        _, _, time_exit_minute, _ = engine.version_rules(session_version)
        status = state.get("status", "Ready")
        if session and not session.active and not status.startswith("Closed"):
            status = "Stopped"
        if session and session.active and (session.day < now.date() or paper.offset(now) >= 375):
            status = "Session ended"
        past_exit = session and (session.day < now.date() or paper.offset(now) >= time_exit_minute)
        if (status in ("Stopped", "Closed", "Session ended") or past_exit) and any(
            "exit_at" not in t for t in state.get("trades", [])
        ):
            status += " · open positions unresolved"
        if status == "Monitoring PAPER" and not engine.fresh(state.get("observed_at"), now, 45):
            status = "PAPER observation stale · waiting for fresh quotes"
        historical_report = state.get("historical_report") or research.DEFAULT_HISTORICAL_REPORT
        if request.GET.get("export") == "json" and session:
            response = JsonResponse(dict(strategy="V55 Nifty", mode="PAPER", day=session.day.isoformat(), active=session.active,
                                         **dict(state, status=status)))
            response["Content-Disposition"] = f'attachment; filename="v55-nifty-paper-{session.day}.json"'
            return response
        trades = state.get("trades", [])
        closed = [t for t in trades if "net" in t]
        open_positions = [t for t in trades if "net" not in t]
        net = sum(Decimal(t["net"]) for t in closed)
        cfg = state.get("config", engine.DEFAULTS)
        rows = [row for row in state.get("rows", []) if (
            request.GET.get("side", "") in ("", row["side"]) and
            request.GET.get("moneyness", "") in ("", row["moneyness"]))]
        return render(request, "organization/recommendations/nifty_paper.html", {
            **self.get_context_data(), "active_nav": "org_strategy_desk", "page_title": "V55 Nifty",
            "config": cfg, "state": state, "status": status,
            "session": session, "rows": rows, "closed": closed, "positions": open_positions,
            "balance": cfg["capital"] + net, "net": net, "version": session_version,
            "historical_report": historical_report,
            "v1_v2_comparison": research.v1_v2_comparison(),
            "research_variants": research.RESEARCH_VARIANTS,
            "days": self.sessions().order_by("-day").values_list("day", flat=True)[:30],
            "can_poll": bool(session and session.active and session.day == now.date()
                             and session.analyst_id == request.user.pk and paper.offset(now) < 375),
        })

    def post(self, request, organization_slug):
        if not self.allowed(request):
            return HttpResponseForbidden("Local organization research analyst only.")
        now = paper.now()
        start = datetime.combine(now.date(), time(9, 15), tzinfo=paper.IST)
        action = request.POST.get("action")
        session = self.sessions().filter(day=now.date()).first()
        if action == "start":
            try:
                cfg = configuration(request.POST)
                if not trading_day(now.date(), automatic=True) or not (
                    0 <= paper.offset(now) < (375 if session and session.state.get("contracts") else 15)
                ):
                    raise ValueError("Start during the regular NSE opening range, 09:15–09:30 IST")
                if session:
                    if not session.state.get("contracts") and not session.active:
                        new_state = dict(session.state, config=cfg, version=engine.VERSION,
                                         status="Selecting contracts", poll_in_progress=False, requested_at=None)
                        self.sessions().filter(pk=session.pk, active=False, revision=session.revision).update(
                            active=True, revision=F("revision") + 1, state=new_state)
                    elif session.analyst_id != request.user.pk or session.state.get("config") != cfg:
                        raise ValueError("Session owner and frozen configuration are required to resume")
                    else:
                        self.sessions().filter(pk=session.pk, active=False, revision=session.revision).update(
                            active=True, revision=F("revision") + 1,
                            state=dict(session.state, status="Resumed", poll_in_progress=False, requested_at=None))
                else:
                    self.sessions().get_or_create(day=now.date(), defaults={"organization": self.organization,
                        "analyst": request.user, "state": dict(config=cfg, version=engine.VERSION,
                                                               status="Selecting contracts")})
            except ValueError as exc:
                messages.error(request, str(exc))
        elif action == "import_history":
            try:
                upload = request.FILES.get("report_file")
                if upload is not None:
                    if upload.size is not None and upload.size > 200000:
                        raise ValueError("Historical report exceeds 200 KB limit")
                    raw_bytes = upload.read(200001)
                    if len(raw_bytes) > 200000:
                        raise ValueError("Historical report exceeds 200 KB limit")
                    raw = raw_bytes.decode("utf-8")
                else:
                    raw = request.POST.get("report_json", "")
                    if len(raw.encode("utf-8")) > 200000:
                        raise ValueError("Historical report exceeds 200 KB limit")
                payload = json.loads(raw)
                report = research.validate_historical_report(payload)
                target_session = self.sessions().order_by("-day").first()
                if target_session:
                    updated = dict(target_session.state, historical_report=report)
                    self.sessions().filter(pk=target_session.pk, revision=target_session.revision).update(
                        revision=F("revision") + 1, state=updated)
                else:
                    self.sessions().create(
                        organization=self.organization, analyst=request.user,
                        day=now.date(), active=False,
                        state=dict(config=dict(engine.DEFAULTS), version=engine.VERSION,
                                   status="Ready", historical_report=report),
                    )
                messages.success(request, f"Historical report imported: {report['status']}")
            except (ValueError, UnicodeDecodeError) as exc:
                messages.error(request, f"Invalid historical report: {exc}")
        elif action in ("observe", "stop"):
            if not session or session.analyst_id != request.user.pk:
                return HttpResponseForbidden("Only the session analyst may control this scan.")
            if action == "stop":
                self.sessions().filter(pk=session.pk, active=True).update(
                    active=False, revision=F("revision") + 1)
            elif trading_day(now.date(), automatic=True):
                poll(session, start, now)
                return HttpResponse(status=204)
        else:
            return HttpResponseForbidden("Unsupported PAPER scan action.")
        return redirect(request.path)
