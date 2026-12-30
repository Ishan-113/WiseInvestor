"""Read-only historical report import, v1/v2 comparison and OFF-by-default research harness."""
from copy import deepcopy
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

from . import engine

DEFAULT_HISTORICAL_REPORT = dict(
    label="Reproducible historical baseline",
    source="Supplied historical candle audit",
    version=engine.V2_VERSION,
    entry_window="09:35–14:25 IST",
    square_off="14:30 IST",
    evaluable_days=4,
    data_unavailable_days=1,
    structural_confirmations=31,
    rejected_by_stop_cap=31,
    modeled_entries=0,
    target_exits=0,
    stop_exits=0,
    time_exits=0,
    unresolved_exits=0,
    net_pnl=None,
    win_rate=None,
    max_drawdown=None,
    expectancy=None,
    status="Evidence recorded · 0 modeled entries",
    note=(
        "Four evaluable days, one data-unavailable day, 31 structural confirmations, "
        "all rejected by the 2.5% stop cap, zero modeled entries. "
        "Full-session v2 backtest remains unavailable until replayed with genuine bid/ask quotes. "
        "No invented fills, win rate or P&L."
    ),
    imported=False,
)

RESEARCH_VARIANTS = (
    dict(
        id="v2_baseline_fixed_4r",
        label="v2 baseline · 0.3–2.5% stop · 4R",
        stop_band_mode="fixed",
        target_r=4,
        enabled_by_default=True,
    ),
    dict(
        id="research_fixed_3r",
        label="Research · 0.3–2.5% stop · 3R",
        stop_band_mode="fixed",
        target_r=3,
        enabled_by_default=False,
    ),
    dict(
        id="research_vol_adj_4r",
        label="Research · Vol-adjusted stop · 4R",
        stop_band_mode="volatility_adjusted",
        target_r=4,
        enabled_by_default=False,
    ),
    dict(
        id="research_vol_adj_3r",
        label="Research · Vol-adjusted stop · 3R",
        stop_band_mode="volatility_adjusted",
        target_r=3,
        enabled_by_default=False,
    ),
)


def v1_v2_comparison():
    return [
        dict(rule="Version", v1=engine.V1_VERSION, v2=engine.V2_VERSION),
        dict(rule="Entry window", v1="09:35–11:30 IST", v2="09:35–14:25 IST (last 5m boundary)"),
        dict(rule="No new entry at/after", v1="11:30 IST", v2="14:30 IST"),
        dict(rule="Mandatory square-off", v1="15:15 IST", v2="14:30 IST"),
        dict(rule="Contracts", v1="6 NIFTY (ITM/ATM/OTM × CE/PE)", v2="6 NIFTY (ITM/ATM/OTM × CE/PE)"),
        dict(rule="EMA200 gate", v1="Not required", v2="Not required"),
        dict(rule="Max trades / session", v1="3 total, 1 per contract", v2="3 total, 1 per contract"),
        dict(rule="Stop-distance band", v1="0.3%–2.5% (fixed)", v2="0.3%–2.5% (retained baseline)"),
        dict(rule="Target multiple", v1="4R", v2="4R (3R research OFF)"),
        dict(rule="Costs & slippage", v1="5 bps slip · 20 bps/side", v2="5 bps slip · 20 bps/side"),
        dict(rule="Execution mode", v1="PAPER only", v2="PAPER only"),
    ]


def _nonneg_int(payload, key):
    val = payload.get(key)
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        raise ValueError(f"{key} must be a non-negative integer")
    return val


