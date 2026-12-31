import json
import logging
import secrets
import time
import requests
from django.core import signing
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.urls import reverse
from django.views.decorators.cache import never_cache
from common.exceptions import BrokerIntegrationError, WiseInvestorError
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
    read_local_kite_session, save_local_kite_session,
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


# The local Django process uses one configured Kite app for all V55 workspaces.
_kite_transition = threading.Lock()


def journal_root():
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WiseInvestor" / "V55"


def journal(org):
    return journal_root() / str(org.pk)


def paper_monitoring_active():
    return any(journal_root().glob(f"*/{paper.now().date()}.lock"))


def scanner_report(state, params):
    from django.core.paginator import Paginator

    scan = state.get("scanner")
    if not scan:
        return None
    query = params.get("stock", "").strip().upper()[:50]
    selected = params.get("stage", "")
    totals = {}
    rows = []
    resistance_details = scan.get("resistance_details") or {}
    for stage, reason, symbols in scan["groups"]:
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
    rows.sort(key=lambda row: (stages.index(row[1]), row[0]))
    page = Paginator(rows, 20).get_page(params.get("page"))
    watchlist = sorted(
        (symbol, reason)
        for stage, reason, symbols in scan["groups"] if stage == "Watching"
        for symbol in symbols
    )
    return dict(counts=scan["counts"], query=query, selected=selected, page=page,
                watchlist=watchlist[:12], watch_count=len(watchlist),
                stages=[(stage, totals[stage]) for stage in stages if stage in totals])


def snapshot(folder, day):
    path = folder / f"{day}.json"
    try:
        state = json.loads(path.read_text())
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



def session_diagnostics(folder, day, state, running):
    error_path = folder / f"{day}.error"
    failed = not state.get("complete") and (state.get("invalid") or error_path.exists())
    if not running and not failed:
        return failed, None
    try:
        progress = json.loads((folder / f"{day}.progress").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        progress = None
    if running:
        return failed, progress

    message = progress.get("message", "") if isinstance(progress, dict) else ""
    stages = (
        "Loading NSE universe", "Waiting for 09:25 prefetch", "Preloading candidate history",
        "Waiting for the completed 09:15–09:30 candle", "Opening quote scan", "Retrying quote gaps",
        "Opening quotes reconciled", "Checking opening candles", "Loading prior candles",
        "Opening scan finished", "Blocked",
    )
    stage = next((label for label in stages if isinstance(message, str) and message.startswith(label)),
                 "Progress unavailable")
    try:
        error_type = error_path.read_text(encoding="utf-8").strip()
    except OSError:
        error_type = "WorkerError"
    if (not error_type or len(error_type) > 64 or not error_type.isascii()
            or not error_type[0].isalpha() or not error_type.isidentifier()):
        error_type = "WorkerError"
    return failed, {"stage": stage, "error_type": error_type}

def _retry_preopening_worker(lock, observation_started, exc):
    """Claim a single transient retry without ever releasing this attempt's lock."""
    clock = paper.now()
    receipt = lock.with_suffix(".preopen-retry.json")
    if (observation_started or lock.stem != str(clock.date()) or clock.hour < 6
        or paper.offset(clock) >= 15 or not lock.exists()
        or not lock.with_suffix(".started").exists()
        or lock.with_suffix(".json").exists() or lock.with_suffix(".tmp").exists()
        or lock.with_suffix(".error").exists()):
        return False
    stage = "before first progress"
    try:
        stage = json.loads(lock.with_suffix(".progress").read_text()).get("message", stage)
    except (OSError, ValueError, AttributeError):
        pass
    try:
        # Exclusive durable receipt: a second failure, or ambiguous/partial
        # receipt, can never authorize another retry.
        with receipt.open("x", encoding="utf-8") as handle:
            json.dump({"at": clock.isoformat(), "error": type(exc).__name__, "stage": stage}, handle)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        return False
    time.sleep(2)
    resumed_at = paper.now()
    return (lock.stem == str(resumed_at.date()) and 6 <= resumed_at.hour
            and paper.offset(resumed_at) < 15 and lock.exists()
            and not lock.with_suffix(".json").exists() and not lock.with_suffix(".tmp").exists()
            and not lock.with_suffix(".error").exists())


def worker(folder, lock, org, analyst, *, require_scoped=False):
    observation_started = False
    try:
        def update(state, pool, first_by_symbol):
            nonlocal observation_started
            # Publication/settlement can happen before the journal is written.
            observation_started = True
            publish_pending(state, lock, org, analyst)
            return settlement.reconcile(org, paper.dt.date.fromisoformat(lock.stem), pool, first_by_symbol)

        while True:
            try:
                if require_scoped:
                    paper.main(folder, update, require_scoped=True)
                else:
                    paper.main(folder, update)
                break
            except (requests.Timeout, requests.ConnectionError) as exc:
                if not _retry_preopening_worker(lock, observation_started, exc):
                    raise
    except Exception as exc:
        stage = "before first progress"
        try:
            stage = json.loads(lock.with_suffix(".progress").read_text()).get("message", stage)
        except (OSError, ValueError, AttributeError):
            pass
        logging.getLogger(__name__).error("V55 scan stopped: %s; stage=%s", type(exc).__name__, stage)
        lock.with_suffix(".error").write_text(type(exc).__name__)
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
        if automatic:
            session = active_local_kite_session()
            if not (session and session[2] == org.pk and 0 <= paper.offset(clock) < 15):
                return "Automatic start needs the organization's active Kite session between 09:15 and 09:30 IST."
        elif clock.hour < 6 or paper.offset(clock) >= 15 or not read_local_kite_session(org_id=org.pk):
            return "Start locally with Kite connected on a trading day between 06:00 and 09:30 IST."

        started = lock.with_suffix(".started")
        if any(lock.with_suffix(ext).exists() for ext in (".started", ".json", ".error")):
            return "A scan was already launched today. Check its journal before starting another session."
        try:
            folder.mkdir(parents=True, exist_ok=True)
            lock.touch(exist_ok=False)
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
                kwargs={"require_scoped": automatic}, daemon=True,
            ).start()
        except (RuntimeError, OSError):
            # Thread.start failed; no worker could have submitted a paper event.
            started.unlink(missing_ok=True)
            lock.unlink(missing_ok=True)
            return "V55 could not start. Check the local worker and try again."


