"""Deterministic Market Analysis, Recommendation Suggestions, Payoff Calculator, and AI Research Assistant."""
from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from apps.instruments.models import Instrument
from apps.marketdata import services as md_services
from integrations.marketdata.mock import get_market_data_provider


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _round(val: float, digits: int = 2) -> float:
    return round(float(val), digits)


def _sma(values: list[float], period: int) -> float | None:
    if len(values) < period or period <= 0:
        return None
    return sum(values[-period:]) / period


def _ema_series(values: list[float], period: int) -> list[float]:
    if not values or period <= 0:
        return []
    k = 2.0 / (period + 1)
    series = [values[0]]
    for price in values[1:]:
        series.append(price * k + series[-1] * (1.0 - k))
    return series


def _rsi(values: list[float], period: int = 14) -> float | None:
    if len(values) < period + 1:
        return None
    gains = []
    losses = []
    for prev, curr in zip(values[-period - 1 : -1], values[-period:]):
        diff = curr - prev
        gains.append(max(diff, 0.0))
        losses.append(abs(min(diff, 0.0)))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def _macd(values: list[float], fast: int = 12, slow: int = 26, signal: int = 9) -> dict[str, float | None]:
    if len(values) < slow:
        return {"macd_line": None, "signal_line": None, "histogram": None}
    ema_fast = _ema_series(values, fast)
    ema_slow = _ema_series(values, slow)
    macd_series = [f - s for f, s in zip(ema_fast, ema_slow)]
    sig_series = _ema_series(macd_series, signal)
    macd_val = macd_series[-1]
    sig_val = sig_series[-1]
    return {
        "macd_line": _round(macd_val, 4),
        "signal_line": _round(sig_val, 4),
        "histogram": _round(macd_val - sig_val, 4),
    }


def _bollinger_bands(values: list[float], period: int = 20, num_std: float = 2.0) -> dict[str, float | None]:
    if len(values) < period:
        return {"upper": None, "middle": None, "lower": None}
    window = values[-period:]
    mean = sum(window) / period
    variance = sum((x - mean) ** 2 for x in window) / period
    std = math.sqrt(variance)
    return {
        "upper": _round(mean + num_std * std, 2),
        "middle": _round(mean, 2),
        "lower": _round(max(0.05, mean - num_std * std), 2),
    }


def _vwap(candles: list[dict[str, Any]]) -> float | None:
    total_pv = 0.0
    total_vol = 0.0
    for c in candles:
        high = _to_float(c.get("high_price"))
        low = _to_float(c.get("low_price"))
        close = _to_float(c.get("close_price"))
        vol = _to_float(c.get("volume"))
        typical = (high + low + close) / 3.0
        total_pv += typical * vol
        total_vol += vol
    if total_vol <= 0:
        return None
    return total_pv / total_vol


def _support_resistance(candles: list[dict[str, Any]]) -> dict[str, float | None]:
    if not candles:
        return {"pivot": None, "support_1": None, "resistance_1": None, "swing_low": None, "swing_high": None}
    highs = [_to_float(c.get("high_price")) for c in candles]
    lows = [_to_float(c.get("low_price")) for c in candles]
    last_close = _to_float(candles[-1].get("close_price"))
    recent_high = max(highs[-20:])
    recent_low = min(lows[-20:])
    pivot = (recent_high + recent_low + last_close) / 3.0
    support_1 = 2 * pivot - recent_high
    resistance_1 = 2 * pivot - recent_low
    return {
        "pivot": _round(pivot, 2),
        "support_1": _round(max(0.05, support_1), 2),
        "resistance_1": _round(resistance_1, 2),
        "swing_low": _round(recent_low, 2),
        "swing_high": _round(recent_high, 2),
    }


