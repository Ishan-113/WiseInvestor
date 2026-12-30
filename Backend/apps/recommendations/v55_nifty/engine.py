"""V55 Nifty PAPER rules, version options-v2 (full-session entry, 14:30 IST square-off)."""
from collections import Counter
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
import math
import re

from ..v55.paper import IST
from ..v55.rules import bar
from ..weighted_risky.engine import finite, valid_bar

V1_VERSION = "options-v1"
V2_VERSION = "options-v2"
VERSION = V2_VERSION
ENTRY_START_MINUTE = 20        # 09:35 IST
V1_ENTRY_END_MINUTE = 135      # 11:30 IST
V2_ENTRY_END_MINUTE = 315      # 14:30 IST (last 5m boundary is 14:25 / minute 310)
V1_TIME_EXIT_MINUTE = 360      # 15:15 IST
V2_TIME_EXIT_MINUTE = 315      # 14:30 IST
MAX_TRADES = 3
STOP_MIN_PCT = Decimal(".003")
STOP_MAX_PCT = Decimal(".025")
TARGET_R = 4
DEFAULTS = dict(capital=100000, risk_bps=50, spread_bps=150, slippage_bps=5,
                charges_bps=20, expiry_mode="weekly", strike_mode="all")


def version_rules(version=VERSION):
    """Return (entry_start, entry_end, time_exit, window_label) for a strategy version."""
    if version == V1_VERSION:
        return (ENTRY_START_MINUTE, V1_ENTRY_END_MINUTE, V1_TIME_EXIT_MINUTE, "09:35–11:30 IST")
    return (ENTRY_START_MINUTE, V2_ENTRY_END_MINUTE, V2_TIME_EXIT_MINUTE, "09:35–14:30 IST")


def select(rows, spot, at, expiry_mode, strike_mode):
    if not finite(spot) or spot <= 0:
        raise ValueError("Invalid underlying price")
    chain = {}
    for row in rows:
        if (row["segment"], row["exchange"], row["name"]) != ("NFO-OPT", "NFO", "NIFTY"):
            continue
        expiry = date.fromisoformat(row["expiry"])
        side, symbol = row["instrument_type"], row["tradingsymbol"]
        if expiry < at.date() or side not in ("CE", "PE"):
            continue
        strike, lot, token = float(row["strike"]), int(row["lot_size"]), int(row["instrument_token"])
        tick = float(row["tick_size"])
        if not all(finite(v) and v > 0 for v in (strike, tick, lot, token)):
            raise ValueError("Invalid option instrument master row")
        suffix = re.escape(f"{strike:g}{side}")
        monthly_code = f"{expiry.year % 100:02d}" + (
            "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()[expiry.month - 1]
        )
        weekly_code = f"{expiry.year % 100:02d}{'123456789OND'[expiry.month - 1]}{expiry.day:02d}"
        monthly = bool(re.fullmatch(rf"NIFTY{monthly_code}{suffix}", symbol))
        if not monthly and not re.fullmatch(rf"NIFTY{weekly_code}{suffix}", symbol):
            raise ValueError("Unrecognized NIFTY contract series in instrument master")
        chain.setdefault((expiry, monthly), {}).setdefault(strike, {}).setdefault(side, []).append(
            dict(symbol=symbol, token=token, lot=lot, tick=tick, strike=strike, side=side, expiry=expiry.isoformat()))
    requested = expiry_mode == "monthly"
    expiries = sorted(k for k in chain if k[1] is requested)
    if not expiries:
        raise ValueError(f"No listed {expiry_mode} NIFTY expiry")
    strikes = chain[expiries[0]]
    ordered = sorted(strikes)
    index = min(range(len(ordered)), key=lambda i: (abs(ordered[i] - spot), ordered[i]))
    if strike_mode != "ATM" and not 0 < index < len(ordered) - 1:
        raise ValueError("Missing adjacent listed strike")
    contracts = []
    for side, direction in (("CE", -1), ("PE", 1)):
        for label, step in (("ITM", direction), ("ATM", 0), ("OTM", -direction)):
            if strike_mode not in ("all", label):
                continue
            matches = strikes[ordered[index + step]].get(side, [])
            if len(matches) != 1:
                raise ValueError(f"Missing or duplicate {side} {label} instrument")
            contracts.append(dict(matches[0], moneyness=label))
    for field in ("token", "symbol"):
        if len({c[field] for c in contracts}) != len(contracts):
            raise ValueError(f"Duplicate selected instrument {field}")
    if len({c["lot"] for c in contracts}) != 1:
        raise ValueError("Inconsistent lot size within selected expiry")
    return contracts


