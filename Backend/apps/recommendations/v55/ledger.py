"""Read-only strategy history; simulated and broker records remain separate."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
import json
from datetime import date
from pathlib import Path
from django.core.paginator import Paginator
from django.db.models import Q

from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError, PermissionDenied
from common import api_schema as schema
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from apps.subscriptions.strategy_access import HasStrategyPlan
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from apps.orders.models import BrokerOrderFill
from ..models import PaperCall, PaperFill
from . import paper, portal, review
from ..performance import matched_report
from ..performance.v55 import root as performance_root
from ..options_radar.paper_report import private_report_allowed

ARCHIVE = Path(__file__).with_name("v55_sma9_backtest.json")
TRADE_FIELDS = ("ticker", "slot", "entry_time", "entry", "stop", "target",
                "exit_time", "exit", "reason", "shares", "partial_qty",
                "partial_time", "partial_price", "net", "observed")


def daily_history(org):
    """Read the existing worker's atomic, date-keyed journals; no broker calls."""
    folder = portal.journal(org)
    days = set()
    for extension in (".json", ".started", ".error"):
        for path in folder.glob("*" + extension):
            try:
                day = date.fromisoformat(path.stem)
            except ValueError:
                continue
            if day.isoformat() == path.stem and day <= paper.now().date():
                days.add(day)
    sessions, trades = [], []
    for day in sorted(days, reverse=True):
        exists = (folder / f"{day}.json").is_file()
        state = portal.snapshot(folder, day)
        status = ("invalid" if state.get("invalid") else
                  "blocked" if portal.incomplete_coverage(state) else
                  "complete" if exists and state.get("complete") is True else
                  "incomplete" if exists else
                  "failed" if (folder / f"{day}.error").exists() else "no_snapshot")
        sessions.append(dict(date=str(day), status=status, asof=state.get("asof"),
                             trade_count=len(state["trades"]) if exists and not state.get("invalid") else None))
        if status in ("invalid", "failed", "no_snapshot", "blocked"):
            continue
        for row in state["trades"]:
            trade = {key: row.get(key) for key in TRADE_FIELDS}
            trade.update(date=str(day), session_status=status)
            if trade["reason"] == "pending":
                trade.update(exit_time=None, exit=None, net=None)
            trades.append(trade)
    return dict(kind="daily_strategy_simulation", time_zone="Asia/Kolkata",
                sessions=sessions, trades=trades)


def broker_fills(user, org, page=None, search=""):
    """Only actual persisted exchange fills from this user's V55 orders."""
    fills = BrokerOrderFill.objects.filter(
        broker_order__trade_execution_leg__trade_execution__user=user,
        broker_order__trade_execution_leg__trade_execution__recommendation__organization=org,
        broker_order__trade_execution_leg__trade_execution__recommendation__recommendation_code__startswith=review.PREFIX,
        broker_order__user_broker_account__user=user,
        broker_order__user_broker_account__organization=org,
        fill_quantity__gt=0,
    ).exclude(broker_trade_id="").exclude(broker_trade_id__startswith="FILL-").exclude(broker_order__broker_order_id="").select_related("broker_order").order_by("-exchange_timestamp", "-pk")
    if search:
        try: day=date.fromisoformat(search)
        except ValueError: day=None
        condition=Q(broker_order__trading_symbol__icontains=search)
        if day: condition |= Q(exchange_timestamp__date=day)
        fills=fills.filter(condition)
    pagination={}
    if page is not None:
        current=Paginator(fills,20).get_page(page)
        pagination={"pagination":dict(page=current.number,pages=current.paginator.num_pages,count=current.paginator.count)}
        fills=current.object_list
    return dict(**pagination, kind="broker_reported_fills", time_zone="Asia/Kolkata", fills=[
        dict(symbol=f.broker_order.trading_symbol, side=f.broker_order.transaction_type,
             time=f.exchange_timestamp.astimezone(paper.IST).isoformat(),
             quantity=f.fill_quantity, price=str(f.fill_price),
             broker_order_id=f.broker_order.broker_order_id, broker_trade_id=f.broker_trade_id,
             brokerage=str(f.brokerage), charges=str(f.charges))
        for f in fills
    ])


