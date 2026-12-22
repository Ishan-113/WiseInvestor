"""Read-only sizing replay for completed V55 paper journals, not a backtest."""
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from heapq import heappop, heappush

from . import rules

STARTING_BALANCE = Decimal("20000.00")
COST = Decimal(str(rules.PAPER_COST))
RISK = Decimal(str(rules.PAPER_RISK_FRACTION))


def _money(amount):
    return amount.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def _minute(value):
    t = datetime.strptime(value, "%H:%M")
    return t.hour * 60 + t.minute


def _price(value):
    price = Decimal(str(value))
    if not price.is_finite() or price <= 0:
        raise ValueError("Invalid replay price")
    return price


def _terms(row):
    """Return the base exit and optional partial branch stored by the scanner."""
    if row["reason"] == "pending":
        raise ValueError("Open paper position")
    entered = _minute(row["entry_time"])
    entry, stop = _price(row["entry"]), _price(row["stop"])
    if stop >= entry:
        raise ValueError("Invalid entry risk")
    branch = row.get("replay_exit")
    if branch is None and row.get("partial_qty"):
        raise ValueError("The old journal did not record the partial rule")
    base = branch["base"] if branch else (row["exit_time"], row["exit"], row["reason"])
    exit_time, exit_price, reason = base
    if _minute(exit_time) < entered or reason == "pending":
        raise ValueError("Unresolved base exit")
    base = exit_time, _price(exit_price), reason
    partial = branch.get("partial") if branch else None
    if partial is not None:
        partial_time, rest_time, rest_price, rest_reason, eighty = partial
        if (
            not entered <= _minute(partial_time) <= min(_minute(exit_time), _minute(rest_time))
            or rest_reason == "pending"
            or not isinstance(eighty, bool)
        ):
            raise ValueError("Unresolved partial exit")
        partial = partial_time, rest_time, _price(rest_price), rest_reason, eighty
    return entered, entry, stop, base, partial


def build_replay(session=None, starting_balance=STARTING_BALANCE):
    """Resize recorded trades in time order. No market reads, persistence or execution."""
    starting = _money(_price(starting_balance))
    sample = not session or session.get("complete") is not True or session.get("invalid")
    rows = rules.sample_replay()["trades"] if sample else session.get("trades", [])
    candidates, trades = [], []
    invalid_skips = no_cash_skips = 0
    for row in rows:
        try:
            if not isinstance(row["ticker"], str) or not row["ticker"].strip():
                raise ValueError("Invalid symbol")
            candidates.append((_terms(row), row))
        except (InvalidOperation, KeyError, TypeError, ValueError):
            invalid_skips += 1

    cash = starting
    exits = []
    entered_symbols = set()
    for (entered, entry, stop, base, partial), row in sorted(candidates, key=lambda item: item[0][0]):
        if row["ticker"] in entered_symbols:
            invalid_skips += 1
            continue
        # Minute bars do not order contemporaneous fills; funds released in the same
        # minute cannot finance another entry until the following minute.
        while exits and exits[0][0] < entered:
            cash += heappop(exits)[1]
        entry_cost = entry * (1 + COST)
        risk_cost = entry - stop + entry * COST
        shares = int(min(cash / entry_cost, starting * RISK / risk_cost))
        if shares <= 0:
            no_cash_skips += 1
            continue
        entered_symbols.add(row["ticker"])

        exit_time, exit_price, reason = base
        partial_qty = (shares * 4 // 5 if partial[4] else shares // 2) if partial else 0
        partial_time, partial_price, partial_proceeds = "", "", Decimal("0")
        if partial_qty:
            partial_time, exit_time, exit_price, reason, _ = partial
            partial_price = entry * Decimal("1.03")
            partial_proceeds = partial_qty * partial_price
            heappush(exits, (_minute(partial_time), partial_proceeds))

        proceeds = (shares - partial_qty) * exit_price
        heappush(exits, (_minute(exit_time), proceeds))
        cash -= shares * entry_cost
        trades.append(dict(
            row, entry=entry, stop=stop, shares=shares, costs=_money(shares * entry * COST),
            partial_qty=partial_qty, partial_time=partial_time, partial_price=partial_price,
            exit_time=exit_time, exit=exit_price, reason=reason,
            net=_money(proceeds + partial_proceeds - shares * entry_cost),
        ))

    ending = _money(cash + sum(proceeds for _, proceeds in exits))
    net = ending - starting
    label = ("SIMULATION: synthetic example" if sample
             else "SIMULATION: resized completed-session paper trades")
    return dict(
        starting_balance=starting, ending_balance=ending, net_pnl=net,
        trades=trades, no_cash_skips=no_cash_skips, invalid_skips=invalid_skips,
        is_sample=bool(sample), label=label, session_asof=session.get("asof") if not sample else None,
        net=net, balance=ending, sample=bool(sample),
    )