def analyze_instrument(instrument: Instrument, timeframe: str = "5m", limit: int = 60) -> dict[str, Any]:
    """
    Fetch latest available market data and compute deterministic technical analysis
    for `instrument`. Never fabricates missing OI or Option Chain data.
    """
    quotes = md_services.get_quotes(instrument_ids=[instrument.id])
    quote = quotes[0] if quotes else None

    provider = get_market_data_provider()
    candles = provider.get_historical_candles(
        exchange=instrument.exchange.exchange_code,
        trading_symbol=instrument.trading_symbol,
        timeframe=timeframe,
        limit=limit,
    )

    closes = [_to_float(c.get("close_price")) for c in candles if c.get("close_price") is not None]
    volumes = [_to_float(c.get("volume")) for c in candles]

    last_price = _to_float(quote["last_price"]) if quote else (closes[-1] if closes else None)
    prev_close = _to_float(quote["close_price"]) if quote else (closes[-2] if len(closes) >= 2 else last_price)
    change = (last_price - prev_close) if (last_price is not None and prev_close is not None) else None
    change_pct = ((change / prev_close) * 100.0) if (change is not None and prev_close) else None

    sma_14 = _sma(closes, 14)
    sma_20 = _sma(closes, 20)
    sma_50 = _sma(closes, 50)
    ema_14_series = _ema_series(closes, 14)
    ema_20_series = _ema_series(closes, 20)
    ema_14 = ema_14_series[-1] if ema_14_series else None
    ema_20 = ema_20_series[-1] if ema_20_series else None
    rsi_14 = _rsi(closes, 14)
    macd = _macd(closes)
    bollinger = _bollinger_bands(closes)
    vwap_val = _vwap(candles)
    levels = _support_resistance(candles)

    # Volatility (std dev of returns in %)
    volatility_pct = None
    if len(closes) >= 15:
        rets = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes)) if closes[i - 1] > 0]
        if rets:
            mean_r = sum(rets) / len(rets)
            var_r = sum((r - mean_r) ** 2 for r in rets) / len(rets)
            volatility_pct = _round(math.sqrt(var_r) * 100.0, 3)

    # Trend & momentum classification
    trend = "SIDEWAYS"
    if last_price is not None and sma_20 is not None and ema_14 is not None:
        if last_price > sma_20 and ema_14 > sma_20:
            trend = "BULLISH"
        elif last_price < sma_20 and ema_14 < sma_20:
            trend = "BEARISH"

    momentum = "NEUTRAL"
    if rsi_14 is not None:
        if rsi_14 >= 60:
            momentum = "STRONG_BULLISH" if rsi_14 < 75 else "OVERBOUGHT"
        elif rsi_14 <= 40:
            momentum = "STRONG_BEARISH" if rsi_14 > 25 else "OVERSOLD"

    market_data = {
        "available": quote is not None or bool(candles),
        "last_price": _round(last_price, 2) if last_price is not None else None,
        "open_price": _to_float(quote["open_price"]) if quote else None,
        "high_price": _to_float(quote["high_price"]) if quote else None,
        "low_price": _to_float(quote["low_price"]) if quote else None,
        "close_price": _round(prev_close, 2) if prev_close is not None else None,
        "change": _round(change, 2) if change is not None else None,
        "change_pct": _round(change_pct, 2) if change_pct is not None else None,
        "volume": quote["volume"] if quote else (int(volumes[-1]) if volumes else None),
        "avg_volume": int(sum(volumes[-20:]) / len(volumes[-20:])) if volumes else None,
        "provider": quote["provider"] if quote else provider.provider_code,
        "timestamp": quote["quote_timestamp"] if quote else (candles[-1]["candle_timestamp"].isoformat() if candles else None),
        "timeframe": timeframe,
        "candle_count": len(candles),
        "open_interest": None,
        "oi_change": None,
        "implied_volatility": None,
    }

    analysis = {
        "trend": trend,
        "momentum": momentum,
        "vwap": _round(vwap_val, 2) if vwap_val is not None else None,
        "sma_14": _round(sma_14, 2) if sma_14 is not None else None,
        "sma_20": _round(sma_20, 2) if sma_20 is not None else None,
        "sma_50": _round(sma_50, 2) if sma_50 is not None else None,
        "ema_14": _round(ema_14, 2) if ema_14 is not None else None,
        "ema_20": _round(ema_20, 2) if ema_20 is not None else None,
        "rsi_14": _round(rsi_14, 2) if rsi_14 is not None else None,
        "macd": macd,
        "bollinger_bands": bollinger,
        "support_resistance": levels,
        "volatility_pct": volatility_pct,
        "futures_oi_analysis": {
            "available": False,
            "classification": None,
            "note": "Open Interest & Change in OI are not supplied by the active market data provider; OI buildup classification is omitted.",
        },
        "options_chain_analysis": {
            "available": False,
            "pcr": None,
            "note": "Live Option Chain, IV, and Greeks are not supplied by the active market data provider.",
        },
    }

    return {
        "instrument": {
            "id": instrument.id,
            "trading_symbol": instrument.trading_symbol,
            "underlying_symbol": instrument.underlying_symbol,
            "company_name": instrument.company_name or instrument.underlying_symbol,
            "exchange_code": instrument.exchange.exchange_code,
            "instrument_type": instrument.instrument_type,
            "segment": instrument.segment,
            "series": instrument.series,
            "security_code": instrument.security_code,
            "isin": instrument.isin,
            "expiry_date": instrument.expiry_date.isoformat() if instrument.expiry_date else None,
            "strike_price": str(instrument.strike_price) if instrument.strike_price is not None else None,
            "option_type": instrument.option_type,
            "lot_size": instrument.lot_size,
            "tick_size": str(instrument.tick_size),
        },
        "market_data": market_data,
        "analysis": analysis,
    }