def forward_fills(user, org, page=None, search=""):
    fills = PaperFill.objects.filter(call__organization=org, user=user).select_related("call").order_by("-placed_at", "-pk")
    if search:
        try: day=date.fromisoformat(search)
        except ValueError: day=None
        condition=Q(call__symbol__icontains=search)
        if day: condition |= Q(call__day=day)
        fills=fills.filter(condition)
    pagination={}
    if page is not None:
        current=Paginator(fills,20).get_page(page)
        pagination={"pagination":dict(page=current.number,pages=current.paginator.num_pages,count=current.paginator.count)}
        fills=current.object_list
    trades = []
    for f in fills:
        result = f.settlement
        trades.append(dict(date=str(f.call.day), ticker=f.call.symbol, wallet=f.wallet,
            entry_time=f.placed_at.astimezone(paper.IST).strftime("%H:%M:%S"),
            entry=str(f.price), shares=f.quantity, stop=str(f.call.stop), target=str(f.call.target),
            **{k: result.get(k) for k in ("exit_time", "exit_price", "reason", "net", "gross", "costs",
                                           "partial_qty", "partial_price", "partial_time")}))
    for trade in trades:
        trade["exit"] = trade.pop("exit_price")
    return dict(**pagination,kind="subscriber_forward_simulation", time_zone="Asia/Kolkata", trades=trades)


class V55Ledger(APIView):
    permission_classes = [IsVerifiedUser, HasStrategyPlan]

    @extend_schema(
        responses={200: schema.success("V55Ledger",
            kind=serializers.CharField(required=False),
            sessions=serializers.ListField(child=serializers.DictField(), required=False),
            trades=serializers.ListField(child=serializers.DictField(), required=False),
            fills=serializers.ListField(child=serializers.DictField(), required=False),
            pagination=serializers.DictField(required=False))},
    )
    def get(self, request):
        kind = request.query_params.get("kind", "archive")
        if kind == "archive":
            try:
                data = (matched_report.original_archive(performance_root())
                        if private_report_allowed(request) else None)
                if data is None:
                    data = json.loads(ARCHIVE.read_text(encoding="utf-8"))
                    data["report_version"] = matched_report.LEGACY_VERSION
                    data["cost_model"] = matched_report.LEGACY_COST_MODEL
                    data["trade_count"] = len(data["trades"])
                    data["kite_comparison"] = json.loads(ARCHIVE.with_name("v55_kite_comparison.json").read_text(encoding="utf-8"))
            except (ValueError, KeyError, OSError) as exc:
                raise ValidationError("Historical report unavailable or invalid.") from exc
        elif kind in ("daily", "forward", "broker"):
            org = resolve_request_organization(request, required=True)
            if not OrganizationMembership.objects.filter(
                organization=org, organization__is_active=True,
                user=request.user, is_active=True
            ).exists():
                raise PermissionDenied("Active organization membership required.")
            page=request.query_params.get("page")
            search=request.query_params.get("search","").strip()[:80]
            if page is not None:
                try: page=int(page)
                except ValueError: raise ValidationError("Invalid page.")
                if page<1: raise ValidationError("Invalid page.")
            scope_args = (request.user, org) if page is None and not search else (request.user, org, page, search)
            data = (daily_history(org) if kind == "daily" else
                    forward_fills(*scope_args) if kind == "forward" else
                    broker_fills(*scope_args))
            if kind == "daily" and not portal._analyst_kite_membership(request.user, org):
                # Never expose unpublished current observations through the history API.
                today = paper.now().date()
                visible = {call.symbol for call in PaperCall.objects.filter(organization=org, day=today)
                           if review.call_visible(call, request.user)}
                data["trades"] = [t for t in data["trades"] if t["date"] != str(today) or t["ticker"] in visible]
                for session in data.get("sessions", []):
                    if session["date"] == str(today) and session["trade_count"] is not None:
                        session["trade_count"] = sum(t["date"] == str(today) for t in data["trades"])
            if kind == "daily" and page is not None:
                q=search.upper()
                sessions=[("sessions",r) for r in data["sessions"] if q in r["date"]]
                trades=[("trades",r) for r in data["trades"]
                    if q in f"{r['date']} {r['ticker']}".upper()]
                current=Paginator(sessions+trades,20).get_page(page)
                data.update(sessions=[],trades=[],pagination=dict(
                    page=current.number,pages=current.paginator.num_pages,count=current.paginator.count))
                for group,row in current.object_list: data[group].append(row)
        else:
            raise ValidationError("Unknown ledger kind.")
        response = success_response(data=data)
        response["Cache-Control"] = "private, no-store"
        return response
