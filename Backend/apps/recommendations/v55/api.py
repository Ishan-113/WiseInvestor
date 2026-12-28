from drf_spectacular.utils import extend_schema, inline_serializer, PolymorphicProxySerializer
from rest_framework import serializers
from decimal import Decimal
from django.db import transaction
from django.contrib.auth import get_user_model
import requests
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from common import api_schema as schema
from common.permissions import IsVerifiedUser
from apps.organizations.risk_controls import blocked_scopes, require_entries_enabled
from common.utilities import success_response
from apps.subscriptions.strategy_access import HasStrategyPlan
from ..models import PaperCall, PaperFill
from . import paper, review
from .settlement import money
from .wallets import SIZES, balances, size_for
from .portal import journal, snapshot, fresh, signals, incomplete_coverage, worker_active


def feed(request):
    org = resolve_request_organization(request, required=False)
    memberships = OrganizationMembership.objects.filter(user=request.user, is_active=True, organization__is_active=True)
    if org:
        memberships = memberships.filter(organization=org)
    return PaperCall.objects.filter(organization_id__in=memberships.values("organization_id"),
                                    day=paper.now().date()).order_by("-published_at")


def quote(symbol, org_id):
    key = "NSE:" + symbol
    try:
        q = paper.connect(org_id)("quote", i=key)[key]
        stamp = paper.dt.datetime.fromisoformat(q["timestamp"]).replace(tzinfo=paper.IST)
        price = Decimal(str(q["last_price"]))
        if price.is_finite() and 0 <= (paper.now()-stamp).total_seconds() <= 10:
            return price
    except (requests.RequestException, RuntimeError, ValueError, KeyError, TypeError, ArithmeticError):
        pass
    raise ValidationError("Fresh Kite quote unavailable. No paper trade placed.")


def available(call):
    clock = paper.now()
    if not 15 <= paper.offset(clock) < 25 or call.day != clock.date():
        return False
    folder = journal(call.organization)
    state = snapshot(folder, call.day)
    return not incomplete_coverage(state) and worker_active(folder / f"{call.day}.lock") and fresh(state, clock) and any(
        t["ticker"] == call.symbol and t["reason"] == "pending" and not t.get("duplicate") and not t.get("historical_only") for t in signals(state))


