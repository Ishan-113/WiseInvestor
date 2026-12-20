from decimal import Decimal
from django.db import transaction
from django.contrib.auth import get_user_model
import requests
from rest_framework.views import APIView
from rest_framework.exceptions import ValidationError
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from ..models import PaperCall, PaperFill
from . import paper
from .portal import journal, snapshot, fresh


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
    return (folder / f"{call.day}.lock").exists() and fresh(state, clock) and any(
        t["ticker"] == call.symbol and t["reason"] == "pending" for t in state["trades"])


class PaperFeed(APIView):
    permission_classes = [IsVerifiedUser]
    throttle_scope = "order_execute"

    def get(self, request):
        rows = []
        for call in feed(request).select_related("organization"):
            fill = PaperFill.objects.filter(call=call, user=request.user).first()
            rows.append(dict(id=call.pk, symbol=call.symbol, organization=call.organization.name,
                entry_min=str(call.entry_min), entry_max=str(call.entry_max), stop=str(call.stop),
                target=str(call.target), note=call.note, active=not fill and available(call),
                fill=f"{fill.quantity} @ ₹{fill.price}" if fill else None))
        return success_response(data=rows)

    @transaction.atomic
    def post(self, request):
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        if not isinstance(request.data, dict):
            raise ValidationError("Expected a paper recommendation ID.")
        ident = request.data.get("id")
        call = feed(request).filter(pk=ident).first() if type(ident) is int and 0 < ident < 2**63 else None
        if not call:
            raise ValidationError("Paper recommendation unavailable.")
        fill = PaperFill.objects.filter(call=call, user=request.user).first()
        if not fill:
            if not available(call):
                raise ValidationError("Entry closed.")
            price = quote(call.symbol, call.organization_id)
            if not call.entry_min <= price <= call.entry_max or not available(call):
                raise ValidationError("Outside entry range or window.")
            # Subscriber simulation uses a fixed INR 100,000 account with V55 costs.
            prior = PaperFill.objects.filter(user=request.user, call__day=call.day, call__organization=call.organization)
            cash = 100000 - sum(f.price*f.quantity*Decimal("1.002") for f in prior)
            qty = int(min(cash/(price*Decimal("1.002")), 500/(price*Decimal("1.002")-call.stop)))
            if qty < 1 or prior.count() >= 3:
                raise ValidationError("Paper limit reached.")
            fill, _ = PaperFill.objects.get_or_create(user=request.user, call=call,
                defaults=dict(price=price, quantity=qty))
        return success_response(data=dict(paper=True, quantity=fill.quantity, price=str(fill.price)))
