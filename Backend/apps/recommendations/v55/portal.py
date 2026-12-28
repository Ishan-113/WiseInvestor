import json
import logging
import secrets
import time
import requests
from django.core import signing
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.urls import reverse
from django.views.decorators.cache import never_cache
from common.exceptions import BrokerIntegrationError
from integrations.brokers.zerodha_client import ZerodhaKiteClient
import os
import threading
from decimal import Decimal, ROUND_HALF_UP, ROUND_UP
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib import messages
from django.db import close_old_connections
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator
from django.views import View

from apps.accounts.models import Role
from apps.marketdata.local_kite_quotes import (
    LOOPBACK, active_local_kite_session, local_session_path,
    read_local_kite_session, save_local_kite_session, company_org_id, session_status,
)
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.risk_controls import blocked_scopes
from apps.organizations.portal_utils import (
    SuperAdminRequiredMixin, is_platform_super_admin, is_valid_superadmin_user, user_has_any_perm,
)
from apps.organizations.researcher_views import _ResearcherWorkspaceBaseView
from ..models import PaperCall
from . import paper, rules, settlement
from .scheduler import trading_day
from ..scanner_journal import owner_gone


# The local Django process uses one configured Kite app for all V55 workspaces.
_kite_transition = threading.RLock()


def journal_root():
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WiseInvestor" / "V55"


def journal(org):
    return journal_root() / str(org.pk)


def paper_monitoring_active():
    from ..hybrid_v55 import forward
    from ..options_radar import live_scan

    day = paper.now().date()
    if any(not abandoned(lock) for lock in journal_root().glob(f"*/{day}.lock")):
        return True
    for folder, field in ((forward.root(), "worker_pid"), (live_scan.root(), "pid")):
        for lock in folder.glob(f"*/{day}.lock"):
            try:
                state = json.loads(lock.with_suffix(".json").read_text(encoding="utf8"))
                if (state.get("day") != str(day) or str(state.get("organization")) != lock.parent.name
                        or not owner_gone(state.get(field))):
                    return True
            except (OSError, ValueError, TypeError, AttributeError):
                return True
    return False


def scanner_report(state, params):
    from django.core.paginator import Paginator

    scan = state.get("scanner")
    if not isinstance(scan, dict) or not isinstance(scan.get("groups"), list) or not isinstance(scan.get("counts"), dict):
        return None
    query = params.get("stock", "").strip().upper()[:50]
    selected = params.get("stage", "")
    totals = {}
    rows = []
    resistance_details = scan.get("resistance_details") or {}
    for group in scan["groups"]:
        if not isinstance(group, (list, tuple)) or len(group) != 3:
            return None
        stage, reason, symbols = group
        if not isinstance(stage, str) or not isinstance(reason, str) or not isinstance(symbols, list) or not all(isinstance(s, str) for s in symbols):
            return None
        totals[stage] = totals.get(stage, 0) + len(symbols)
        if not selected or stage == selected:
            for s in symbols:
                if query not in s:
                    continue
                detail = resistance_details.get(s) if isinstance(resistance_details, dict) else None
                explanation = reason
                if isinstance(detail, dict) and reason.startswith("Less than"):
                    try:
                        explanation += (f" ({detail['basis'].capitalize()} ₹{float(detail['reference']):.2f}; "
                            f"resistance ₹{float(detail['resistance']):.2f}; "
                            f"actual room {float(detail['room_pct']):.2f}%, min {float(detail['required_pct']):g}%)")
                    except (ValueError, TypeError, KeyError, AttributeError):
                        pass
                rows.append((s, stage, explanation))
    stages = ["Entered", "Watching", "Capacity", "Setup", "Breakout",
              "Opening range", "Volume", "Price", "Data gap"]
    rows.sort(key=lambda row: (stages.index(row[1]) if row[1] in stages else len(stages), row[0]))
    page = Paginator(rows, 20).get_page(params.get("page"))
    watchlist = sorted(
        (symbol, reason)
        for stage, reason, symbols in scan["groups"] if stage == "Watching"
        for symbol in symbols
    )
    return dict(counts=scan["counts"], query=query, selected=selected, page=page,
                watchlist=watchlist[:12], watch_count=len(watchlist),
                stages=[(stage, totals[stage]) for stage in stages if stage in totals])