class PaperFeed(APIView):
    permission_classes = [IsVerifiedUser, HasStrategyPlan]
    throttle_scope = "order_execute"

    @extend_schema(
        responses={200: PolymorphicProxySerializer(
            component_name="PaperFeedResponse",
            serializers=[
                schema.success("PaperCalls", inline_serializer(name="PaperCallRow", many=True, fields={
                    "id": serializers.IntegerField(), "symbol": serializers.CharField(),
                    "wallets": serializers.ListField(child=serializers.DictField()),
                    "window_open": serializers.BooleanField(), "active": serializers.BooleanField(),
                })),
                schema.success("PaperAlerts", positions=serializers.ListField(child=serializers.DictField()),
                               unavailable=serializers.BooleanField()),
            ], resource_type_field_name=None,
        )},
    )
    def get(self, request):
        if request.query_params.get("view") == "exit-alerts":
            from .alerts import scan
            org = resolve_request_organization(request, required=False)
            response = success_response(data=scan(request.user, org, paper.now()))
            response["Cache-Control"] = "private, no-store"
            return response
        rows = []
        ledgers = {}
        calls = list(feed(request).select_related("organization"))
        reviews = {rec.recommendation_code: rec for rec in review.open_recommendations(calls, paper.now())}
        for call in calls:
            rec = reviews.get(review.code_for(call))
            if not review.call_visible(call, request.user):
                continue
            if call.organization_id not in ledgers:
                ledgers[call.organization_id] = balances(request.user, call.organization_id, call.day)
            accounts, fills = ledgers[call.organization_id]
            from ..preferences import v55_selected
            active = v55_selected(request.user, call.organization_id) and available(call) and not blocked_scopes(request.user.pk, (call.organization_id,), v55=True)
            folder = journal(call.organization)
            stale = not (worker_active(folder / f"{call.day}.lock")
                         and fresh(snapshot(folder, call.day), paper.now()))
            wallets = []
            for size, account in accounts.items():
                fill = fills.get((call.pk, size))
                result = None
                if fill:
                    result = dict(fill.settlement)
                    if "net" not in result:
                        result["stale"] = stale
                    result["entry_time"] = fill.placed_at.astimezone(paper.IST).strftime("%H:%M:%S")
                summary = dict(closed=account["closed"], open=account["open"], net=str(money(account["net"])))
                wallets.append(dict(wallet=size, balance=str(money(account["balance"])),
                    cash=str(money(account["cash"])), risk=str(money(account["risk"])),
                    deployed=str(money(account["deployed"])), blocked=account["blocked"],
                    preview=size_for(account, call.entry_max, call.stop) if not fill else 0,
                    day_summary=summary, settlement=result,
                    fill=f"{fill.quantity} @ ₹{fill.price}" if fill else None))
            # Existing clients use the original one-lakh account.
            default = next(w for w in wallets if w["wallet"] == 100000)
            if not (active and rec and review.review_is_current(rec, request.user, paper.now())):
                rec = None
            legs = list(rec.legs.all()[:2]) if rec else []
            leg = legs[0] if len(legs) == 1 else None
            rows.append(dict(id=call.pk, **default, wallets=wallets, window_open=active,
                symbol=call.symbol, organization=call.organization.name,
                observed_at=(rec.entry_start if rec else call.published_at).isoformat(),
                model_quantity_ceiling=leg.recommended_quantity if leg else None,
                live_entry=float(leg.entry_price_max) if leg and leg.entry_price_max else None,
                live_stop=float(leg.stop_loss_price) if leg and leg.stop_loss_price else None,
                live_target=float(leg.target_price) if leg and leg.target_price else None,
                expires_at=rec.entry_end.isoformat() if rec else None,
                live_review_id=rec.pk if rec else None,
                entry_min=str(call.entry_min), entry_max=str(call.entry_max), stop=str(call.stop),
                target=str(call.target), note=call.note, active=not default["fill"] and active))
        response = success_response(data=rows)
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(
        request={"application/json": {"type": "object", "required": ["id"], "properties": {
            "id": {"type": "integer"}, "wallet": {"oneOf": [
                {"type": "integer"}, {"type": "string", "enum": ["all"]},
            ]},
        }}},
        responses={200: schema.success("PaperFillResult",
            paper=serializers.BooleanField(),
            wallet=serializers.IntegerField(required=False),
            quantity=serializers.IntegerField(required=False),
            price=serializers.CharField(required=False),
            fills=serializers.ListField(child=serializers.DictField(), required=False),
            skipped=serializers.ListField(child=serializers.IntegerField(), required=False))},
    )
    @transaction.atomic
    def post(self, request):
        if not isinstance(request.data, dict):
            raise ValidationError("Expected a paper recommendation ID.")
        if set(request.data) - {"id", "wallet"} or {"mode", "live", "action"} & set(request.query_params):
            raise ValidationError("V55 accepts only a paper recommendation ID and optional virtual wallet.")
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        ident = request.data.get("id")
        call = feed(request).filter(pk=ident).first() if type(ident) is int and 0 < ident < 2**63 else None
        if not call or not review.call_visible(call, request.user):
            raise ValidationError("Paper recommendation unavailable.")
        choice = request.data.get("wallet", 100000)
        if choice != "all" and (type(choice) is not int or choice not in SIZES):
            raise ValidationError("Invalid virtual wallet.")
        sizes = SIZES if choice == "all" else (choice,)
        accounts, fills = balances(request.user, call.organization_id, call.day)
        pending = [size for size in sizes if (call.pk, size) not in fills]
        if pending:
            from ..preferences import v55_selected
            if not v55_selected(request.user, call.organization_id):
                raise ValidationError("V55 is not selected in your strategy preferences.")
            require_entries_enabled(request.user.pk, (call.organization_id,), v55=True)
            if not available(call):
                raise ValidationError("Entry closed.")
            price = quote(call.symbol, call.organization_id)
            if not call.entry_min <= price <= call.entry_max or not available(call):
                raise ValidationError("Outside entry range or window.")
            placed_at = paper.now()
            if placed_at.date() != call.day or not 15 <= paper.offset(placed_at) < 25:
                raise ValidationError("Entry closed.")
            created_ids = []
            for size in pending:
                qty = size_for(accounts[size], price, call.stop)
                if qty:
                    fills[call.pk, size], created = PaperFill.objects.get_or_create(
                        user=request.user, call=call, wallet=size, defaults=dict(price=price, quantity=qty))
                    if created:
                        created_ids.append(fills[call.pk, size].pk)
            # All wallets filled from this quote share one candle boundary.
            PaperFill.objects.filter(pk__in=created_ids).update(placed_at=placed_at)
        placed = [dict(paper=True, wallet=size, quantity=f.quantity, price=str(f.price))
                  for size in sizes if (f := fills.get((call.pk, size)))]
        if not placed:
            raise ValidationError("Insufficient buying power, unresolved session or daily limit.")
        if choice == "all":
            skipped = [size for size in sizes if (call.pk, size) not in fills]
            return success_response(data=dict(paper=True, fills=placed, skipped=skipped))
        return success_response(data=placed[0])