def generate_suggestions(
    instrument: Instrument,
    market_data: dict[str, Any],
    analysis: dict[str, Any],
) -> dict[str, Any]:
    """Generate transparent, explainable recommendation suggestions from calculated technicals."""
    price = market_data.get("last_price")
    if price is None:
        return {
            "available": False,
            "reason": "Market price data is unavailable for this instrument.",
        }

    score = 50
    reasons: list[str] = []
    supporting: list[str] = []

    rsi = analysis.get("rsi_14")
    sma_20 = analysis.get("sma_20")
    ema_14 = analysis.get("ema_14")
    vwap = analysis.get("vwap")
    macd_hist = (analysis.get("macd") or {}).get("histogram")
    bb = analysis.get("bollinger_bands") or {}
    levels = analysis.get("support_resistance") or {}

    if sma_20 is not None:
        if price > sma_20:
            score += 12
            supporting.append(f"Price ({price}) > SMA-20 ({sma_20})")
            reasons.append("Price is trading above its 20-period simple moving average, indicating upward bias.")
        else:
            score -= 12
            supporting.append(f"Price ({price}) < SMA-20 ({sma_20})")
            reasons.append("Price is trading below its 20-period simple moving average, indicating downward pressure.")

    if ema_14 is not None and sma_20 is not None:
        if ema_14 > sma_20:
            score += 8
            supporting.append(f"EMA-14 ({ema_14}) > SMA-20 ({sma_20})")
        else:
            score -= 8
            supporting.append(f"EMA-14 ({ema_14}) < SMA-20 ({sma_20})")

    if vwap is not None:
        if price >= vwap:
            score += 8
            supporting.append(f"Price >= VWAP ({vwap})")
            reasons.append("Price holds above VWAP, showing buyer control on volume-weighted average.")
        else:
            score -= 8
            supporting.append(f"Price < VWAP ({vwap})")
            reasons.append("Price trades below VWAP, showing intraday distribution pressure.")

    if rsi is not None:
        if 55 <= rsi <= 72:
            score += 10
            supporting.append(f"RSI(14) = {rsi} (bullish momentum)")
            reasons.append(f"RSI(14) at {rsi} reflects healthy bullish momentum without extreme overbought conditions.")
        elif rsi > 72:
            score -= 5
            supporting.append(f"RSI(14) = {rsi} (overbought)")
            reasons.append(f"RSI(14) at {rsi} is overbought; pullback risk should be managed with tight stop-loss.")
        elif 28 <= rsi <= 45:
            score -= 10
            supporting.append(f"RSI(14) = {rsi} (bearish momentum)")
            reasons.append(f"RSI(14) at {rsi} reflects bearish momentum.")
        elif rsi < 28:
            score += 5
            supporting.append(f"RSI(14) = {rsi} (oversold)")
            reasons.append(f"RSI(14) at {rsi} is oversold, suggesting potential mean-reversion bounce.")

    if macd_hist is not None:
        if macd_hist > 0:
            score += 8
            supporting.append(f"MACD Histogram +{macd_hist}")
        elif macd_hist < 0:
            score -= 8
            supporting.append(f"MACD Histogram {macd_hist}")

    score = max(10, min(95, score))

    if score >= 60:
        opportunity = "BULLISH"
        action = "BUY"
        strategy_type = "BULLISH"
        entry_low = _round(price * 0.996, 2)
        entry_high = _round(price * 1.002, 2)
        stop_loss = levels.get("support_1") or _round(price * 0.98, 2)
        if stop_loss >= price:
            stop_loss = _round(price * 0.98, 2)
        risk_dist = max(price - stop_loss, price * 0.01)
        target = _round(price + 2.0 * risk_dist, 2)
    elif score <= 40:
        opportunity = "BEARISH"
        action = "SELL"
        strategy_type = "BEARISH"
        entry_low = _round(price * 0.998, 2)
        entry_high = _round(price * 1.004, 2)
        stop_loss = levels.get("resistance_1") or _round(price * 1.02, 2)
        if stop_loss <= price:
            stop_loss = _round(price * 1.02, 2)
        risk_dist = max(stop_loss - price, price * 0.01)
        target = _round(max(0.05, price - 2.0 * risk_dist), 2)
    else:
        opportunity = "NEUTRAL"
        action = "HOLD"
        strategy_type = "NEUTRAL"
        entry_low = levels.get("support_1") or _round(price * 0.99, 2)
        entry_high = levels.get("resistance_1") or _round(price * 1.01, 2)
        stop_loss = _round(price * 0.985, 2)
        target = levels.get("resistance_1") or _round(price * 1.015, 2)

    vol_pct = analysis.get("volatility_pct") or 0.3
    if vol_pct >= 0.6:
        risk_level = "HIGH"
    elif vol_pct >= 0.25:
        risk_level = "MEDIUM"
    else:
        risk_level = "LOW"

    signal_strength = abs(score - 50) * 2  # 0 to 90 scale around neutral

    suggested_strategies = []
    if instrument.instrument_type in (Instrument.InstrumentType.FUT, Instrument.InstrumentType.INDEX, Instrument.InstrumentType.CE, Instrument.InstrumentType.PE):
        if opportunity == "BULLISH":
            suggested_strategies = ["Bull Call Spread", "Bull Put Spread", "Long Futures"]
        elif opportunity == "BEARISH":
            suggested_strategies = ["Bear Put Spread", "Bear Call Spread", "Short Futures"]
        else:
            suggested_strategies = ["Iron Condor", "Iron Butterfly", "Short Strangle"]

    return {
        "available": True,
        "opportunity": opportunity,
        "action": action,
        "strategy_type": strategy_type,
        "entry_zone": {"min": entry_low, "max": entry_high},
        "suggested_target": target,
        "suggested_stop_loss": stop_loss,
        "risk_level": risk_level,
        "signal_score": score,
        "signal_strength_pct": min(100, signal_strength + 20),
        "methodology": (
            "Composite technical signal score (10-95) derived deterministically from SMA-20, EMA-14, VWAP, "
            "RSI-14, and MACD histogram on recent candles. Represents technical alignment only—not a guaranteed probability of profit."
        ),
        "supporting_indicators": supporting,
        "reasons": reasons,
        "risk_considerations": [
            f"Bollinger range: {bb.get('lower')} – {bb.get('upper')}; watch for volatility expansion."
            if bb.get("lower") is not None
            else "Monitor intraday volatility and volume confirmation.",
            f"Key support: {levels.get('support_1')} | Key resistance: {levels.get('resistance_1')}.",
        ],
        "suggested_multi_leg_templates": suggested_strategies,
    }