def auto_scan():
    clock = paper.now()
    if not settings.DEBUG or not trading_day(clock.date(), automatic=True) or not 0 <= paper.offset(clock) < 15:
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
                    current and 15 <= paper.offset(beginning) < 25
                    and expected_close == closed
                    and closed <= _scanner_stamp(state.get("asof")) <= clock
                    and closed <= observed <= clock
                    and (clock - closed).total_seconds() < 90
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

    if state.get("complete") is True and not state.get("invalid"):
        return build_replay(state), today
    for path in sorted(folder.glob("*.json"), reverse=True):
        try:
            day = paper.dt.date.fromisoformat(path.stem)
        except ValueError:
            continue
        if day >= today:
            continue
        prior = snapshot(folder, day)
        if prior.get("complete") is True and not prior.get("invalid"):
            return build_replay(prior), day
    return build_replay(), None


def publish_pending(state, lock, org, analyst):
    clock = paper.now()
    if (not 15 <= paper.offset(clock) < 25 or not fresh(state, clock)
            or lock.stem != str(clock.date()) or not lock.exists()):
        return
    previewable = {
        trade["ticker"]: trade
        for trade in review_queue(state, clock, True)
        if trade["previewable"]
    }
    for trade in signals(state):
        if (trade["reason"] != "pending" or trade.get("duplicate")
                or (trade.get("evidence") or {}).get("source") == "kite_stream_unverified"):
            continue
        note = trade.get("qualified", "V55 detected a breakout above the opening range.")
        form = CallForm(dict(**signal_prices(trade), note=note))
        if form.is_valid():
            call, _ = PaperCall.objects.get_or_create(
                organization=org, day=clock.date(), symbol=trade["ticker"],
                defaults=dict(analyst=analyst, **form.cleaned_data),
            )
            observation = previewable.get(trade["ticker"])
            if observation:
                from .review import prepare_draft

                # The scanner callback runs before its current snapshot is written.
                try:
                    prepare_draft(
                        org, analyst, trade["ticker"], observation["shares"], clock,
                        state=state, running=True,
                    )
                except (ValueError, WiseInvestorError) as exc:
                    logging.getLogger(__name__).warning(
                        "V55 recommendation draft blocked for %s: %s", call.symbol, exc,
                    )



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
            return _kite_review(request, org, review_queue(state, clock, lock.exists()), publisher_key)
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
            return HttpResponseForbidden("Use Kite Connect in the Research Analyst workspace.")
        if request.method == "POST" and ("preview" in request.GET or "mode" in request.POST
                                         or request.POST.get("action", "") not in ("", "run")):
            return HttpResponseForbidden("Review only. The account holder must submit each live order personally.")
        if request.POST.get("action") == "run":
            error = start_scan(org, request.user) if local else "V55 needs a local Kite session."
            if error:
                messages.error(request, error)
            return redirect(request.path)
        running = lock.exists()
        failed, scan_progress = session_diagnostics(folder, today, state, running)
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
                if not local or not 15 <= paper.offset(clock) < 25 or not lock.exists() or not fresh(state, clock):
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
        operations_scan = scan_status(org, today, clock)
        shortlist = operations_scan["shortlist"]
        from ..hybrid_v55.portal import comparison_context
        historical = comparison_context(request, org)
        return render(request, "organization/recommendations/v55.html", {
            **self.get_context_data(), **historical, "current_model": "original", "active_nav": "org_strategies", "state": state,
            "ready": ready, "local": local, "running": running, "failed": failed,
            "queue": queue, "preview": preview, "preview_requested": "preview" in request.GET,
            "kite_review_token": kite_review_token,
            "replay": replay, "replay_day": replay_day,
            "report": scanner_report(state, request.GET), "scan_progress": scan_progress,
            "shortlist": shortlist, "quote_diagnostics": operations_scan.get("quote_diagnostics"),
            "before_opening_close": paper.offset(clock) < 15,
            "scan_late": paper.offset(clock) >= 25 and not state.get("asof") and running,
            "refresh": running or (not state.get("complete") and clock.weekday() < 5 and paper.offset(clock) < 15),
            "calls": calls, "form": form, "chosen": chosen, "page_title": "Strategies",
        })


