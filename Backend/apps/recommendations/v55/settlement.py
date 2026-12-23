"""Subscriber accounting runs in the market-data worker, independently of the UI."""
from decimal import Decimal, ROUND_HALF_UP

from ..models import PaperFill
from . import paper, rules
from .engine import minute, signal

COST = Decimal("0.002")


def money(amount):
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def evaluate(fill, event, first):
    entry, quantity = fill.price, fill.quantity
    placed = fill.placed_at.astimezone(paper.IST)
    i = paper.offset(placed)
    bars = event["bars"]
    if placed.date() != fill.call.day or i not in bars:
        return {}
    setup = signal(event)
    rule = rules.classify(setup) if setup else None
    if not rule:
        raise ValueError("Missing V55 setup for subscriber fill")
    # A minute candle cannot tell whether its extremes occurred before the tap.
    # Use only entry and close in that minute, then full OHLC from the next.
    e, close = float(entry), bars[i][3]
    own = dict(bars)
    own[i] = [e, max(e, close), min(e, close), close]
    x = dict(setup, subscriber=True, bars=own, i=i, e=e,
             stop=float(fill.call.stop), t=float(fill.call.target))
    result = rules.manage(x, *rule, first)
    partial = (quantity * 4 // 5 if result.get("eighty") else quantity // 2) if "partial" in result else 0
    j, price, reason = result["rest" if partial else "exit"]
    record = {"remaining": quantity - partial, "reason": reason}
    partial_price = money(entry * Decimal("1.03"))
    if partial:
        record.update(partial_qty=partial, partial_price=str(partial_price),
                      partial_time=minute(result["partial"]))
    if reason == "pending":
        mark = Decimal(str(bars[max(bars)][3]))
        record.update(mark=str(money(mark)), mark_time=minute(max(bars)),
                      unrealized=str(money((mark - entry) * (quantity - partial))))
        return record
    out = money(Decimal(str(price)))
    proceeds = partial * partial_price + (quantity - partial) * out
    gross = money(proceeds - quantity * entry)
    cost = money(quantity * entry * COST)
    record.update(remaining=0, exit_qty=quantity - partial, exit_time=minute(j),
                  exit_price=str(out), gross=str(gross), costs=str(cost), net=str(gross - cost))
    return record


def reconcile(org, day, pool, first_by_symbol):
    active = set()
    fills = PaperFill.objects.filter(call__organization=org, call__day=day).select_related("call")
    for fill in fills:
        if "net" in fill.settlement:
            continue
        symbol = fill.call.symbol
        record = evaluate(fill, pool[symbol], first_by_symbol[symbol])
        if record != fill.settlement:
            fill.settlement = record
            fill.save(update_fields=["settlement"])
            if record.get("remaining") == 0 and record.get("exit_time"):
                from django.db import transaction
                from ..performance.v55 import safe_export
                transaction.on_commit(lambda o=org.pk, u=fill.user_id, w=fill.wallet, d=day: safe_export(o,u,w,d))
        if "net" not in record:
            active.add(symbol)
    return active