def calculate_strategy_payoff(legs: list[dict[str, Any]], spot_price: float | None = None) -> dict[str, Any]:
    """
    Deterministic multi-leg payoff calculator at expiry.
    Each leg dict accepts:
      - side: 'BUY' | 'SELL'
      - instrument_type: 'EQ' | 'FUT' | 'CE' | 'PE'
      - strike: float (for CE/PE)
      - premium: float (entry price / premium)
      - lots: int (default 1)
      - lot_size: int (default 1)
    """
    if not legs:
        return {"available": False, "reason": "Add at least one leg to calculate payoff."}

    strikes = [_to_float(l.get("strike")) for l in legs if _to_float(l.get("strike")) > 0]
    prices = [_to_float(l.get("premium")) for l in legs if _to_float(l.get("premium")) > 0]
    anchor = spot_price if (spot_price and spot_price > 0) else (sum(strikes) / len(strikes) if strikes else (sum(prices) / len(prices) if prices else 1000.0))

    low_spot = max(0.05, anchor * 0.85)
    high_spot = anchor * 1.15
    steps = 41
    step_size = (high_spot - low_spot) / (steps - 1)

    net_premium = 0.0
    for leg in legs:
        side = str(leg.get("side", "BUY")).upper()
        prem = _to_float(leg.get("premium"))
        inst_type = str(leg.get("instrument_type", "CE")).upper()
        qty = (
            max(1, int(_to_float(leg.get("quantity") or leg.get("units") or leg.get("lots"), 1)))
            if inst_type == "EQ"
            else max(1, int(_to_float(leg.get("lots"), 1))) * max(1, int(_to_float(leg.get("lot_size"), 1)))
        )
        if inst_type in ("CE", "PE"):
            net_premium += (-prem * qty) if side == "BUY" else (prem * qty)

    curve: list[dict[str, float]] = []
    for i in range(steps):
        s = low_spot + i * step_size
        pnl = 0.0
        for leg in legs:
            side = str(leg.get("side", "BUY")).upper()
            sign = 1.0 if side == "BUY" else -1.0
            inst_type = str(leg.get("instrument_type", "CE")).upper()
            prem = _to_float(leg.get("premium"))
            strike = _to_float(leg.get("strike")) or anchor
            qty = (
                max(1, int(_to_float(leg.get("quantity") or leg.get("units") or leg.get("lots"), 1)))
                if inst_type == "EQ"
                else max(1, int(_to_float(leg.get("lots"), 1))) * max(1, int(_to_float(leg.get("lot_size"), 1)))
            )

            if inst_type == "CE":
                intrinsic = max(0.0, s - strike)
                pnl += sign * (intrinsic - prem) * qty
            elif inst_type == "PE":
                intrinsic = max(0.0, strike - s)
                pnl += sign * (intrinsic - prem) * qty
            else:
                # EQ or FUT linear payoff relative to entry price
                entry = prem if prem > 0 else anchor
                pnl += sign * (s - entry) * qty
        curve.append({"spot": _round(s, 2), "pnl": _round(pnl, 2)})

    pnls = [pt["pnl"] for pt in curve]
    max_profit = max(pnls)
    max_loss = min(pnls)

    # Detect zero-crossing breakevens
    breakevens: list[float] = []
    for p1, p2 in zip(curve[:-1], curve[1:]):
        y1, y2 = p1["pnl"], p2["pnl"]
        if y1 == 0:
            breakevens.append(p1["spot"])
        elif (y1 < 0 < y2) or (y1 > 0 > y2):
            ratio = abs(y1) / (abs(y1) + abs(y2))
            be = p1["spot"] + ratio * (p2["spot"] - p1["spot"])
            breakevens.append(_round(be, 2))

    risk_reward = None
    if max_loss < 0 and max_profit > 0:
        risk_reward = f"1 : {_round(max_profit / abs(max_loss), 2)}"

    return {
        "available": True,
        "anchor_spot": _round(anchor, 2),
        "net_premium": _round(net_premium, 2),
        "max_profit": _round(max_profit, 2),
        "max_loss": _round(max_loss, 2),
        "breakevens": sorted(set(breakevens)),
        "risk_reward": risk_reward,
        "payoff_curve": curve,
        "greeks_note": "Option Greeks require live IV/rate feed and are omitted when unavailable.",
    }


