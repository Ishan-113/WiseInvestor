import json
import secrets
import time
import requests
from django.http import HttpResponseBadRequest
from django.urls import reverse
from django.views.decorators.cache import never_cache
from common.exceptions import BrokerIntegrationError
from integrations.brokers.zerodha_client import ZerodhaKiteClient
from apps.marketdata.local_kite_quotes import save_local_kite_session, local_session_path
import os
import threading
from decimal import Decimal, ROUND_HALF_UP, ROUND_UP
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib import messages
from django.db import close_old_connections
from django.shortcuts import redirect, render

from apps.accounts.models import Role
from apps.marketdata.local_kite_quotes import read_local_kite_session, LOOPBACK
from apps.organizations.researcher_views import _ResearcherWorkspaceBaseView
from ..models import PaperCall
from . import paper, settlement


def journal(org):
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WiseInvestor" / "V55" / str(org.pk)


def scanner_report(state, params):
    from django.core.paginator import Paginator

    scan = state.get("scanner")
    if not scan:
        return None
    query = params.get("stock", "").strip().upper()[:50]
    selected = params.get("stage", "")
    totals = {}
    rows = []
    for stage, reason, symbols in scan["groups"]:
        totals[stage] = totals.get(stage, 0) + len(symbols)
        if not selected or stage == selected:
            rows.extend((s, stage, reason) for s in symbols if query in s)
    stages = ["Entered", "Watching", "Capacity", "Setup", "Breakout",
              "Opening range", "Volume", "Price", "Data gap"]
    rows.sort(key=lambda row: (stages.index(row[1]), row[0]))
    page = Paginator(rows, 20).get_page(params.get("page"))
    return dict(counts=scan["counts"], query=query, selected=selected, page=page,
                stages=[(stage, totals[stage]) for stage in stages if stage in totals])


def snapshot(folder, day):
    path = folder / f"{day}.json"
    try:
        state = json.loads(path.read_text())
        if isinstance(state, dict) and isinstance(state.get("trades"), list) and all(
            isinstance(t, dict) and {"ticker", "reason", "entry", "stop", "target"} <= t.keys()
            for t in state["trades"]
        ):
            return state
    except FileNotFoundError:
        return {"trades": []}
    except (OSError, ValueError):
        pass
    # Preserve a damaged journal and block publication or a second run.
    return {"trades": [], "complete": False, "invalid": True}


def worker(folder, lock, org, analyst):
    try:
        def update(state, pool, first_by_symbol):
            publish_pending(state, lock, org, analyst)
            return settlement.reconcile(org, paper.dt.date.fromisoformat(lock.stem), pool, first_by_symbol)

        paper.main(folder, update)
    except Exception as exc:
        lock.with_suffix(".error").write_text(type(exc).__name__)
    finally:
        close_old_connections()
        lock.unlink(missing_ok=True)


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