def validate_historical_report(payload):
    """Strictly validate an imported reproducible historical JSON report."""
    if not isinstance(payload, dict):
        raise ValueError("Historical report must be a JSON object")
    evaluable_days = _nonneg_int(payload, "evaluable_days")
    unavailable_days = _nonneg_int(payload, "data_unavailable_days")
    confirmations = _nonneg_int(payload, "structural_confirmations")
    rejected_stop = _nonneg_int(payload, "rejected_by_stop_cap")
    modeled = _nonneg_int(payload, "modeled_entries")
    if rejected_stop > confirmations:
        raise ValueError("rejected_by_stop_cap cannot exceed structural_confirmations")
    if modeled > confirmations:
        raise ValueError("modeled_entries cannot exceed structural_confirmations")
    if evaluable_days == 0 and confirmations > 0:
        raise ValueError("structural_confirmations cannot be positive when evaluable_days is 0")
    target_exits = _nonneg_int(payload, "target_exits") if "target_exits" in payload else 0
    stop_exits = _nonneg_int(payload, "stop_exits") if "stop_exits" in payload else 0
    time_exits = _nonneg_int(payload, "time_exits") if "time_exits" in payload else 0
    unresolved_exits = _nonneg_int(payload, "unresolved_exits") if "unresolved_exits" in payload else 0
    if target_exits + stop_exits + time_exits + unresolved_exits > modeled:
        raise ValueError("Exit counts cannot exceed modeled_entries")
    if modeled == 0:
        for metric in ("net_pnl", "win_rate", "max_drawdown", "expectancy"):
            if payload.get(metric) not in (None, "", "—"):
                raise ValueError(f"Zero modeled entries cannot report {metric}")
    else:
        for metric in ("net_pnl", "win_rate", "max_drawdown", "expectancy"):
            value = payload.get(metric)
            if value not in (None, "", "—"):
                if isinstance(value, bool):
                    raise ValueError(f"{metric} must be numeric")
                try:
                    num = float(value)
                except (TypeError, ValueError):
                    raise ValueError(f"{metric} must be numeric") from None
                if not engine.finite(num):
                    raise ValueError(f"{metric} must be finite")
    default_note = (
        f"{evaluable_days} evaluable day(s), {unavailable_days} data-unavailable day(s), "
        f"{confirmations} structural confirmation(s), {rejected_stop} rejected by the 2.5% stop cap, "
        f"{modeled} modeled entries. Full-session v2 backtest remains unavailable until replayed "
        "with genuine historical bid/ask quotes."
    )
    report = deepcopy(DEFAULT_HISTORICAL_REPORT)
    report.update(
        label=str(payload.get("label") or "Imported historical report")[:80],
        source=str(payload.get("source") or "Uploaded JSON report")[:80],
        version=str(payload.get("version") or engine.V2_VERSION)[:32],
        entry_window=str(payload.get("entry_window") or "09:35–14:25 IST")[:40],
        square_off=str(payload.get("square_off") or "14:30 IST")[:20],
        evaluable_days=evaluable_days,
        data_unavailable_days=unavailable_days,
        structural_confirmations=confirmations,
        rejected_by_stop_cap=rejected_stop,
        modeled_entries=modeled,
        target_exits=target_exits,
        stop_exits=stop_exits,
        time_exits=time_exits,
        unresolved_exits=unresolved_exits,
        net_pnl=None if modeled == 0 else payload.get("net_pnl"),
        win_rate=None if modeled == 0 else payload.get("win_rate"),
        max_drawdown=None if modeled == 0 else payload.get("max_drawdown"),
        expectancy=None if modeled == 0 else payload.get("expectancy"),
        status=(
            f"Imported evidence · {modeled} modeled entries"
            if modeled else "Evidence recorded · 0 modeled entries"
        ),
        note=str(payload.get("note") or default_note)[:400],
        imported=True,
    )
    if "days" in payload and isinstance(payload["days"], list):
        report["day_count"] = len(payload["days"])
    return report


def _stop_band(bars, mode):
    if mode != "volatility_adjusted":
        return engine.STOP_MIN_PCT, engine.STOP_MAX_PCT
    # Research-only volatility-adjusted cap based on the opening 15m range %.
    # Never enabled by default in options-v2 production/paper execution.
    if len(bars) < 3 or bars[0][0] <= 0:
        return engine.STOP_MIN_PCT, engine.STOP_MAX_PCT
    op_high = max(b[1] for b in bars[:3])
    op_low = min(b[2] for b in bars[:3])
    op_mid = (op_high + op_low) / 2
    if op_mid <= 0:
        return engine.STOP_MIN_PCT, engine.STOP_MAX_PCT
    range_pct = Decimal(str((op_high - op_low) / op_mid))
    cap = max(Decimal(".025"), min(Decimal(".12"), range_pct * Decimal("0.6")))
    return engine.STOP_MIN_PCT, cap


