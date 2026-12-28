"""Read-only V55 operational status and date-keyed reporting.

Neither this API nor the export worker fetches broker data or places orders.
"""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
import json
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.accounts.models import Role
from apps.executions.models import TradeExecution
from apps.marketdata.local_kite_quotes import active_local_kite_session
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.portal_utils import user_has_any_perm
from common import api_schema as schema
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from apps.subscriptions.strategy_access import HasStrategyPlan
from ..models import PaperCall, PaperFill
from ..performance.storage import atomic_json
from ..performance.v55 import root
from . import paper, portal, review, scheduler


def stamp(value):
    return value.astimezone(paper.IST).isoformat() if value else None


def scan_status(org, day, clock):
    folder = portal.journal(org)
    base = folder / day.isoformat()
    state = portal.snapshot(folder, day)
    running = portal.worker_active(base.with_suffix(".lock"))
    progress, telemetry = {}, {}
    try:
        raw = json.loads(base.with_suffix(".progress").read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            telemetry = raw
            progress = {k: raw[k] for k in ("message", "at") if isinstance(raw.get(k), str)}
    except (OSError, ValueError):
        pass
    error = base.with_suffix(".error").exists()
    status = ("invalid" if state.get("invalid") else "blocked" if portal.incomplete_coverage(state)
              else "complete" if state.get("complete") is True
              else "failed" if error else "running" if running else "incomplete"
              if base.with_suffix(".json").exists() else "interrupted"
              if base.with_suffix(".started").exists() else "not_started")
    if running and status == "running":
        try:
            observed = paper.dt.datetime.fromisoformat(progress["at"])
            if observed.tzinfo and day == clock.date() and (clock-observed).total_seconds() > 120:
                # A completed snapshot can be newer than the opening-stage sidecar.
                latest = paper.dt.datetime.fromisoformat(state.get("asof") or progress["at"])
                if latest.tzinfo and (clock-latest).total_seconds() > 120 and paper.offset(clock) >= 15:
                    status = "delayed"
        except (KeyError, ValueError, TypeError):
            pass
    scan = state.get("scanner") or {}
    if not isinstance(scan, dict):
        scan = {}
    counts = scan.get("counts") or telemetry.get("counts") or {}
    if not isinstance(counts, dict):
        counts = {}
    groups = []
    for item in (scan.get("groups") or []):
        if (isinstance(item, list) and len(item) == 3 and isinstance(item[2], list)
                and all(isinstance(x, str) for x in item[2])):
            stage, reason, symbols = item
            groups.append(dict(stage=str(stage), reason=str(reason), count=len(symbols), symbols=symbols))
    decisions = {symbol: (group["stage"], group["reason"]) for group in groups for symbol in group["symbols"]}
    names = scan.get("shortlisted_symbols", telemetry.get("shortlisted_symbols"))
    if not isinstance(names, list):
        # Legacy journals: final breakout-specific outcomes can identify the watchlist.
        legacy = [symbol for symbol,(stage,reason) in decisions.items() if stage in ("Entered","Watching","Breakout","Capacity","Setup")]
        names = legacy if counts.get("Shortlisted") == len(legacy) else None
    shortlist = [dict(symbol=symbol, stage=decisions.get(symbol, ("Watching","Awaiting completed minute"))[0],
                     reason=decisions.get(symbol, ("Watching","Awaiting completed minute"))[1])
                 for symbol in names if isinstance(symbol,str)] if names is not None else None
    if shortlist is not None:
        shortlist.sort(key=lambda r:(r["stage"]!="Entered",r["symbol"]))
    previous = None
    for path in sorted(folder.glob("*.json"), reverse=True):
        try:
            earlier = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if earlier <= day and (prior := portal.snapshot(folder, earlier)).get("complete") is True and not portal.incomplete_coverage(prior):
            previous = earlier.isoformat()
            break
    # State is from this date only. Missing counts remain null, never zero.
    return dict(date=day.isoformat(), status=status, asof=state.get("asof"),
                progress=progress, last_completed=previous, running=running,
                counts={key: counts.get(key) for key in ("Scanned", "Price passed", "Volume passed", "Gain passed", "Shortlisted", "Entered")},
                missing_quotes=state.get("missing_quotes",telemetry.get("missing_quotes")), groups=groups,
                shortlist=shortlist, quote_diagnostics=scan.get("quote_diagnostics",telemetry.get("quote_diagnostics")), checked=counts.get("Scanned",telemetry.get("checked")), universe=telemetry.get("universe"),
                signal_count=len(state["trades"]) if base.with_suffix(".json").exists() and not state.get("invalid") else None)


def readiness(org, clock):
    local = bool(settings.DEBUG and getattr(settings, "KITE_LOCAL_QUOTE_SESSION_FILE", None))
    auto_configured = local and bool(getattr(settings, "V55_AUTO_SCAN_ENABLED", False))
    # Session tuple never leaves this function. This is a local expiry/scope check,
    # not proof of an authorized or fresh live quote.
    session = active_local_kite_session() if local else None
    scoped = bool(session and session[2] == org.pk)
    analysts = OrganizationMembership.objects.select_related("user", "role").filter(
        organization=org, organization__is_active=True, is_active=True,
        role__role_name=Role.RoleName.RESEARCH_ANALYST, user__is_active=True,
        user__is_verified=True)
    analyst = any(user_has_any_perm(m.user, portal.PaperDesk.required_permissions, membership=m) for m in analysts)
    next_day = clock.date() if paper.offset(clock) < 16 else clock.date() + timedelta(days=1)
    for _ in range(8):
        if scheduler.trading_day(next_day, automatic=True):
            break
        next_day += timedelta(days=1)
    else:
        next_day = None
    return dict(backend=True, configured=auto_configured, scheduler_running=bool(scheduler._started),
                scoped_session=scoped, analyst_ready=analyst,
                next_session=next_day.isoformat() if next_day else None,
                market_data_verified=False,
                note="Local session metadata only. Reconnect after 06:00 IST; verify actual market data at the next open.")


def _amount(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def _risk(entry, stop, qty):
    a, b = _amount(entry), _amount(stop)
    return str(((a-b)*qty).quantize(Decimal(".01"))) if a is not None and b is not None and a > b > 0 and qty > 0 else None


def published_signals(org, day):
    calls = PaperCall.objects.filter(organization=org, day=day).order_by("published_at", "pk")
    return [dict(id=c.pk, symbol=c.symbol, published_at=stamp(c.published_at),
                 entry=str(c.entry_min), stop=str(c.stop), target=str(c.target))
            for c in calls]


def executions(org, user, day):
    # Only this signed-in user's V55 live-route executions. Never infer closure
    # from entry order completion or recommendation status.
    refs = [review.code_for(c) for c in PaperCall.objects.filter(organization=org, day=day)]
    query = TradeExecution.objects.filter(user=user, recommendation__organization=org,
        recommendation__recommendation_code__in=refs).exclude(user_broker_account__broker__broker_code="MOCK").filter(
        Q(user_broker_account__isnull=True) |
        (Q(user_broker_account__user=user) & (Q(user_broker_account__organization=org) |
                                            Q(user_broker_account__organization__isnull=True)))
    ).select_related("recommendation").prefetch_related("legs__broker_orders__fills", "legs__broker_orders__user_broker_account__broker", "legs__instrument")
    result = []
    for execution in query:
        for leg in execution.legs.all():
            if leg.transaction_type != "BUY":
                continue
            orders = []
            confirmed_qty = 0
            for order in leg.broker_orders.all():
                # Guard against inconsistent imported records or other-account data.
                account = order.user_broker_account
                if account.user_id != user.pk or account.organization_id not in (None, org.pk) or account.broker.broker_code == "MOCK":
                    continue
                fill_rows = [f for f in order.fills.all() if order.broker_order_id and f.broker_trade_id
                             and not f.broker_trade_id.startswith("FILL-") and f.fill_quantity > 0]
                qty = sum(f.fill_quantity for f in fill_rows)
                confirmed_qty += qty
                orders.append(dict(status=order.order_status, submitted_at=stamp(order.submitted_at),
                    updated_at=stamp(order.updated_at), exchange_order_present=bool(order.broker_order_id),
                    reported_filled_qty=order.filled_quantity, confirmed_fill_qty=qty))
            if confirmed_qty:
                state = "Entry filled" if confirmed_qty >= leg.requested_quantity else "Partially filled"
            elif any(o["status"] == "REJECTED" for o in orders) or leg.execution_status == "FAILED":
                state = "Rejected / failed"
            elif any(o["reported_filled_qty"] for o in orders) or leg.filled_quantity:
                state = "Fill reported; exchange record unverified"
            elif leg.execution_status == "CANCELLED" or (orders and all(o["status"]=="CANCELLED" for o in orders)):
                state = "Cancelled"
            elif any(o["exchange_order_present"] for o in orders):
                state = "Order submitted"
            else:
                state = "Submission unconfirmed"
            terms = leg.leg_snapshot or {}
            entry = leg.limit_price or terms.get("entry_price_min")
            stop = terms.get("stop_loss_price")
            result.append(dict(symbol=execution.recommendation.underlying_symbol, leg_id=leg.pk,
                execution=execution.execution_code, state=state, initiated_at=stamp(execution.initiated_at),
                qty=leg.requested_quantity, confirmed_fill_qty=confirmed_qty,
                entry=str(entry) if entry is not None else None, stop=str(stop) if stop is not None else None,
                target=str(terms["target_price"]) if terms.get("target_price") is not None else None,
                planned_risk=_risk(entry, stop, leg.requested_quantity),
                realized_pnl=None, exit_status="Exit not reconciled" if confirmed_qty else "Not established",
                orders=orders))
    simulations = []
    for fill in PaperFill.objects.filter(call__organization=org, call__day=day, user=user, wallet=100000).select_related("call"):
        settled = fill.settlement or {}
        closed = settled.get("remaining") == 0 and settled.get("net") is not None and bool(settled.get("exit_time"))
        simulations.append(dict(symbol=fill.call.symbol, state="Closed simulation" if closed else "Open simulation",
            quantity=fill.quantity, entry=str(fill.price), stop=str(fill.call.stop), target=str(fill.call.target),
            planned_risk=_risk(fill.price, fill.call.stop, fill.quantity), net=settled.get("net") if closed else None,
            entry_time=stamp(fill.placed_at), exit_time=settled.get("exit_time") if closed else None))
    return dict(executions=result, simulations=simulations, live_realized_pnl=None,
        note="Entry fills are not trade closures. Broker P&L remains unavailable until attributable exits are reconciled.")


def shared_path(org, day):
    return root()/"operations"/"organizations"/str(org.pk)/"daily"/(day.isoformat()+".json")


def private_path(org, user, day):
    return root()/"operations"/"private"/str(org.pk)/str(user.pk)/"daily"/(day.isoformat()+".json")


def export_day(day, clock=None):
    """Scheduled after close, overwrite same day atomically with current DB evidence."""
    clock = clock or paper.now()
    if day > clock.date() or (day == clock.date() and clock.time() < paper.dt.time(15,30)):
        raise ValueError("Daily close report may only be exported after market close.")
    for org in Organization.objects.filter(is_active=True):
        report = dict(schema_version=1, date=day.isoformat(), generated_at=stamp(clock),
                      scanner=scan_status(org, day, clock), signals=published_signals(org, day))
        atomic_json(shared_path(org, day), report)
        # No customer data in the shared report.
        own_users = OrganizationMembership.objects.filter(organization=org, is_active=True,
            user__is_active=True).select_related("user")
        for member in own_users:
            atomic_json(private_path(org, member.user, day), dict(schema_version=1,
                date=day.isoformat(), generated_at=stamp(clock), **executions(org, member.user, day)))


def get_operations(org, user, day, clock):
    data = dict(scanner=scan_status(org, day, clock), signals=published_signals(org, day),
                lifecycle=executions(org, user, day), readiness=readiness(org, clock),
                report_saved=False, report_generated_at=None)
    shared, private = shared_path(org, day), private_path(org, user, day)
    try:
        saved = json.loads(shared.read_text(encoding="utf-8"))
        own = json.loads(private.read_text(encoding="utf-8"))
        if saved.get("date") == own.get("date") == day.isoformat():
            data.update(report_saved=True, report_generated_at=min(saved["generated_at"], own["generated_at"]))
            if day < clock.date():
                data.update(scanner=saved["scanner"], signals=saved["signals"], lifecycle=own)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return data


class V55Operations(APIView):
    permission_classes = [IsVerifiedUser, HasStrategyPlan]

    @extend_schema(
        responses={200: schema.success("V55Operations",
            scanner=serializers.DictField(),
            signals=serializers.ListField(child=serializers.DictField()),
            lifecycle=serializers.DictField(),
            readiness=serializers.DictField(),
            report_saved=serializers.BooleanField())},
    )
    def get(self, request):
        org = resolve_request_organization(request, required=True)
        membership = OrganizationMembership.objects.select_related("role").filter(
            organization=org, organization__is_active=True, user=request.user, is_active=True).first()
        if not membership:
            raise PermissionDenied("Active organization membership required.")
        clock = paper.now()
        try:
            day = date.fromisoformat(request.query_params.get("date", clock.date().isoformat()))
            if day > clock.date():
                raise ValueError()
        except (ValueError, TypeError):
            raise ValidationError("Choose an existing session date.")
        data = get_operations(org, request.user, day, clock)
        # Unpublished scan candidates and per-symbol rejection/quote evidence
        # belong to the analyst desk, not the investor API.
        allowed = (membership.role.role_name == Role.RoleName.RESEARCH_ANALYST
                   and user_has_any_perm(request.user, portal.PaperDesk.required_permissions, membership=membership))
        if not allowed:
            visible = {call.pk for call in PaperCall.objects.filter(organization=org, day=day)
                       if review.call_visible(call, request.user)}
            data["signals"] = [row for row in data["signals"] if row["id"] in visible]
            scanner = data["scanner"]
            data["scanner"] = {key: scanner.get(key) for key in
                               ("date", "status", "asof", "last_completed", "running")}
            data.pop("readiness", None)
        response = success_response(data=data)
        response["Cache-Control"] = "private, no-store"
        return response