def stamp(value):
    dt = datetime.fromisoformat(value)
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt.astimezone(IST)


def fresh(value, at, seconds):
    try:
        return timedelta(0) <= at - stamp(value) <= timedelta(seconds=seconds)
    except (TypeError, ValueError):
        return False


def candles(raw, start, at):
    end = min(int((at - start).total_seconds() // 300), 75)
    rows = {}
    for time, *values in raw:
        offset = (stamp(time) - start).total_seconds()
        if not 0 <= offset < end * 300:
            continue
        slot, remainder = divmod(offset, 300)
        if remainder or slot in rows or not valid_bar(values) or values[4] <= 0:
            raise ValueError("Duplicate, off-grid or invalid five-minute option candle")
        rows[slot] = values
    if set(rows) != set(range(end)):
        raise ValueError("Missing completed five-minute option candles")
    return [rows[i] for i in range(end)]


def decision(bars):
    if len(bars) < 3:
        return "Waiting for opening range", {}
    opening, high, low, close, volume = bar(bars[:3])
    midpoint = (high + low) / 2
    vwap = sum(sum(b[1:4]) * b[4] for b in bars[:3]) / (3 * volume)
    levels = dict(opening_high=high, midpoint=midpoint, opening_vwap=vwap)
    if close <= opening:
        return "Opening premium did not close above its open", levels
    if close <= midpoint:
        return "Opening premium did not close above its range midpoint", levels
    if close < vwap:
        return "Opening premium closed below opening VWAP", levels
    after = bars[3:]
    if any(b[2] <= midpoint for b in after):
        return "Opening midpoint invalidated", levels
    if not after:
        return "Waiting for completed confirmation", levels
    o, h, l, c, _ = after[-1]
    if c <= o or c < l + .6 * (h - l):
        return "Confirmation did not close bullish in upper 40%", levels
    previous = after[:-1]
    if c > high and all(b[1] <= high for b in previous):
        return "Opening breakout confirmed", dict(levels, arm="opening breakout", confirmation=c,
                                                stop=midpoint * .999)
    pullback = high - .118 * (high - low)
    if (previous and any(b[2] <= pullback for b in after) and c >= pullback
            and c > previous[-1][1] and c >= l + .75 * (h - l)):
        return "Pullback recovery confirmed", dict(levels, arm="pullback recovery", confirmation=c,
                                                  stop=max(midpoint, l) * .999)
    if len(previous) >= 3:
        ceiling = max(b[1] for b in previous[-3:])
        floor = min(b[2] for b in previous[-3:])
        if (ceiling - floor) / ceiling <= .012 and c > ceiling and c >= close:
            return "Compression breakout confirmed", dict(levels, arm="compression", confirmation=c,
                                                         stop=min(l, floor) * .999)
    return "No opening breakout, compression or pullback confirmation", levels


def number(value):
    return Decimal(str(value))


def money(value):
    return value.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def tick_price(price, tick, rounding):
    return (price / tick).to_integral_value(rounding=rounding) * tick


def depth(quote, contract, at):
    if (quote.get("instrument_token") != contract["token"]
            or not fresh(quote.get("timestamp"), at, 15)
            or not fresh(quote.get("last_trade_time"), at, 60)):
        raise ValueError("Missing or stale option quote/trade")
    try:
        bid, ask = (quote["depth"][side][0] for side in ("buy", "sell"))
        prices = [level["price"] for level in (bid, ask)]
        quantities = [level["quantity"] for level in (bid, ask)]
        if not all(finite(price) and price > 0 for price in prices) or prices[0] > prices[1]:
            raise ValueError()
        if not all(type(q) is int and q >= 0 for q in quantities):
            raise ValueError()
    except (KeyError, IndexError, TypeError, ValueError):
        raise ValueError("Invalid two-sided option depth") from None
    return (*map(number, prices), *quantities)


def apply(state, quotes, bars_by_symbol, at, minute, *, entry_issue="", boundary=None):
    quotes = quotes if isinstance(quotes, dict) else {}
    bars_by_symbol = bars_by_symbol if isinstance(bars_by_symbol, dict) else {}
    config = state["config"]
    entry_start, entry_end, time_exit, window_label = version_rules(state.get("version", VERSION))
    rows = []
    decisions = state.setdefault("entry_decisions", {})
    state.setdefault("trades", [])
    session_closed = minute >= 375
    slip = number(config["slippage_bps"]) / 10000
    fee = number(config["charges_bps"]) / 10000
    for contract in state["contracts"]:
        symbol = contract["symbol"]
        trades = state["trades"]
        position = next((t for t in trades if t["symbol"] == symbol), None)
        bars = bars_by_symbol.get(symbol)
        tick = number(contract["tick"])
        row = dict(contract)
        rows.append(row)
        quote = quotes.get("NFO:" + symbol, {})
        if not isinstance(quote, dict):
            quote = {}
        book = quote.get("depth", {})
        bids = book.get("buy", []) if isinstance(book, dict) else []
        asks = book.get("sell", []) if isinstance(book, dict) else []
        bids = [{"price": level.get("price"), "quantity": level.get("quantity")}
                for level in bids if isinstance(level, dict)] if isinstance(bids, list) else []
        asks = [{"price": level.get("price"), "quantity": level.get("quantity")}
                for level in asks if isinstance(level, dict)] if isinstance(asks, list) else []
        quote_time, trade_time = quote.get("timestamp"), quote.get("last_trade_time")
        row.update(decision_at=at.isoformat(), quote_at=quote_time, last_trade_at=trade_time,
                   quote_fresh=fresh(quote_time, at, 15), trade_fresh=fresh(trade_time, at, 60),
                   bid_depth=bids, ask_depth=asks,
                   candle_boundary=(boundary.isoformat() if boundary else state.get("bar_boundary")),
                   completed_candle_count=len(bars) if isinstance(bars, list) else 0)
        if bids and asks:
            row.update(bid=bids[0]["price"], ask=asks[0]["price"],
                       bid_qty=bids[0]["quantity"], ask_qty=asks[0]["quantity"])
            try:
                ask = number(asks[0]["price"])
                if ask > 0:
                    row["spread_bps"] = str(money((ask - number(bids[0]["price"])) / ask * 10000))
            except (TypeError, ValueError, ArithmeticError):
                pass
        evaluated = False
        try:
            if session_closed or date.fromisoformat(contract["expiry"]) < at.date():
                raise ValueError("Session closed; unresolved positions require reconciliation")
            if position is not None:
                if "exit_at" in position:
                    raise ValueError("Paper trade already completed")
                row.update(entry=position["entry"], stop=position["stop"],
                           target=position["target"], midpoint=position["midpoint"])
                stop, target = map(number, (position["stop"], position["target"]))
                start = datetime.combine(at.date(), time(9, 15), tzinfo=IST)
                entry_age = (stamp(position["entry_at"]) - start).total_seconds()
                # Use full post-entry candles to preserve adverse evidence across gaps.
                first_full = math.ceil(entry_age / 300)
                subsequent = bars[first_full:] if isinstance(bars, list) else []
                for i, candle in enumerate(subsequent, start=first_full + 1):
                    closed_at = (start + timedelta(minutes=5 * i)).isoformat()
                    if number(candle[2]) <= stop:
                        position.setdefault("stop_seen_at", closed_at)
                    if candle[3] <= position["midpoint"]:
                        position.setdefault("midpoint_seen_at", closed_at)
            bid, ask, bid_qty, ask_qty = depth(quote, contract, at)
            quote_at = stamp(quote["timestamp"])
            row.update(bid=str(bid), ask=str(ask), bid_qty=bid_qty, ask_qty=ask_qty,
                       quote_at=quote_at.isoformat())
            if position is not None:
                if quote_at <= max(stamp(position["entry_quote_at"]), stamp(position["entry_at"])):
                    raise ValueError("Waiting for an option quote after the paper entry")
                units = position["units"]
                if bid <= stop:
                    position["stop_seen_at"] = min(quote_at.isoformat(),
                                                   position.get("stop_seen_at", quote_at.isoformat()))
                if position.get("stop_seen_at"):
                    reason, trigger = "stop", stamp(position["stop_seen_at"])
                elif minute >= time_exit:
                    reason, trigger = "time", start + timedelta(minutes=time_exit)
                elif position.get("midpoint_seen_at"):
                    reason, trigger = "midpoint", stamp(position["midpoint_seen_at"])
                elif bid >= target:
                    reason, trigger = "target", quote_at
                else:
                    raise ValueError("Paper position open; monitoring observed bid")
                if quote_at < trigger:
                    raise ValueError(f"{reason} exit waiting for a post-trigger bid")
                if bid_qty < units:
                    raise ValueError(f"{reason} exit waiting for sufficient bid depth")
                entry = number(position["entry"])
                limit = target if reason == "target" else stop if reason == "stop" else bid
                fill = tick_price(min(limit, bid) * (1 - slip), tick, ROUND_FLOOR)
                if fill <= 0:
                    raise ValueError("Observed bid cannot support a positive slipped fill")
                gross = money((fill - entry) * units)
                charge = money((fill + entry) * units * fee)
                position.update(exit=str(fill), exit_at=at.isoformat(), exit_quote_at=quote_at.isoformat(), reason=reason,
                                gross=str(gross), charges=str(charge), net=str(gross - charge))
                row["reason"] = f"Paper exit · {reason}"
                continue
            if not entry_start <= minute < entry_end:
                raise ValueError(f"Outside paper entry window {window_label}")
            if not isinstance(bars, list):
                raise ValueError(bars or "Missing completed option candles")
            reason, levels = decision(bars)
            row.update(levels)
            if "arm" not in levels:
                evaluated = not entry_issue
                raise ValueError(reason)
            if boundary is not None and quote_at < boundary:
                raise ValueError("Option quote predates candle confirmation")
            if entry_issue or symbol in state.get("evaluated_symbols", ()):
                raise ValueError(entry_issue or "Confirmation already evaluated")
            state.setdefault("evaluated_symbols", []).append(symbol)
            evaluated = True
            if (ask - bid) / ask > number(config["spread_bps"]) / 10000:
                raise ValueError("Option spread exceeds configured limit")
            entry = tick_price(ask * (1 + slip), tick, ROUND_CEILING)
            stop = number(levels["stop"])
            close = number(levels["confirmation"])
            risk = entry - stop
            if not close * Decimal(".998") <= entry <= close * Decimal("1.006") or risk <= 0:
                raise ValueError("Ask fill outside confirmation band or stop invalid")
            if not STOP_MIN_PCT <= risk / entry <= STOP_MAX_PCT:
                raise ValueError("Stop distance outside retained 0.3–2.5% band")
            net = sum(number(t["net"]) for t in trades if "net" in t)
            open_trades = [t for t in trades if "exit_at" not in t]
            cash = config["capital"] + net - sum(number(t["reserved"]) for t in open_trades)
            reserved_risk = sum(number(t["risk_reserved"]) for t in open_trades)
            risk_budget = config["capital"] * number(config["risk_bps"]) / 10000 - reserved_risk
            lot = contract["lot"]
            stop_fill = tick_price(stop * (1 - slip), tick, ROUND_FLOOR)
            per_unit_risk = entry - stop_fill + (entry + stop) * fee
            per_unit_cash = entry * (1 + fee)
            lots = int(min(cash / (per_unit_cash * lot), risk_budget / (per_unit_risk * lot),
                           number(min(bid_qty, ask_qty)) / lot).to_integral_value(rounding=ROUND_FLOOR))
            if lots < 1:
                raise ValueError("One lot exceeds available cash, paper risk or displayed depth")
            if len(trades) >= MAX_TRADES:
                raise ValueError("Three-entry session limit reached")
            units = lots * lot
            target = entry + TARGET_R * risk
            trades.append(dict(symbol=symbol, arm=levels["arm"], entry=str(entry), stop=str(stop),
                               target=str(target), midpoint=levels["midpoint"], lots=lots, units=units,
                               entry_at=at.isoformat(), entry_quote_at=quote_at.isoformat(), reserved=str(units * per_unit_cash),
                               risk_reserved=str(units * per_unit_risk)))
            row.update(reason="PAPER entry", target=str(target), entry=str(entry))
        except ValueError as exc:
            row["reason"] = str(exc)
        finally:
            if evaluated:
                decisions[symbol] = dict(reason=row["reason"], at=at.isoformat())
            if symbol in decisions:
                row["last_entry"] = decisions[symbol]
    state.update(rows=rows, observed_at=at.isoformat(),
                 reason_counts=dict(Counter(row["reason"] for row in rows)))
