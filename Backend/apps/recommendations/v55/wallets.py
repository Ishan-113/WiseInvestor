"""One immutable starting balance per subscriber, organization and test size.

Rebuild balances from fills so retries and repeated snapshots never credit twice.
"""
from decimal import Decimal

from ..models import PaperFill
from .settlement import COST, money

SIZES = (20000, 100000, 300000, 500000)
RISK = Decimal("0.005")


def balances(user, org_id, day):
    accounts = {size: dict(wallet=size, balance=Decimal(size), deployed=Decimal(0),
                           net=Decimal(0), closed=0, open=0, blocked=False) for size in SIZES}
    today = {}
    fills = PaperFill.objects.filter(user=user, call__organization_id=org_id,
                                     call__day__lte=day).select_related("call")
    for fill in fills:
        account = accounts[fill.wallet]
        result = fill.settlement
        current = fill.call.day == day
        if current:
            today[fill.call_id, fill.wallet] = fill
        if "net" in result:
            net = Decimal(result["net"])
            account["balance"] += net
            if current:
                account["net"] += net
                account["closed"] += 1
        else:
            if not current:
                account["blocked"] = True
            account["open"] += 1
            sold = result.get("partial_qty", 0)
            if sold:
                account["balance"] += (Decimal(result["partial_price"]) - fill.price) * sold
            # Reserve the full estimated round-trip cost until final settlement.
            account["deployed"] += (fill.quantity - sold) * fill.price + money(fill.quantity * fill.price * COST)
    for a in accounts.values():
        a["cash"] = a["balance"] - a["deployed"]
        a["risk"] = max(Decimal(0), a["balance"] * RISK)
    return accounts, today


def size_for(account, price, stop):
    if account["blocked"] or account["closed"] + account["open"] >= 3 or not 0 < stop < price:
        return 0
    unit = price * (1 + COST)
    return max(0, int(min(account["cash"] / unit, account["risk"] / (unit - stop))))
