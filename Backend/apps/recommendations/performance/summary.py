"""Recompute metrics from individual trades, never daily summaries."""
from collections import defaultdict
from decimal import Decimal
from datetime import date
from .schema import dec, money, stamp

ZERO = Decimal(0)


def deduplicate(rows):
    seen, orders, result, duplicates = {}, set(), [], []
    for row in rows:
        trade_id = row["trade_id"]
        keys = [(str(row["broker"]), str(row["client_id"]), order) for order in row["order_ids"]]
        other = seen.get(trade_id)
        if other is not None:
            if other != row:
                raise ValueError("Conflicting duplicate trade ID: " + trade_id)
            duplicates.append(trade_id)
            continue
        # A closed trade may contain multiple exit legs, but separate trade
        # identities sharing a provider order have no allocation provenance.
        # Reject the ambiguous accounting instead of picking the first row.
        if any(k in orders for k in keys):
            raise ValueError("Conflicting broker order identity: " + trade_id)
        seen[trade_id] = row
        orders.update(keys)
        result.append(row)
    return result, duplicates


def summarize(rows, starting_capital=None):
    rows, duplicates = deduplicate(rows)
    rows.sort(key=lambda r: (stamp(r["exit_time"]), stamp(r["entry_time"]), r["trade_id"]))
    net_known = all(r["net_pnl"] is not None for r in rows)
    charge_known = all(r["charges"] is not None for r in rows)
    basis = "net" if net_known else "gross"
    key = "net_pnl" if net_known else "gross_pnl"
    gains = [dec(r[key]) for r in rows]
    wins = [x for x in gains if x > 0]
    losses = [x for x in gains if x < 0]
    turnover=sum((dec(r.get('source_entry_price',r['entry_price']))*r['qty'] for r in rows),ZERO)
    gross_profit = sum(wins, ZERO)
    gross_loss = -sum(losses, ZERO)
    running, peak, dd, dd_pct, streak, max_streak = ZERO, ZERO, ZERO, ZERO, 0, 0
    days, exit_days, months = defaultdict(list), {}, defaultdict(list)
    split = {"option_type": defaultdict(list), "entry_time_bucket": defaultdict(list), "days_to_expiry": defaultdict(list)}
    curve, drawdown_curve = [], []
    for row, pnl in zip(rows, gains):
        entry = stamp(row["entry_time"])
        exit = stamp(row["exit_time"])
        day = entry.date().isoformat()
        days[day].append(pnl)
        months[day[:7]].append(pnl)
        split["option_type"][row["option_type"] or "EQUITY"].append(pnl)
        split["entry_time_bucket"][entry.strftime("%H:00")].append(pnl)
        dte = (date.fromisoformat(row["expiry"]) - entry.date()).days if row["expiry"] else "N/A"
        split["days_to_expiry"][str(dte)].append(pnl)
        running += pnl
        peak = max(peak, running)
        dd = min(dd, running - peak)
        if starting_capital is not None and dec(starting_capital) + peak > 0:
            dd_pct = min(dd_pct, (running-peak) / (dec(starting_capital)+peak) * 100)
        streak = streak + 1 if pnl < 0 else 0
        max_streak = max(max_streak, streak)
        exit_days[exit.date().isoformat()] = (running, running-peak)
        drawdown_curve.append(dict(time=row["exit_time"],drawdown=money(running-peak)))
    for day, (pnl, drawdown) in sorted(exit_days.items()):
        curve.append(dict(date=day,cumulative_pnl=money(pnl),drawdown=money(drawdown)))
    def groups(mapping, key_name):
        return [{key_name: name, "trades": len(values), "pnl": money(sum(values,ZERO))}
                for name, values in sorted(mapping.items())]
    totals = {d: sum(v,ZERO) for d,v in days.items()}
    def day_record(fn):
        if not totals:
            return None
        d = fn(totals, key=totals.get)
        return {"date": d, "pnl": money(totals[d])}
    def rate(num,denom):
        return money(Decimal(num)*100/denom) if denom else 0.0
    return dict(
        pnl_basis=basis, total_trades=len(rows), wins=len(wins), losses=len(losses),
        entry_turnover=money(turnover), return_on_entry_notional_pct=money(sum(gains,ZERO)*100/turnover) if turnover else None,
        flats=len(rows)-len(wins)-len(losses), win_rate=rate(len(wins),len(rows)),
        gross_pnl=money(sum((dec(r["gross_pnl"]) for r in rows), ZERO)),
        charges=money(sum((dec(r["charges"]) for r in rows), ZERO)) if charge_known else None,
        net_pnl=money(sum((dec(r["net_pnl"]) for r in rows), ZERO)) if net_known else None,
        avg_win=money(gross_profit/len(wins)) if wins else None,
        avg_loss=money(-gross_loss/len(losses)) if losses else None,
        profit_factor=money(gross_profit/gross_loss) if gross_loss else None,
        expectancy=money(sum(gains,ZERO)/len(rows)) if rows else None,
        best_trade=money(max(gains)) if gains else None, worst_trade=money(min(gains)) if gains else None,
        max_drawdown=money(dd), max_drawdown_pct=money(dd_pct) if starting_capital is not None else None,
        longest_losing_streak=max_streak, worst_day=day_record(min), best_day=day_record(max),
        trading_days=len(days), profitable_days=sum(x>0 for x in totals.values()),
        losing_days=sum(x<0 for x in totals.values()), equity_curve=curve,drawdown_curve=drawdown_curve,
        monthly=groups(months,"month"), splits={k:groups(v,"bucket") for k,v in split.items()},
        ce_trades=sum(r["option_type"]=="CE" for r in rows), pe_trades=sum(r["option_type"]=="PE" for r in rows),
        first_entry=min((r["entry_time"] for r in rows),default=None),
        avg_holding_minutes=money(sum((dec(r["holding_minutes"]) for r in rows),ZERO)/len(rows)) if rows else None,
        duplicate_trade_ids=duplicates,
    )