def incomplete_coverage(state):
    scan = state.get("scanner", {})
    groups = scan.get("groups", []) if isinstance(scan, dict) else None
    return (state.get("coverage_complete") is False or bool(state.get("missing_quotes"))
            or not isinstance(groups, list)
            or any(not isinstance(g, (list, tuple)) or len(g) != 3 or g[0] == "Data gap" for g in groups))


def abandoned(lock):
    try:
        return owner_gone(int(lock.read_text(encoding="ascii")))
    except (OSError, ValueError):
        return False


def worker_active(lock):
    return lock.is_file() and not lock.with_suffix(".error").exists() and not abandoned(lock)


def snapshot(folder, day):
    path = folder / f"{day}.json"
    try:
        state = json.loads(path.read_text(encoding="utf8"))
        if isinstance(state, dict) and isinstance(state.get("trades"), list) and all(
            isinstance(t, dict) and isinstance(t.get('ticker'), str) and t['ticker'].strip() and {"ticker", "reason", "entry", "stop", "target"} <= t.keys()
            for t in state["trades"]
        ):
            # Optional post-scan audit evidence: never rewrite the original journal
            # or change its recorded scan outcome, counts, or publication IDs.
            scanner = state.get("scanner")
            if isinstance(scanner, dict):
                try:
                    audit = json.loads(path.with_suffix(".resistance_audit.json").read_text(encoding="utf-8"))
                    if audit.get("day") == str(day) and isinstance(audit.get("details"), dict):
                        recorded = scanner.get("resistance_details") or {}
                        if isinstance(recorded, dict):
                            scanner["resistance_details"] = {**audit["details"], **recorded}
                except (OSError, ValueError, AttributeError, TypeError):
                    pass
            return state
    except FileNotFoundError:
        return {"trades": []}
    except (OSError, ValueError):
        pass
    # Preserve a damaged journal and block publication or a second run.
    return {"trades": [], "complete": False, "invalid": True}


def worker(folder, lock, org, analyst, *, require_scoped=False):
    try:
        def update(state, pool, first_by_symbol):
            return settlement.reconcile(org, paper.dt.date.fromisoformat(lock.stem), pool, first_by_symbol)

        def committed(state):
            publish_pending(state, lock, org, analyst)
        paper.main(folder, update, require_scoped=require_scoped, on_committed=committed)
    except Exception as exc:
        stage = "before first progress"
        try:
            stage = json.loads(lock.with_suffix(".progress").read_text(encoding="utf8")).get("message", stage)
        except (OSError, ValueError, AttributeError):
            pass
        logging.getLogger(__name__).error("V55 scan stopped: %s; stage=%s", type(exc).__name__, stage)
        # Preserve the error class for legacy readers even when telemetry failed.
        lock.with_suffix(".error").write_text(type(exc).__name__,encoding="ascii")
    finally:
        close_old_connections()
        lock.unlink(missing_ok=True)


