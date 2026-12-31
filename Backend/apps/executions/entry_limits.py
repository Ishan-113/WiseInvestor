"""Entry-only reservations. Never submit orders here or restrict verified exits.

The cap measures authorized gross entry value, not a refundable cash balance.
Only a provably unclaimed batch may release its reservation before dispatch.
Once claimed, it stays charged for that IST day, including cancelled/rejected
submissions; existing filled turnover, unresolved older entries and higher
verified fills are taken into account conservatively.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from django.db import transaction
from django.db.models import F, Q
from django.db.models.functions import Round
from django.utils import timezone
from common.exceptions import ValidationError
from .models import DailyEntryBudget, StrategyQuantityLimit, TradeExecution, TradeExecutionLeg

CAP=Decimal("100000")
LEDGER_QUANTUM=Decimal("0.0001")
IST=ZoneInfo("Asia/Kolkata")
V55="v55-long"
GENERAL="research-recommendation"


def day_at(clock=None):
    return (clock or timezone.now()).astimezone(IST).date()


def fail(message, code="DAILY_ENTRY_LIMIT"):
    raise ValidationError(message=message,code=code)


def positive(value):
    try:
        value=Decimal(str(value))
        if value.is_finite() and value>0:
            return value
    except (InvalidOperation, TypeError, ValueError):
        pass
    return None


def is_live_account(account):
    return bool(account and account.broker.broker_code.upper()!="MOCK" and account.broker.connection_mode!="DEMO")


def strategy_key(rec):
    from apps.recommendations.hybrid_v55.review import HYBRID_PREFIX
    from apps.recommendations.v55.review import PREFIX
    if rec.recommendation_code.upper().startswith(HYBRID_PREFIX):
        return "v55-hybrid"
    return V55 if rec.recommendation_code.startswith(PREFIX) else GENERAL


def quantity_ceiling(rec, leg, org_id, *, code=None):
    key=code or strategy_key(rec)
    instrument=leg.instrument
    # A published quantity remains the hard maximum in the absence of a
    # separately configured, lower admin limit. Lots are converted to units.
    unit=1 if instrument.instrument_type=="EQ" else max(1,instrument.lot_size)
    published=leg.recommended_quantity * (unit if leg.quantity_type=="LOTS" and unit>1 else 1)
    configured=StrategyQuantityLimit.objects.filter(organization_id=org_id, strategy_code=key).values_list("max_quantity",flat=True).first() if org_id else None
    if key == GENERAL and getattr(rec, "investor_defined_quantity", False):
        # No analyst-set whole-order cap for investor-sized research. Keep the
        # configured administrator limit and the independent cash/turnover bound.
        return min(2147483647, configured*unit) if configured is not None else 2147483647
    return min(published, configured*unit) if configured is not None else published


def bounded_value(rec, legs, org_id):
    total=Decimal(0)
    configured=StrategyQuantityLimit.objects.filter(organization_id=org_id,strategy_code=strategy_key(rec)).values_list("max_quantity",flat=True).first() if org_id else None
    if configured is not None and all(item["instrument"].instrument_type=="EQ" for item in legs) and sum(item["requested_quantity"] for item in legs)>configured:
        fail("Total initial shares exceed the administrator's strategy entry limit.","STRATEGY_QUANTITY_LIMIT")
    for item in legs:
        leg=item["leg"]; inst=item["instrument"]; qty=item["requested_quantity"]
        if qty>quantity_ceiling(rec,leg,org_id):
            fail("Requested quantity exceeds this strategy's published or administrator quantity limit.","STRATEGY_QUANTITY_LIMIT")
        # No unbounded market, derivative margin, or short-entry valuation.
        # Existing broker exit and cancellation paths do not call this method.
        if inst.instrument_type!="EQ":
            fail("A verified capital/margin bound is required before derivative entries can use the daily budget.","ENTRY_CAPITAL_UNVERIFIED")
        if leg.transaction_type!="BUY" or item["order_type"]!="LIMIT" or not positive(item["limit_price"]):
            fail("New live entries require a bounded cash-equity buy limit for the daily turnover cap. Manage exits separately.","ENTRY_CAPITAL_UNVERIFIED")
        total+=positive(item["limit_price"])*qty
    if total<=0:
        fail("Entry value is unavailable.","ENTRY_CAPITAL_UNVERIFIED")
    return total


def bounds(day):
    start=datetime.combine(day,time.min,tzinfo=IST)
    return start,start+timedelta(days=1)


def accounted_other(user_id,day,exclude_execution_id=None):
    """Conservative legacy and cross-day pending usage, plus higher verified fills."""
    start,end=bounds(day)
    base=TradeExecutionLeg.objects.filter(
        trade_execution__user_id=user_id,
        trade_execution__execution_mode__in=["ASSISTED","AUTOMATED"],
        trade_execution__user_broker_account__isnull=False,
    ).exclude(trade_execution__user_broker_account__broker__broker_code__iexact="MOCK").exclude(
        trade_execution__user_broker_account__broker__connection_mode="DEMO")
    if exclude_execution_id:
        base=base.exclude(trade_execution_id=exclude_execution_id)
    base=base.filter(Q(trade_execution__initiated_at__gte=start,trade_execution__initiated_at__lt=end) |
        Q(trade_execution__initiated_at__lt=start,execution_status__in=["PENDING","PARTIAL"]) |
        Q(trade_execution__initiated_at__lt=start,executed_at__gte=start,executed_at__lt=end) |
        Q(trade_execution__initiated_at__lt=start,broker_orders__fills__exchange_timestamp__gte=start,broker_orders__fills__exchange_timestamp__lt=end)).distinct()
    other=Decimal(0)
    for leg in base.select_related("trade_execution"):
        mark=leg.trade_execution.recommendation_snapshot.get("entry_budget",{})
        same_day=mark.get("day")==day.isoformat()
        price=positive(leg.limit_price)
        avg=positive(leg.average_fill_price)
        if same_day:
            if leg.filled_quantity>leg.requested_quantity:
                # An impossible broker fill cannot establish remaining entry
                # capacity. Preserve the report; require reconciliation rather
                # than silently treating the extra shares as authorized.
                fail("Reported fill exceeds the authorized quantity. Reconcile it before another entry.",
                     "ENTRY_TURNOVER_UNVERIFIED")
            # Already reserved: only include higher verified fill amount.
            if avg and price and leg.filled_quantity:
                other+=max(Decimal(0),(avg-price)*leg.filled_quantity)
            continue
        if leg.execution_status in ("FAILED","CANCELLED") and not leg.filled_quantity and not leg.broker_orders.exists():
            continue
        if not price and not avg:
            fail("An earlier live entry has no verified price. Reconcile it before another entry.","ENTRY_TURNOVER_UNVERIFIED")
        # Carry forward older unresolved entries and today's late fills conservatively.
        other+=max(price or Decimal(0),avg or Decimal(0))*max(leg.requested_quantity,leg.filled_quantity)
    return other


def allowance(user_id,day=None):
    day=day or day_at()
    committed=DailyEntryBudget.objects.filter(user_id=user_id,day=day).values_list("committed",flat=True).first() or Decimal(0)
    used=committed+accounted_other(user_id,day)
    return {"day":day.isoformat(),"cap":str(CAP),"used":str(used),"remaining":str(max(Decimal(0),CAP-used))}


def reserve(user_id,amount,*,day=None,exclude_execution_id=None):
    """Atomic conditional update prevents concurrent tabs/accounts overspending."""
    day=day or day_at()
    amount=positive(amount)
    if amount is None:
        fail("Entry value is missing.","ENTRY_CAPITAL_UNVERIFIED")
    if amount>CAP:
        fail("This entry exceeds the INR 100,000 daily turnover allowance. Closing a trade does not restore it.")
    if amount!=amount.quantize(LEDGER_QUANTUM):
        fail("Entry value exceeds the supported ledger precision.","ENTRY_CAPITAL_UNVERIFIED")
    with transaction.atomic():
        budget,_=DailyEntryBudget.objects.get_or_create(user_id=user_id,day=day)
        other=accounted_other(user_id,day,exclude_execution_id)
        threshold=CAP-other-amount
        # Normalize both operands to the ledger's declared four decimals.
        # SQLite can otherwise compare an accumulated binary fraction slightly
        # above its exact decimal value and wrongly reject an exact-cap entry.
        eligible=DailyEntryBudget.objects.filter(pk=budget.pk).annotate(
            ledger_committed=Round(F("committed"),precision=4))
        if threshold<0 or not eligible.filter(ledger_committed__lte=threshold).update(
            committed=Round(F("committed")+amount,precision=4),updated_at=timezone.now()):
            fail("This entry exceeds the INR 100,000 daily turnover allowance. Closing a trade does not restore it.")
    return {"day":day.isoformat(),"amount":str(amount)}


def dispatch_check(execution):
    """Recheck queued entry bounds and account for pre-policy queued executions."""
    account=execution.user_broker_account
    if not is_live_account(account) or execution.execution_mode=="MANUAL":
        return
    org_id=account.organization_id or execution.recommendation.organization_id
    with transaction.atomic():
        locked=TradeExecution.objects.select_for_update().get(pk=execution.pk)
        items=[{"leg":x.recommendation_leg,"instrument":x.instrument,"requested_quantity":x.requested_quantity,
            "order_type":x.order_type,"limit_price":x.limit_price} for x in locked.legs.select_related("instrument","recommendation_leg__instrument")]
        amount=bounded_value(locked.recommendation,items,org_id)
        mark=locked.recommendation_snapshot.get("entry_budget")
        if mark:
            if mark.get("day")!=day_at().isoformat() or positive(mark.get("amount"))!=amount:
                fail("Entry authorization expired or terms changed; start a fresh review.","ENTRY_BUDGET_REVIEW_REQUIRED")
            budget=DailyEntryBudget.objects.filter(user_id=locked.user_id,day=day_at()).first()
            if not budget or budget.committed<amount or budget.committed+accounted_other(locked.user_id,day_at())>CAP:
                fail("Entry budget authorization is unavailable.","ENTRY_BUDGET_REVIEW_REQUIRED")
        else:
            if day_at(locked.initiated_at)!=day_at():
                fail("Queued entry is from a different trading day; review again.","ENTRY_BUDGET_REVIEW_REQUIRED")
            mark=reserve(locked.user_id,amount,exclude_execution_id=locked.pk)
            locked.recommendation_snapshot={**locked.recommendation_snapshot,"entry_budget":mark}
            locked.save(update_fields=["recommendation_snapshot"])