def evaluate_backtest_variant(
    days,
    *,
    entry_start_minute=engine.ENTRY_START_MINUTE,
    entry_end_minute=engine.V2_ENTRY_END_MINUTE,
    time_exit_minute=engine.V2_TIME_EXIT_MINUTE,
    target_r=engine.TARGET_R,
    stop_band_mode="fixed",
    config=None,
):
    """Replay structured day records without inventing missing quotes or fills.

    Each item in ``days`` is a dict with:
      - ``day``: ISO date string
      - ``available``: bool (False marks data-unavailable day)
      - ``contracts``: list of contract dicts (same schema as engine.select)
      - ``bars_by_symbol``: dict[symbol, list[[o,h,l,c,v]]]
      - ``quotes_by_minute``: dict[int, dict[quote_key, quote_dict]] (optional)
    """
    cfg = dict(engine.DEFAULTS, **(config or {}))
    slip = engine.number(cfg["slippage_bps"]) / 10000
    fee = engine.number(cfg["charges_bps"]) / 10000
    evaluable_days = 0
    unavailable_days = 0
    confirmations = 0
    rejected_stop = 0
    skipped_missing_quote = 0
    trades = []
    unresolved_exits = 0

    for item in days:
        if not item.get("available"):
            unavailable_days += 1
            continue
        evaluable_days += 1
        day_date = datetime.fromisoformat(item["day"]).date()
        start = datetime.combine(day_date, time(9, 15), tzinfo=engine.IST)
        contracts = item.get("contracts", [])
        bars_map = item.get("bars_by_symbol", {})
        quotes_map = item.get("quotes_by_minute", {})
        day_trades = []
        entered = set()
        seen_confirm = set()

        max_minute = max(entry_end_minute, time_exit_minute)
        for minute in range(entry_start_minute, max_minute + 1, 5):
            at = start + timedelta(minutes=minute)
            bar_count = minute // 5
            quotes = quotes_map.get(minute) or {}
            # Manage open positions first
            for trade in day_trades:
                if "exit_at" in trade:
                    continue
                symbol = trade["symbol"]
                contract = next(c for c in contracts if c["symbol"] == symbol)
                tick = engine.number(contract["tick"])
                stop = engine.number(trade["stop"])
                target = engine.number(trade["target"])
                full_bars = bars_map.get(symbol, [])[:bar_count]
                entry_bar_idx = trade["entry_bar_idx"]
                if len(full_bars) > entry_bar_idx:
                    latest = full_bars[-1]
                    if engine.number(latest[2]) <= stop:
                        trade.setdefault("stop_seen_at", at.isoformat())
                    if latest[3] <= trade["midpoint"]:
                        trade.setdefault("midpoint_seen_at", at.isoformat())
                q = quotes.get("NFO:" + symbol)
                if not isinstance(q, dict):
                    continue
                try:
                    bid, ask, bid_qty, _ = engine.depth(q, contract, at)
                except ValueError:
                    continue
                reason = None
                if trade.get("stop_seen_at") or bid <= stop:
                    reason = "stop"
                elif minute >= time_exit_minute:
                    reason = "time"
                elif trade.get("midpoint_seen_at"):
                    reason = "midpoint"
                elif bid >= target:
                    reason = "target"
                if reason is None or bid_qty < trade["units"]:
                    continue
                entry = engine.number(trade["entry"])
                limit = target if reason == "target" else stop if reason == "stop" else bid
                fill = engine.tick_price(min(limit, bid) * (1 - slip), tick, ROUND_FLOOR)
                if fill <= 0:
                    continue
                gross = engine.money((fill - entry) * trade["units"])
                charge = engine.money((fill + entry) * trade["units"] * fee)
                trade.update(exit=str(fill), exit_at=at.isoformat(), reason=reason,
                             gross=str(gross), charges=str(charge), net=str(gross - charge))

            # Evaluate new entries strictly before entry_end_minute
            if not entry_start_minute <= minute < entry_end_minute:
                continue
            for contract in contracts:
                symbol = contract["symbol"]
                if symbol in entered:
                    continue
                bars = bars_map.get(symbol, [])[:bar_count]
                if len(bars) < 4:
                    continue
                reason_text, levels = engine.decision(bars)
                if "arm" not in levels:
                    continue
                key = (symbol, bar_count)
                if key not in seen_confirm:
                    seen_confirm.add(key)
                    confirmations += 1
                min_pct, max_pct = _stop_band(bars, stop_band_mode)
                close = engine.number(levels["confirmation"])
                stop = engine.number(levels["stop"])
                if stop >= close:
                    rejected_stop += 1
                    continue
                q = quotes.get("NFO:" + symbol)
                if not isinstance(q, dict):
                    est_risk = (close - stop) / close
                    if not min_pct <= est_risk <= max_pct:
                        rejected_stop += 1
                    else:
                        skipped_missing_quote += 1
                    continue
                try:
                    bid, ask, bid_qty, ask_qty = engine.depth(q, contract, at)
                except ValueError:
                    skipped_missing_quote += 1
                    continue
                if (ask - bid) / ask > engine.number(cfg["spread_bps"]) / 10000:
                    continue
                tick = engine.number(contract["tick"])
                entry = engine.tick_price(ask * (1 + slip), tick, ROUND_CEILING)
                risk = entry - stop
                if not close * Decimal(".998") <= entry <= close * Decimal("1.006") or risk <= 0:
                    continue
                if not min_pct <= risk / entry <= max_pct:
                    rejected_stop += 1
                    continue
                open_trades = [t for t in day_trades if "exit_at" not in t]
                net_so_far = sum(engine.number(t["net"]) for t in day_trades if "net" in t)
                cash = cfg["capital"] + net_so_far - sum(engine.number(t["reserved"]) for t in open_trades)
                reserved_risk = sum(engine.number(t["risk_reserved"]) for t in open_trades)
                risk_budget = cfg["capital"] * engine.number(cfg["risk_bps"]) / 10000 - reserved_risk
                lot = contract["lot"]
                stop_fill = engine.tick_price(stop * (1 - slip), tick, ROUND_FLOOR)
                per_unit_risk = entry - stop_fill + (entry + stop) * fee
                per_unit_cash = entry * (1 + fee)
                lots = int(min(cash / (per_unit_cash * lot), risk_budget / (per_unit_risk * lot),
                               engine.number(min(bid_qty, ask_qty)) / lot).to_integral_value(rounding=ROUND_FLOOR))
                if lots < 1 or len(day_trades) >= engine.MAX_TRADES:
                    continue
                units = lots * lot
                target = entry + target_r * risk
                trade = dict(
                    day=item["day"], symbol=symbol, arm=levels["arm"],
                    entry=str(entry), stop=str(stop), target=str(target),
                    midpoint=levels["midpoint"], lots=lots, units=units,
                    entry_at=at.isoformat(), entry_bar_idx=bar_count,
                    reserved=str(units * per_unit_cash), risk_reserved=str(units * per_unit_risk),
                )
                day_trades.append(trade)
                entered.add(symbol)

        for trade in day_trades:
            if "exit_at" not in trade:
                unresolved_exits += 1
        trades.extend(day_trades)

    closed = [t for t in trades if "net" in t]
    nets = [engine.number(t["net"]) for t in closed]
    equity = Decimal("0")
    peak = Decimal("0")
    max_dd = Decimal("0")
    for n in nets:
        equity += n
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    target_exits = sum(1 for t in closed if t["reason"] == "target")
    stop_exits = sum(1 for t in closed if t["reason"] == "stop")
    time_exits = sum(1 for t in closed if t["reason"] == "time")
    midpoint_exits = sum(1 for t in closed if t["reason"] == "midpoint")
    total_net = sum(nets, Decimal("0")) if closed else None
    win_rate = round(sum(1 for n in nets if n > 0) / len(nets) * 100, 2) if closed else None
    expectancy = str(engine.money(total_net / len(closed))) if closed else None
    return dict(
        stop_band_mode=stop_band_mode,
        target_r=target_r,
        evaluable_days=evaluable_days,
        data_unavailable_days=unavailable_days,
        structural_confirmations=confirmations,
        rejected_by_stop_cap=rejected_stop,
        skipped_missing_quote=skipped_missing_quote,
        modeled_entries=len(trades),
        closed_trades=len(closed),
        target_exits=target_exits,
        stop_exits=stop_exits,
        time_exits=time_exits,
        midpoint_exits=midpoint_exits,
        unresolved_exits=unresolved_exits,
        net_pnl=str(engine.money(total_net)) if total_net is not None else None,
        win_rate=win_rate,
        max_drawdown=str(engine.money(max_dd)) if closed else None,
        net_expectancy=expectancy,
        trade_frequency=round(len(trades) / evaluable_days, 2) if evaluable_days else 0.0,
    )


def chronological_holdout_compare(days, *, holdout_ratio=0.3, config=None):
    """Compare v2 baseline vs OFF-by-default research variants on train/holdout splits."""
    ordered = sorted(days, key=lambda d: d["day"])
    if not ordered:
        return dict(train_days=0, holdout_days=0, variants=[])
    cut = max(1, int(len(ordered) * (1 - holdout_ratio))) if len(ordered) > 1 else 1
    train, holdout = ordered[:cut], ordered[cut:]
    results = []
    for variant in RESEARCH_VARIANTS:
        results.append(dict(
            **variant,
            train=evaluate_backtest_variant(
                train, target_r=variant["target_r"],
                stop_band_mode=variant["stop_band_mode"], config=config,
            ),
            holdout=evaluate_backtest_variant(
                holdout, target_r=variant["target_r"],
                stop_band_mode=variant["stop_band_mode"], config=config,
            ),
        ))
    return dict(train_days=len(train), holdout_days=len(holdout), variants=results)