def start_scan(org, analyst, *, automatic=False):
    with _kite_transition:
        clock = paper.now()
        day = clock.date()
        folder = journal(org)
        lock = folder / f"{day}.lock"
        if not settings.DEBUG or not trading_day(day, automatic=automatic):
            return "V55 scanning is unavailable on this date."
        auto_review = getattr(org,"slug",None) in getattr(settings,"V55_AUTO_REVIEW_ORGANIZATIONS",())
        if automatic:
            session = active_local_kite_session()
            if not (session and session[2] == org.pk and 0 <= paper.offset(clock) < 16):
                return "Automatic start needs the organization's active Kite session from 09:15 to before 09:31 IST."
        elif clock.hour < 6 or paper.offset(clock) >= 16:
            return "Start locally with Kite connected on a trading day from 06:00 to before 09:31 IST."
        elif auto_review:
            session=active_local_kite_session()
            if not session or session[2]!=org.pk:
                return "Automatic review needs the organization's active, scoped Kite session."
        elif not read_local_kite_session(org_id=org.pk):
            return "Start locally with Kite connected on a trading day from 06:00 to before 09:31 IST."

        started = lock.with_suffix(".started")
        error = lock.with_suffix(".error")
        if lock.with_suffix(".json").exists():
            return "A scan was already launched today. Check its journal before starting another session."
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not automatic and (error.exists() or abandoned(lock)):
                # Serialize recovery across local processes and recheck inside the claim.
                claim = lock.with_suffix(".retry")
                claim.touch(exist_ok=False)
                try:
                    if lock.with_suffix(".json").exists() or (lock.exists() and not abandoned(lock)):
                        return "Journal already committed or worker still active."
                    archive = folder / f"{day}-interrupted-{secrets.token_hex(6)}"
                    archive.mkdir()
                    for item in (started, lock.with_suffix(".progress"), error, lock):
                        if item.exists():
                            item.rename(archive / item.name)
                finally:
                    claim.unlink(missing_ok=True)
            if started.exists() or error.exists() or lock.with_suffix(".retry").exists():
                return "A scan was already launched today. Check its journal before starting another session."
            with lock.open("x", encoding="ascii") as file:
                file.write(str(os.getpid()))
        except FileExistsError:
            return "Already running."
        except OSError:
            return "V55 could not claim its local journal. Check the journal folder permissions."
        try:
            started.touch(exist_ok=False)
        except FileExistsError:
            lock.unlink(missing_ok=True)
            return "A scan was already launched today."
        except OSError:
            lock.unlink(missing_ok=True)
            return "V55 could not claim its local journal. Check the journal folder permissions."
        try:
            threading.Thread(
                target=worker, args=(folder, lock, org, analyst),
                kwargs={"require_scoped": automatic or auto_review}, daemon=True,
            ).start()
        except (RuntimeError, OSError):
            # Thread.start failed; no worker could have submitted a paper event.
            started.unlink(missing_ok=True)
            lock.unlink(missing_ok=True)
            return "V55 could not start. Check the local worker and try again."


def auto_scan():
    clock = paper.now()
    if not settings.DEBUG or not trading_day(clock.date(), automatic=True) or not 0 <= paper.offset(clock) < 16:
        return
    session = active_local_kite_session()
    if not session or session[2] is None:
        return
    path = journal_root() / str(session[2]) / f"{clock.date()}.lock"
    if any(path.with_suffix(ext).exists() for ext in (".lock", ".started", ".json", ".error")):
        return
    members = OrganizationMembership.objects.select_related("organization", "user", "role").filter(
        organization_id=session[2], organization__is_active=True, is_active=True,
        role__role_name=Role.RoleName.RESEARCH_ANALYST, user__is_active=True, user__is_verified=True,
    ).order_by("pk")
    for member in members:
        if user_has_any_perm(member.user, PaperDesk.required_permissions, membership=member):
            return start_scan(member.organization, member.user, automatic=True)


def scan_schedule():
    while True:
        try:
            auto_scan()
            from ..performance.tasks import final_export_if_due
            final_export_if_due()
        except Exception:
            logging.getLogger(__name__).exception("V55 paper scan could not start")
        finally:
            close_old_connections()
        time.sleep(30)