def fresh(state, clock):
    if state.get("complete") or state.get("invalid") or not state.get("asof"):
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


def _analyst_session_status(org):
    active = active_local_kite_session()
    if not active:
        return "none"
    # A legacy shared session or another organization's scoped login may only be
    # switched by the existing platform-admin recovery control.
    return "scoped" if active[2] == org.pk else "managed"


@method_decorator(never_cache, name="dispatch")
class AnalystKiteSessionView(_ResearcherWorkspaceBaseView):
    allowed_org_roles = (Role.RoleName.RESEARCH_ANALYST,)
    required_permissions = ("recommendations.add_recommendation",)

    def get(self, request, organization_slug):
        if not _analyst_kite_membership(request.user, self.organization):
            return HttpResponseForbidden("An active organization Research Analyst is required.")
        available = local_kite_setup_allowed(request)
        status = _analyst_session_status(self.organization) if available else "unavailable"
        return render(request, "organization/recommendations/analyst_kite_sessions.html", {
            **self.get_context_data(), "active_nav": "org_analyst_kite",
            "page_title": "Kite Connect", "setup_available": available,
            "session_status": status,
            "monitoring_active": available and paper_monitoring_active(),
        })

    def post(self, request, organization_slug):
        org = self.organization
        membership = _analyst_kite_membership(request.user, org)
        if not membership:
            return HttpResponseForbidden("An active organization Research Analyst is required.")
        if set(request.POST) - {"csrfmiddlewaretoken"}:
            return HttpResponseBadRequest("Choose your organization by opening its Kite Connect page.")
        page = reverse("org_portal:analyst_kite_sessions", kwargs={"organization_slug": org.slug})
        if not local_kite_setup_allowed(request):
            messages.error(request, "Local Kite setup is unavailable. Check with your administrator.")
            return redirect(page)
        with _kite_transition:
            if paper_monitoring_active():
                messages.error(request, "Wait for local paper monitoring to finish before reconnecting Kite.")
                return redirect(page)
            if _analyst_session_status(org) == "managed":
                messages.error(request, "The local Kite app already has a managed session. Ask Super Admin to release or recover it.")
                return redirect(page)
            nonce = "v55-" + secrets.token_urlsafe(32)
            # Immutable membership and organization IDs bind this attempt to the
            # authorized workspace, even if its slug or membership changes.
            request.session["analyst_v55_login"] = [
                nonce, time.time(), str(request.user.pk), org.pk, membership.pk,
            ]
        with requests.Session() as session:
            return redirect(kite_client(session).build_login_url(state=nonce))