def generate_ai_research_summary(
    *,
    analysis_payload: dict[str, Any],
    suggestions: dict[str, Any],
    strategy_payoff: dict[str, Any] | None = None,
    question: str = "",
) -> dict[str, Any]:
    """
    Structured AI Research Assistant that strictly separates actual market data,
    calculated technical metrics, and AI-generated interpretation.
    """
    inst = analysis_payload["instrument"]
    md = analysis_payload["market_data"]
    an = analysis_payload["analysis"]

    symbol = inst["trading_symbol"]
    company = inst["company_name"]
    price = md.get("last_price")
    trend = an.get("trend")
    rsi = an.get("rsi_14")
    vwap = an.get("vwap")
    levels = an.get("support_resistance") or {}

    bull_case = (
        f"Bullish scenario for {symbol}: sustained trade above VWAP ({vwap}) and resistance "
        f"({levels.get('resistance_1')}) could extend upside momentum toward {suggestions.get('suggested_target')}."
    )
    bear_case = (
        f"Bearish scenario for {symbol}: breakdown below support ({levels.get('support_1')}) "
        f"would invalidate upside setups and expose downside risk."
    )

    strategy_commentary = None
    if strategy_payoff and strategy_payoff.get("available"):
        strategy_commentary = (
            f"Combined multi-leg profile shows Net Premium {strategy_payoff.get('net_premium')}, "
            f"Max Profit {strategy_payoff.get('max_profit')}, Max Loss {strategy_payoff.get('max_loss')}, "
            f"and Breakevens {strategy_payoff.get('breakevens') or 'None in range'}."
        )

    qa_response = None
    if question.strip():
        qa_response = (
            f"Regarding '{question.strip()}': {symbol} ({company}) is currently trading at {price} "
            f"with {trend} trend and RSI(14) at {rsi}. Technical signal alignment is "
            f"{suggestions.get('opportunity')} (score {suggestions.get('signal_score')}/100)."
        )

    return {
        "actual_market_data": {
            "symbol": symbol,
            "exchange": inst["exchange_code"],
            "last_price": price,
            "volume": md.get("volume"),
            "provider": md.get("provider"),
            "timestamp": md.get("timestamp"),
        },
        "calculated_technicals": {
            "trend": trend,
            "momentum": an.get("momentum"),
            "rsi_14": rsi,
            "vwap": vwap,
            "sma_20": an.get("sma_20"),
            "ema_14": an.get("ema_14"),
            "support_1": levels.get("support_1"),
            "resistance_1": levels.get("resistance_1"),
        },
        "ai_interpretation": {
            "summary": (
                f"{company} ({symbol}) exhibits a {trend} technical structure around {price}. "
                f"The engine highlights a {suggestions.get('opportunity')} ({suggestions.get('action')}) bias "
                f"with {suggestions.get('risk_level')} volatility risk."
            ),
            "bullish_scenario": bull_case,
            "bearish_scenario": bear_case,
            "suggestion_rationale": suggestions.get("reasons", []),
            "strategy_risk_commentary": strategy_commentary,
            "answer": qa_response,
            "disclaimer": "AI interpretation is advisory only and never auto-publishes or overrides analyst decisions.",
        },
    }