def entry_ceiling(entry):
    return (entry * Decimal("1.01")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class CallForm(forms.ModelForm):
    class Meta:
        model = PaperCall
        fields = ("entry_min", "entry_max", "stop", "target", "note")
        widgets = {
            "entry_max": forms.NumberInput(attrs={"readonly": True}),
            "note": forms.Textarea(attrs={"rows": 2}),
        }

    def clean(self):
        data = super().clean()
        if not self.errors:
            if data["entry_max"] != entry_ceiling(data["entry_min"]):
                raise forms.ValidationError("Entry max must be 1% above entry min. Refresh the form.")
            if not 0 < data["stop"] < data["entry_min"] <= data["entry_max"] < data["target"]:
                raise forms.ValidationError("Check stop, entry range and target order.")
            if data["target"] < data["entry_max"] * Decimal("1.05"):
                raise forms.ValidationError("Target must be at least 5% above the highest entry.")
        return data


def signal_prices(trade):
    entry = round(Decimal(str(trade["entry"])), 2)
    ceiling = entry_ceiling(entry)
    target = max(Decimal(str(trade["target"])), ceiling * Decimal("1.05"))
    return dict(entry_min=entry, entry_max=ceiling,
                stop=round(Decimal(str(trade["stop"])), 2),
                target=target.quantize(Decimal(".01"), rounding=ROUND_UP))


def signals(state):
    """One row per organization, session and NSE symbol; retain duplicate evidence."""
    unique = {}
    for trade in state["trades"]:
        symbol = trade["ticker"].strip().upper()
        if symbol in unique:
            unique[symbol]["duplicate_count"] += 1
            unique[symbol]["duplicate"] = True
        else:
            count = trade.get("duplicate_count", 0)
            count = count if type(count) is int and count > 0 else 0
            duplicate_count = max(count, int(trade.get("duplicate") is True))
            unique[symbol] = dict(
                trade, ticker=symbol, duplicate_count=duplicate_count,
                duplicate=duplicate_count > 0,
            )
    return unique.values()


def _scanner_stamp(value):
    stamp = paper.dt.datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("Expected a timezone-aware scanner timestamp")
    return stamp.astimezone(paper.IST)


def review_queue(state, clock, running):
    """Read only from a current, measured scanner observation, never from replay."""
    clock = clock.astimezone(paper.IST)
    current = (
        running and fresh(state, clock)
        and not any(state.get(key) for key in ("sample", "synthetic", "is_sample"))
    )
    for trade in signals(state):
        evidence = trade.get("evidence")
        trade["evidence"] = evidence = evidence if isinstance(evidence, dict) else {}
        trade["signal_time_ist"] = ""
        timely = False
        try:
            minute = paper.dt.datetime.strptime(trade.get("entry_time", ""), "%H:%M").time()
            beginning = paper.dt.datetime.combine(clock.date(), minute, paper.IST)
            expected_close = beginning + paper.dt.timedelta(minutes=1)
            if evidence.get("source") == "kite_historical_candles":
                closed = _scanner_stamp(evidence.get("signal_at"))
                trade["signal_time_ist"] = closed.strftime("%H:%M")
                observed = _scanner_stamp(evidence.get("observed_at"))
                timely = (
                    current and not trade.get("historical_only") and 15 <= paper.offset(beginning) < 25
                    and expected_close == closed
                    and closed <= _scanner_stamp(state.get("asof")) <= clock
                    and closed <= observed <= clock
                    and (clock - closed).total_seconds() <= 90
                )
        except (ValueError, TypeError):
            pass
        trade["stale"] = not timely
        trade["previewable"] = False
        if (timely and 15 <= paper.offset(clock) < 25 and not trade["duplicate"]
                and trade["reason"] == "pending" and type(trade.get("shares")) is int
                and trade["shares"] > 0):
            try:
                entry = round(Decimal(str(trade["entry"])), 2)
                stop = round(Decimal(str(trade["stop"])), 2)
                target = round(Decimal(str(trade["target"])), 2)
                if all(p.is_finite() for p in (entry, stop, target)) and 0 < stop < entry < target:
                    trade["value"] = entry * trade["shares"]
                    trade["previewable"] = True
            except ArithmeticError:
                pass
        yield trade


def _completed_replay(folder, today, state):
    """Use only this organization's latest completed journal, otherwise a sample."""
    from .replay import build_replay

    if state.get("complete") is True and not state.get("invalid") and not incomplete_coverage(state):
        return build_replay(state), today
    for path in sorted(folder.glob("*.json"), reverse=True):
        try:
            day = paper.dt.date.fromisoformat(path.stem)
        except ValueError:
            continue
        if day >= today:
            continue
        prior = snapshot(folder, day)
        if prior.get("complete") is True and not prior.get("invalid") and not incomplete_coverage(prior):
            return build_replay(prior), day
    return build_replay(), None


def publish_pending(state, lock, org, analyst):
    clock = paper.now()
    if (not 15 <= paper.offset(clock) < 25 or not fresh(state, clock)
            or lock.stem != str(clock.date()) or not worker_active(lock)):
        return
    for trade in review_queue(state, clock, True):
        if not trade.get("previewable"):
            if trade.get("reason") == "pending":
                reason = ("duplicate" if trade.get("duplicate") else "historical" if trade.get("historical_only")
                          else "expired or unverified" if trade["stale"] else "invalid levels or quantity")
                logging.getLogger(__name__).warning("Long review withheld for %s (%s)", trade["ticker"], reason)
            continue
        note = trade.get("qualified", "V55 detected a breakout above the opening range.")
        form = CallForm(dict(**signal_prices(trade), note=note))
        if not form.is_valid():
            logging.getLogger(__name__).warning("Long review rejected for %s (invalid fields %s)", trade["ticker"], sorted(form.errors))
        else:
            call,_=PaperCall.objects.get_or_create(
                organization=org, day=clock.date(), symbol=trade["ticker"],
                defaults=dict(analyst=analyst, **form.cleaned_data),
            )
            from .review import auto_review, auto_review_enabled
            if auto_review_enabled(org):
                try:
                    if auto_review(org,analyst,call,paper.now()) is None:
                        logging.getLogger(__name__).warning("Long review withheld for %s (authorization, provenance or existing review)", trade["ticker"])
                except Exception as exc:
                    logging.getLogger(__name__).warning("Long auto review withheld: %s",type(exc).__name__)



_KITE_REVIEW_SALT = "wiseinvestor.v55.kite-review"


def _kite_order(trade):
    return {
        "variety": "regular", "tradingsymbol": trade["ticker"], "exchange": "NSE",
        "transaction_type": "BUY", "order_type": "LIMIT", "product": "MIS",
        "quantity": trade["shares"], "price": float(round(Decimal(str(trade["entry"])), 2)),
        "readonly": True,
    }


def _kite_terms(trade, user, org):
    return {
        "user": user.pk, "org": org.pk, "order": _kite_order(trade),
        "signal": trade["evidence"]["signal_at"], "stop": str(trade["stop"]),
        "target": str(trade["target"]),
    }


def _kite_review(request, org, queue, publisher_key):
    if blocked_scopes(request.user.pk, (org.pk,), v55=True):
        return HttpResponseForbidden("New entries are paused by Risk Controls.")
    raw = request.POST.get("ticket", "")
    if not publisher_key or not raw or len(raw) > 4096 or "mode" in request.POST:
        return HttpResponseForbidden("Kite hosted review is unavailable.")
    try:
        ticket = signing.loads(raw, salt=_KITE_REVIEW_SALT, max_age=90)
    except signing.SignatureExpired:
        return HttpResponse("Review expired. Refresh Strategies before trying again.", status=409)
    except signing.BadSignature:
        return HttpResponseForbidden("Invalid Kite review.")
    if ticket["user"] != request.user.pk or ticket["org"] != org.pk:
        return HttpResponseForbidden("This review belongs to another workspace or account.")
    trade = next((item for item in queue if item["previewable"]
                  and item["ticker"] == ticket["order"]["tradingsymbol"]), None)
    if not trade or ticket != _kite_terms(trade, request.user, org):
        return HttpResponse("Signal changed or expired. Refresh Strategies before trying again.", status=409)
    nonce = secrets.token_urlsafe(24)
    response = render(request, "organization/recommendations/v55_kite_review.html", {
        "publisher_key": publisher_key, "basket": json.dumps([_kite_order(trade)], allow_nan=False),
        "nonce": nonce,
    })
    response["Referrer-Policy"] = "no-referrer"
    response["Content-Security-Policy"] = (
        "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
        f"script-src 'nonce-{nonce}'; form-action https://kite.zerodha.com"
    )
    return response


@method_decorator(never_cache, name="dispatch")
class PaperDesk(_ResearcherWorkspaceBaseView):
    allowed_org_roles = (Role.RoleName.RESEARCH_ANALYST,)
    required_permissions = ("recommendations.add_recommendation",)

    def get(self, request, organization_slug):
        return self.desk(request)

    def post(self, request, organization_slug):
        return self.desk(request)

    def desk(self, request):
        org = self.organization
        clock = paper.now()
        today = clock.date()
        folder = journal(org)
        lock = folder / f"{today}.lock"
        state = snapshot(folder, today)
        calls = PaperCall.objects.filter(organization=org, day=today)
        local = settings.DEBUG and request.META.get("REMOTE_ADDR") in LOOPBACK
        ready = local and bool(read_local_kite_session(org_id=org.pk))
        publisher_key = getattr(settings, "V55_KITE_PUBLISHER_API_KEY", "").strip() if local else ""
        if request.method == "POST" and request.POST.get("action") == "open_kite_review":
            # This sends the browser to a review screen, never to a broker order API.
            if not publisher_key:
                return HttpResponseForbidden("Kite hosted review is unavailable.")
            return _kite_review(request, org, review_queue(state, clock, worker_active(lock)), publisher_key)
        if request.method == "POST" and request.POST.get("action") == "prepare_recommendation":
            from apps.audit.services import log_admin_action
            from common.exceptions import WiseInvestorError
            from .review import prepare_draft
            if not local or set(request.POST) - {"csrfmiddlewaretoken", "action", "symbol", "quantity"}:
                return HttpResponseForbidden("Draft preparation is local and review-only.")
            try:
                quantity = forms.IntegerField(min_value=1, max_value=10000).clean(request.POST.get("quantity"))
                draft, created = prepare_draft(org, request.user, request.POST.get("symbol", ""), quantity, clock)
            except (ValueError, forms.ValidationError, WiseInvestorError) as exc:
                messages.error(request, str(exc))
                return redirect(request.path)
            if created:
                log_admin_action(actor=request.user, organization=org, action="V55_RECOMMENDATION_DRAFT",
                                 entity_type="Recommendation", entity_id=str(draft.pk))
            messages.success(request, "Draft saved for review. No order was sent.")
            return redirect("org_portal:recommendation_detail", organization_slug=org.slug, rec_id=draft.pk)
        if request.POST.get("action") == "connect":
            return HttpResponseForbidden("Ask Super Admin to connect the market-data service.")
        if request.method == "POST" and ("preview" in request.GET or "mode" in request.POST
                                         or request.POST.get("action", "") not in ("", "run")):
            return HttpResponseForbidden("Review only. The account holder must submit each live order personally.")
        if request.POST.get("action") == "run":
            error = start_scan(org, request.user) if local else "V55 needs a local Kite session."
            if error:
                messages.error(request, error)
            return redirect(request.path)
        running = worker_active(lock)
        failure_kind = ""
        if lock.with_suffix(".error").exists():
            try:
                kind = lock.with_suffix(".error").read_text(encoding="ascii").strip()
                if kind.isidentifier() and len(kind) <= 64:
                    failure_kind = kind
            except (OSError, UnicodeError):
                failure_kind = "Error journal unreadable."
        scan_progress = None
        if running or lock.with_suffix(".error").exists():
            try:
                scan_progress = json.loads(lock.with_suffix(".progress").read_text(encoding="utf8"))
            except (OSError, ValueError):
                pass
        queue = list(review_queue(state, clock, running and local))
        preview_key = request.GET.get("preview", "").strip().upper()
        preview = next((t for t in queue if t["ticker"] == preview_key and t["previewable"]), None)
        kite_review_token = (signing.dumps(_kite_terms(preview, request.user, org), salt=_KITE_REVIEW_SALT)
                             if preview and publisher_key and not blocked_scopes(request.user.pk,(org.pk,),v55=True) else "")
        symbol = None if "preview" in request.GET else request.POST.get("symbol") or request.GET.get("symbol")
        chosen = next((t for t in queue if t["ticker"] == symbol and t["reason"] == "pending"
                       and not t.get("duplicate")), None)
        form = None
        if chosen:
            form = CallForm(request.POST or None, initial=signal_prices(chosen))
            if request.method == "POST" and form.is_valid():
                if not local or not 15 <= paper.offset(clock) < 25 or not worker_active(lock) or not fresh(state, clock):
                    form.add_error(None, "A current local V55 signal is required before 09:40 IST.")
                else:
                    _, created = calls.get_or_create(organization=org, day=today, symbol=symbol,
                        defaults=dict(analyst=request.user, **form.cleaned_data))
                    messages.success(request, "Published for simulation." if created else "Already published.")
                    return redirect(request.path)
        elif request.method == "POST":
            messages.error(request, "No open signal for this symbol.")
        replay, replay_day = _completed_replay(folder, today, state)
        from .operations import scan_status
        from .review import open_recommendations, auto_review_enabled
        operations_scan = scan_status(org, today, clock)
        shortlist = operations_scan["shortlist"]
        from ..hybrid_v55.portal import comparison_context
        historical = comparison_context(request, org)
        return render(request, "organization/recommendations/v55.html", {
            **self.get_context_data(), **historical, "current_model": "original", "active_nav": "org_strategies", "state": state,
            "feed": session_status(org_id=org.pk) if local else None,
            "published_windows": open_recommendations(calls, clock).count() if calls else 0,
            "assisted_configured": auto_review_enabled(org),
            "ready": ready, "local": local, "running": running, "coverage_blocked": incomplete_coverage(state), "can_start": 6 <= clock.hour and paper.offset(clock) < 16 and not lock.with_suffix(".json").exists(),
            "failed": abandoned(lock) or state.get("invalid") or lock.with_suffix(".error").exists(),
            "queue": queue, "preview": preview, "preview_requested": "preview" in request.GET,
            "kite_review_token": kite_review_token,
            "replay": replay, "replay_day": replay_day,
            "report": scanner_report(state, request.GET), "scan_progress": scan_progress, "failure_kind": failure_kind,
            "shortlist": shortlist, "quote_diagnostics": operations_scan.get("quote_diagnostics"),
            "before_opening_close": paper.offset(clock) < 15,
            "scan_late": paper.offset(clock) >= 25 and not state.get("asof") and running,
            "refresh": running or (not state.get("complete") and clock.weekday() < 5 and paper.offset(clock) < 15),
            "calls": calls, "form": form, "chosen": chosen, "page_title": "Strategies",
        })


def fresh(state, clock):
    if incomplete_coverage(state) or state.get("complete") or state.get("invalid") or not state.get("asof"):
        return False
    try:
        stamp = paper.dt.datetime.fromisoformat(state["asof"])
        return 0 <= (clock - stamp).total_seconds() <= 90
    except (TypeError, ValueError):
        return False



def kite_client(session):
    return ZerodhaKiteClient(api_key=settings.INSTRUMENT_API_KEY,
                             api_secret=settings.INSTRUMENT_API_SECRET, session=session)


def local_kite_setup_allowed(request):
    return bool(
        local_session_path()
        and request.META.get("REMOTE_ADDR") in LOOPBACK
        and not any(
            name == "HTTP_FORWARDED" or name.startswith("HTTP_X_FORWARDED_")
            for name in request.META
        )
        and settings.INSTRUMENT_API_KEY
        and settings.INSTRUMENT_API_SECRET
    )


def _analyst_kite_membership(user, org):
    """Confirm the existing active analyst permission for this organization."""
    if (not user.is_authenticated or not user.is_active or not user.is_verified
            or is_platform_super_admin(user) or not org.is_active):
        return None
    membership = OrganizationMembership.objects.select_related("organization", "role").filter(
        organization=org, organization__is_active=True, user=user, user__is_active=True,
        user__is_verified=True, is_active=True, role__role_name=Role.RoleName.RESEARCH_ANALYST,
    ).first()
    if membership and user_has_any_perm(
        user, ("recommendations.add_recommendation",), membership=membership,
    ):
        return membership
    return None


@method_decorator(never_cache, name="dispatch")
class AnalystKiteSessionView(_ResearcherWorkspaceBaseView):
    allowed_org_roles = (Role.RoleName.RESEARCH_ANALYST,)
    required_permissions = ("recommendations.add_recommendation",)

    def get(self, request, organization_slug):
        if not _analyst_kite_membership(request.user, self.organization):
            return HttpResponseForbidden("An active organization Research Analyst is required.")
        available = local_kite_setup_allowed(request)
        return render(request, "organization/recommendations/analyst_kite_sessions.html", {
            **self.get_context_data(), "active_nav": "org_analyst_kite",
            "page_title": "Kite Connect",
            "feed": session_status(org_id=self.organization.pk) if available else None,
        })

    def post(self, request, organization_slug):
        return HttpResponseForbidden("Only Super Admin can authorize company market data.")


@method_decorator(never_cache, name="dispatch")
class SuperAdminKiteSessionView(SuperAdminRequiredMixin, View):
    """Only one explicitly configured organization can receive company data."""

    def get(self, request):
        available = local_kite_setup_allowed(request)
        owner = company_org_id()
        org = Organization.objects.filter(pk=owner, is_active=True).first() if owner > 0 else None
        return render(request, "superadmin/kite_sessions.html", {
            "active_nav": "kite_sessions",
            "page_title": "Company market data",
            "setup_available": available,
            "workspace": org,
            "feed": session_status() if available else None,
            "monitoring_active": available and paper_monitoring_active(),
            "connected": bool(org and available and read_local_kite_session(org_id=org.pk)),
        })

    def post(self, request):
        if not local_kite_setup_allowed(request):
            messages.error(request, "Local Kite setup is unavailable. Check the instrument app configuration.")
            return redirect("superadmin:kite_sessions")
        org = get_object_or_404(Organization, pk=company_org_id(), slug=request.POST.get("organization", ""), is_active=True)
        if org.pk <= 0 or paper_monitoring_active():
            messages.error(request, "Wait for all scanners to finish before reconnecting Kite.")
            return redirect("superadmin:kite_sessions")
        nonce = "v55-" + secrets.token_urlsafe(32)
        request.session["admin_v55_login"] = [nonce, time.time(), str(request.user.pk), org.pk]
        with requests.Session() as session:
            response = redirect(kite_client(session).build_login_url(state=nonce))
        response["Referrer-Policy"] = "no-referrer"
        return response


@never_cache
def kite_return(request):
    if not is_valid_superadmin_user(request.user):
        return HttpResponseForbidden("A Super Admin Kite sign-in is required.")
    pending = request.session.get("admin_v55_login")
    if (not pending or len(pending) != 4 or type(pending[3]) is not int
            or pending[3] <= 0 or pending[3] != company_org_id()
            or not local_kite_setup_allowed(request)
            or str(request.user.pk) != pending[2]
            or not 0 <= time.time() - pending[1] <= 600
            or not secrets.compare_digest(request.GET.get("state", "").encode(), pending[0].encode())):
        return HttpResponseBadRequest("Invalid or expired Kite sign-in. Return to Kite Connect and reconnect.")
    del request.session["admin_v55_login"]
    org = get_object_or_404(Organization, pk=pending[3], is_active=True)
    token = request.GET.get("request_token", "").strip()
    if (not token or request.GET.get("status", "success") != "success"
            or request.GET.get("error") or request.GET.get("action") == "cancel"):
        messages.warning(request, "Kite sign-in cancelled.")
    else:
        with _kite_transition:
            if paper_monitoring_active():
                messages.error(request, "Scanner active. Wait for all monitoring to finish before reconnecting Kite.")
            else:
                try:
                    with requests.Session() as session:
                        session.trust_env = False
                        result = kite_client(session).exchange_request_token(request_token=token)
                    if not Organization.objects.filter(pk=org.pk, is_active=True).exists() or paper_monitoring_active():
                        raise ValueError("Workspace or scanner status changed")
                    save_local_kite_session(result.get("access_token"), org_id=org.pk)
                    messages.success(request, "Company market data connected for the authorized organization.")
                except (BrokerIntegrationError, requests.RequestException, OSError, ValueError, KeyError, AttributeError):
                    messages.error(request, "Kite sign-in failed. Check authorization and local session storage.")
    response = redirect("superadmin:kite_sessions")
    response["Referrer-Policy"] = "no-referrer"
    return response