@method_decorator(never_cache, name="dispatch")
class SuperAdminKiteSessionView(SuperAdminRequiredMixin, View):
    """Admin-only local authorization for one organization's quote/paper feed."""

    def get(self, request):
        available = local_kite_setup_allowed(request)
        organizations = Organization.objects.filter(is_active=True).order_by("name", "pk")
        active = active_local_kite_session() if available else None
        return render(request, "superadmin/kite_sessions.html", {
            "active_nav": "kite_sessions",
            "page_title": "Kite session oversight",
            "setup_available": available,
            "rows": [
                (org, "shared" if active and active[2] is None else
                 "scoped" if active and active[2] == org.pk else "none")
                for org in organizations
            ],
        })

    def post(self, request):
        if not local_kite_setup_allowed(request):
            messages.error(request, "Local Kite setup is unavailable. Check the instrument app configuration.")
            return redirect("superadmin:kite_sessions")
        org = get_object_or_404(Organization, slug=request.POST.get("organization", ""), is_active=True)
        if paper_monitoring_active():
            messages.error(request, "Wait for all local paper monitoring to finish before reconnecting Kite.")
            return redirect("superadmin:kite_sessions")
        nonce = "v55-" + secrets.token_urlsafe(32)
        request.session["admin_v55_login"] = [nonce, time.time(), str(request.user.pk), org.slug]
        with requests.Session() as session:
            return redirect(kite_client(session).build_login_url(state=nonce))


@never_cache
def kite_return(request):
    admin = is_valid_superadmin_user(request.user)
    session_key = "admin_v55_login" if admin else "analyst_v55_login"
    pending = request.session.get(session_key)
    if not admin and (not request.user.is_authenticated or not pending):
        return HttpResponseForbidden("An authorized Kite sign-in is required.")
    if (not pending or len(pending) != (4 if admin else 5)
            or not local_kite_setup_allowed(request)
            or str(request.user.pk) != pending[2]
            or not 0 <= time.time() - pending[1] <= 600
            or not secrets.compare_digest(request.GET.get("state", "").encode(), pending[0].encode())):
        return HttpResponseBadRequest("Invalid or expired Kite sign-in. Return to Kite Connect and reconnect.")
    del request.session[session_key]
    if admin:
        org = get_object_or_404(Organization, slug=pending[3], is_active=True)
        page = reverse("superadmin:kite_sessions")
    else:
        org = get_object_or_404(Organization, pk=pending[3], is_active=True)
        membership = _analyst_kite_membership(request.user, org)
        if not membership or membership.pk != pending[4]:
            return HttpResponseForbidden("An active organization Research Analyst is required.")
        page = reverse("org_portal:analyst_kite_sessions", kwargs={"organization_slug": org.slug})
    token = request.GET.get("request_token", "").strip()
    if (not token or request.GET.get("status", "success") != "success"
            or request.GET.get("error") or request.GET.get("action") == "cancel"):
        messages.warning(request, "Kite sign-in cancelled.")
    else:
        with _kite_transition:
            if not admin:
                membership = _analyst_kite_membership(request.user, org)
                if not membership or membership.pk != pending[4]:
                    return HttpResponseForbidden("An active organization Research Analyst is required.")
            if paper_monitoring_active():
                messages.error(request, "Paper monitoring is already running. Wait for it to finish before reconnecting Kite.")
            elif not admin and _analyst_session_status(org) == "managed":
                messages.error(request, "The local Kite app already has a managed session. Ask Super Admin to recover it.")
            else:
                try:
                    with requests.Session() as session:
                        result = kite_client(session).exchange_request_token(request_token=token)
                    access_token = result.get("access_token")
                    if not isinstance(access_token, str) or not access_token.strip():
                        raise ValueError("Missing access token")
                    if not admin:
                        membership = _analyst_kite_membership(request.user, org)
                        if not membership or membership.pk != pending[4]:
                            return HttpResponseForbidden("An active organization Research Analyst is required.")
                    save_local_kite_session(access_token, org_id=org.pk)
                    messages.success(request, "Kite connected for this organization's analyst quotes and V55 paper trading.")
                except (BrokerIntegrationError, requests.RequestException, OSError, ValueError, KeyError):
                    messages.error(request, "Kite sign-in failed. Try Connect Kite again.")
    response = redirect(page)
    response["Referrer-Policy"] = "no-referrer"
    return response