def publish_pending(state, lock, org, analyst):
    clock = paper.now()
    if (not 15 <= paper.offset(clock) < 25 or not fresh(state, clock)
            or lock.stem != str(clock.date()) or not lock.exists()):
        return
    for trade in state["trades"]:
        if trade["reason"] != "pending":
            continue
        form = CallForm(dict(**signal_prices(trade), note="V55 detected a breakout above the opening range."))
        if form.is_valid():
            PaperCall.objects.get_or_create(
                organization=org, day=clock.date(), symbol=trade["ticker"],
                defaults=dict(analyst=analyst, **form.cleaned_data),
            )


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
        if request.POST.get("action") == "connect":
            if not local or not local_session_path() or not settings.INSTRUMENT_API_KEY or not settings.INSTRUMENT_API_SECRET:
                messages.error(request, "Local Kite credentials are unavailable.")
                return redirect(request.path)
            nonce = "v55-" + secrets.token_urlsafe(32)
            request.session["v55_login"] = [nonce, time.time(), str(request.user.pk), org.slug]
            with requests.Session() as session:
                return redirect(kite_client(session).build_login_url(state=nonce))
        if request.POST.get("action") == "run":
            if not ready or today.weekday() >= 5 or clock.hour < 6 or paper.offset(clock) >= 15:
                messages.error(request, "Start locally with Kite connected on a trading day between 06:00 and 09:30 IST.")
            elif "complete" in state:
                messages.error(request, "A journal already exists for today.")
            else:
                folder.mkdir(parents=True, exist_ok=True)
                try:
                    lock.touch(exist_ok=False)
                except FileExistsError:
                    messages.info(request, "Already running.")
                else:
                    try:
                        lock.with_suffix(".error").unlink(missing_ok=True)
                        threading.Thread(target=worker, args=(folder, lock, org, request.user), daemon=True).start()
                    except (RuntimeError, OSError):
                        lock.unlink(missing_ok=True)
                        messages.error(request, "V55 could not start. Check the local worker and try again.")
            return redirect(request.path)
        symbol = request.POST.get("symbol") or request.GET.get("symbol")
        chosen = next((t for t in state["trades"] if t["ticker"] == symbol and t["reason"] == "pending"), None)
        form = None
        if chosen:
            form = CallForm(request.POST or None, initial=signal_prices(chosen))
            if request.method == "POST" and form.is_valid():
                if not local or not 15 <= paper.offset(clock) < 25 or not lock.exists() or not fresh(state, clock):
                    form.add_error(None, "A current local V55 signal is required before 09:40 IST.")
                else:
                    _, created = calls.get_or_create(organization=org, day=today, symbol=symbol,
                        defaults=dict(analyst=request.user, **form.cleaned_data))
                    messages.success(request, "Approved and published to paper feed." if created else "Already published.")
                    return redirect(request.path)
        elif request.method == "POST":
            messages.error(request, "No open signal for this symbol.")
        return render(request, "organization/recommendations/v55.html", {
            **self.get_context_data(), "active_nav": "org_recommendations", "state": state,
            "ready": ready, "local": local, "running": lock.exists(), "failed": state.get("invalid") or lock.with_suffix(".error").exists(),
            "report": scanner_report(state, request.GET),
            "before_opening_close": paper.offset(clock) < 15,
            "calls": calls, "form": form, "chosen": chosen, "page_title": "V55 Paper Trader",
        })


def fresh(state, clock):
    if state.get("complete") or not state.get("asof"):
        return False
    try:
        stamp = paper.dt.datetime.fromisoformat(state["asof"])
        return 0 <= (clock - stamp).total_seconds() <= 90
    except (TypeError, ValueError):
        return False



def kite_client(session):
    return ZerodhaKiteClient(api_key=settings.INSTRUMENT_API_KEY,
                             api_secret=settings.INSTRUMENT_API_SECRET, session=session)


class KiteReturn(PaperDesk):
    def get(self, request, organization_slug):
        back = reverse("org_portal:v55", kwargs={"organization_slug": organization_slug})
        token = request.GET.get("request_token", "").strip()
        if not token or request.GET.get("status", "success") != "success" or request.GET.get("error") or request.GET.get("action") == "cancel":
            messages.warning(request, "Kite sign-in cancelled. Try Connect Kite again.")
        else:
            try:
                with requests.Session() as session:
                    result = kite_client(session).exchange_request_token(request_token=token)
                if not result.get("access_token"):
                    raise ValueError("Missing access token")
                save_local_kite_session(result["access_token"], org_id=self.organization.pk)
                messages.success(request, "Kite connected for V55 paper trading.")
            except (BrokerIntegrationError, requests.RequestException, OSError, ValueError, KeyError):
                messages.error(request, "Kite sign-in failed. Try Connect Kite again.")
        return redirect(back)


@never_cache
def kite_return(request):
    pending = request.session.get("v55_login")
    if (not pending or not local_session_path() or request.META.get("REMOTE_ADDR") not in LOOPBACK
            or not request.user.is_authenticated or str(request.user.pk) != pending[2]
            or not 0 <= time.time() - pending[1] <= 600
            or not secrets.compare_digest(request.GET.get("state", "").encode(), pending[0].encode())):
        return HttpResponseBadRequest("Invalid or expired Kite sign-in. Return to V55 and reconnect.")
    del request.session["v55_login"]
    response = KiteReturn.as_view()(request, organization_slug=pending[3])
    response["Referrer-Policy"] = "no-referrer"
    return response