def daily_summary(rows):
    """The daily contract needs totals and drawdown, not full curves or splits.

    Keep the same ordering, Decimal arithmetic and rounding as summarize().
    Avoid creating monthly/option buckets and per-trade curve objects just to
    discard them during each validated daily file read.
    """
    rows, _ = deduplicate(rows)
    rows.sort(key=lambda r: (stamp(r["exit_time"]), stamp(r["entry_time"]), r["trade_id"]))
    net_known = all(r["net_pnl"] is not None for r in rows)
    charge_known = all(r["charges"] is not None for r in rows)
    gains = [dec(r["net_pnl"] if net_known else r["gross_pnl"]) for r in rows]
    wins = sum(x > 0 for x in gains)
    losses = sum(x < 0 for x in gains)
    total = sum(gains, ZERO)
    turnover = sum((dec(r.get("source_entry_price", r["entry_price"])) * r["qty"] for r in rows), ZERO)
    running = peak = dd = ZERO
    for pnl in gains:
        running += pnl
        peak = max(peak, running)
        dd = min(dd, running - peak)
    return dict(
        pnl_basis="net" if net_known else "gross", total_trades=len(rows),
        wins=wins, losses=losses, flats=len(rows)-wins-losses,
        win_rate=money(Decimal(wins)*100/len(rows)) if rows else 0.0,
        gross_pnl=money(sum((dec(r["gross_pnl"]) for r in rows), ZERO)),
        charges=money(sum((dec(r["charges"]) for r in rows), ZERO)) if charge_known else None,
        net_pnl=money(total) if net_known else None,
        best_trade=money(max(gains)) if gains else None,
        worst_trade=money(min(gains)) if gains else None,
        max_intraday_drawdown=money(dd),
        ce_trades=sum(r["option_type"]=="CE" for r in rows),
        pe_trades=sum(r["option_type"]=="PE" for r in rows),
        first_entry=min((r["entry_time"] for r in rows),default=None),
        avg_holding_minutes=money(sum((dec(r["holding_minutes"]) for r in rows), ZERO)/len(rows)) if rows else None,
        entry_turnover=money(turnover),
        return_on_entry_notional_pct=money(total*100/turnover) if turnover else None,
    )
