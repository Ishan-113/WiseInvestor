"""Versioned multi-timeframe historical cache and parity-preserving feature builder for V55 Hybrid.

Uses Kite's native higher-timeframe intervals (`day`, `60minute`, `15minute`) for
historical indicators while keeping today's live 1-minute / 5-minute opening bars,
strategy thresholds, and strict_eligible_<day>.json untouched.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

from ..v55 import paper, rules
from . import features
from .sessions import expected_bars


MTF_SCHEMA_VERSION = 1
MTF_MANIFEST_LABEL = "MULTITIMEFRAME_V55_HYBRID"


def mtf_cache_root() -> Path:
    return features.cache_root() / "mtf_v1"


def _expected_60m_count(token: int, session_day: dt.date) -> int:
    eb = expected_bars(token, session_day)
    return (max(eb) // 12) + 1 if eb else 0


def _expected_15m_count(token: int, session_day: dt.date) -> int:
    return len(_expected_15m_slots(token, session_day))


def _expected_15m_slots(token, session_day):
    grid = expected_bars(token, session_day)
    return {k // 3 for k in range(0, 75, 3) if all(i in grid for i in range(k, k + 3))}


def is_regular_session(token: int, session_day: dt.date) -> bool:
    eb = expected_bars(token, session_day)
    return len(eb) >= 60 and all(i in eb for i in range(3))


def save_mtf_symbol_cache(
    token: int,
    symbol: str,
    listing_date: dt.date,
    daily_ohlcv: dict[dt.date, list[float]],
    hourly_ohlcv: dict[dt.date, dict[int, list[float]]],
    m15_closes: dict[dt.date, dict[int, float]],
    *,
    source: str = "kite_mtf_v1",
) -> Path:
    root = mtf_cache_root()
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": MTF_SCHEMA_VERSION,
        "source": source,
        "token": int(token),
        "symbol": symbol,
        "listing_date": listing_date.isoformat(),
        "updated_at": paper.now().isoformat(),
        "daily_ohlcv": {d.isoformat(): v for d, v in sorted(daily_ohlcv.items())},
        "hourly_ohlcv": {
            d.isoformat(): {str(idx): bar for idx, bar in sorted(bars.items())}
            for d, bars in sorted(hourly_ohlcv.items())
        },
        "m15_closes": {
            d.isoformat(): {str(idx): float(c) for idx, c in sorted(closes.items())}
            for d, closes in sorted(m15_closes.items())
        },
    }
    target = root / f"{int(token)}.json"
    features._atomic_write_json(target, payload)
    return target


def load_mtf_symbol_cache(token: int) -> dict | None:
    path = mtf_cache_root() / f"{int(token)}.json"
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=features._unique_keys)
        if (not isinstance(raw, dict) or raw.get("schema_version") != MTF_SCHEMA_VERSION
                or type(raw.get("token")) is not int or raw["token"] != token):
            return None
        listing_date = dt.date.fromisoformat(raw["listing_date"])
        daily_ohlcv = {dt.date.fromisoformat(k): v for k, v in raw["daily_ohlcv"].items()}
        hourly_ohlcv = {
            dt.date.fromisoformat(d): {int(idx): bar for idx, bar in bars.items()}
            for d, bars in raw["hourly_ohlcv"].items()
        }
        m15_closes = {
            dt.date.fromisoformat(d): {int(idx): c for idx, c in closes.items()}
            for d, closes in raw["m15_closes"].items()
        }
    except (AttributeError, OSError, KeyError, TypeError, ValueError):
        return None
    return {
        "schema_version": raw["schema_version"],
        "source": raw.get("source"),
        "token": int(token),
        "symbol": raw.get("symbol"),
        "listing_date": listing_date,
        "daily_ohlcv": daily_ohlcv,
        "hourly_ohlcv": hourly_ohlcv,
        "m15_closes": m15_closes,
    }


def validate_mtf_history(
    token: int,
    day: dt.date,
    daily_ohlcv: dict[dt.date, list[float]],
    hourly_ohlcv: dict[dt.date, dict[int, list[float]]],
    m15_closes: dict[dt.date, dict[int, float]],
    expected_sessions,
    listing_date: dt.date | None,
) -> tuple[bool, str]:
    """Validate native MTF inputs with the same requirements as derived inputs."""
    closes = {d: bar[3] for d, bar in daily_ohlcv.items() if features._valid_bar(bar)}
    _, reason = _history_gaps(token, day, closes, hourly_ohlcv, m15_closes, expected_sessions, listing_date)
    return reason == "eligible", reason


def _positive(close):
    return type(close) in (int, float) and math.isfinite(close) and close > 0


def _history_gaps(token, day, daily_closes, hourly_ohlcv, m15_closes, expected_sessions, listing_date):
    """Return exact missing dates/slots and the primary deterministic classification."""
    gaps = {"day": {}, "60minute": {}, "15minute": {}}
    if type(listing_date) is not dt.date:
        return gaps, "missing_listing"
    if listing_date >= day:
        return gaps, "ineligible"
    if expected_sessions is None:
        return gaps, "missing_calendar"
    sessions = {d for d in expected_sessions if listing_date <= d < day}
    if not sessions or (day - max(sessions)).days > 7:
        return gaps, "missing_calendar"
    if len(sessions) < 200:
        return gaps, "ineligible"

    cutoff_365, cutoff_85 = day - dt.timedelta(days=365), day - dt.timedelta(days=85)
    observed_daily = {d for d in sessions if _positive(daily_closes.get(d))}
    for d in sorted(sessions):
        if d >= cutoff_365 and d not in observed_daily:
            gaps["day"][d] = {0}
        if d >= cutoff_365 and is_regular_session(token, d):
            expected = set(range(_expected_60m_count(token, d)))
            bars = hourly_ohlcv.get(d, {})
            valid = {idx for idx, bar in bars.items() if features._valid_bar(bar)}
            if expected - valid:
                gaps["60minute"][d] = expected - valid
            if bars.keys() - expected:
                return gaps, "invalid_60m_grid"
        if d >= cutoff_85:
            expected = _expected_15m_slots(token, d)
            closes = m15_closes.get(d, {})
            valid = {idx for idx, close in closes.items() if _positive(close)}
            if expected - valid:
                gaps["15minute"][d] = expected - valid
            if closes.keys() - expected:
                return gaps, "invalid_15m_grid"
    if len(observed_daily) < 200:
        older = sorted((sessions - observed_daily) - gaps["day"].keys(), reverse=True)
        needed = max(0, 200 - len(observed_daily) - len(gaps["day"]))
        gaps["day"].update({d: {0} for d in older[:needed]})
        return gaps, "missing_daily_seed"
    if gaps["day"]:
        return gaps, "missing_daily_365d"
    if gaps["60minute"]:
        return gaps, "missing_60m_365d"
    if gaps["15minute"]:
        return gaps, "missing_15m_85d"
    return gaps, "eligible"


def _read_history(token, symbol, day, listing_date, expected_sessions):
    """Read once; retain only dated sessions and exact higher-timeframe observations."""
    empty = {"daily_closes": {}, "hourly_ohlcv": {}, "m15_closes": {}}
    if type(listing_date) is not dt.date or listing_date >= day or expected_sessions is None:
        return empty
    sessions = {d for d in expected_sessions if listing_date <= d < day}
    if len(sessions) < 200:
        return empty
    native = load_mtf_symbol_cache(token)
    if native is not None and (native["symbol"], native["listing_date"]) != (symbol, listing_date):
        raise ValueError("MTF cache identity does not match the listing")
    daily, five = features.listed_history(token, listing_date)
    daily = {d: c for d, c in daily.items() if d in sessions and _positive(c)}
    hourly, quarter = {}, {}
    for d in sorted(sessions):
        if d < day - dt.timedelta(days=365):
            continue
        raw = five.get(d, {})
        grid = expected_bars(token, d)
        valid = {i for i, bar in raw.items() if i in grid and features._valid_bar(bar)}
        if is_regular_session(token, d):
            derived = {}
            for start in range(0, grid.stop, 12):
                indices = range(start, min(start + 12, grid.stop))
                if valid.issuperset(indices):
                    derived[start // 12] = rules.bar([raw[i] for i in indices])
            observed = (native or {}).get("hourly_ohlcv", {}).get(d, {})
            hourly[d] = {**derived, **observed}
        if d >= day - dt.timedelta(days=85):
            derived = {
                slot: raw[slot * 3 + 2][3]
                for slot in _expected_15m_slots(token, d)
                if valid.issuperset(range(slot * 3, slot * 3 + 3))
            }
            observed = (native or {}).get("m15_closes", {}).get(d, {})
            quarter[d] = {**derived, **observed}
    if native:
        for d, bar in native["daily_ohlcv"].items():
            if d in sessions and features._valid_bar(bar):
                daily[d] = bar[3]
    return {"daily_closes": daily, "hourly_ohlcv": hourly, "m15_closes": quarter}


def load_validated_mtf_history(token, symbol, day, listing_date, expected_sessions):
    """Build a verified view from the local native cache and complete 5m groups, with no provider reads."""
    try:
        history = _read_history(token, symbol, day, listing_date, expected_sessions)
    except ValueError:
        return None, "mtf_cache_identity"
    _, reason = _history_gaps(token, day, history["daily_closes"], history["hourly_ohlcv"],
                              history["m15_closes"], expected_sessions, listing_date)
    return (history if reason == "eligible" else None), reason


def _rolling_mtf(day, daily_closes, hourly_ohlcv, m15_closes, token):
    """Match the pinned 5m-based Long/Hybrid 85-day feature input geometry."""
    ds, hs, cl, ema9_closes = [], [], [], []
    for d in sorted(set(daily_closes) | hourly_ohlcv.keys()):
        if not day - dt.timedelta(days=85) <= d < day:
            continue
        hb = hourly_ohlcv.get(d, {})
        m15 = [v for _, v in sorted(m15_closes.get(d, {}).items())]
        ema9_closes.extend(m15)
        regular = is_regular_session(token, d) if token is not None else len(hb) >= 6
        if not regular:
            ds, hs, cl = [], [], []
            continue
        hourly = [bar for _, bar in sorted(hb.items())]
        expected_hourly = _expected_60m_count(token, d) if token is not None else len(hourly)
        expected_m15 = _expected_15m_count(token, d) if token is not None else len(m15)
        if expected_hourly not in (6, 7) or len(hourly) != expected_hourly or expected_m15 not in (24, 25) or len(m15) != expected_m15:
            raise ValueError("Incomplete regular-session MTF inputs")
        ds.append(rules.bar(hourly))
        hs.extend(hourly)
        if len(hourly) == 6:
            last_c = hourly[-1][3]
            # Match the original rolling geometry for the verified 72-slot auction session.
            hs.append((last_c, last_c, last_c, last_c, 0))
        cl.extend(m15)
        if len(m15) == 24:
            cl.append(m15[-1])
    return ds, hs, cl, ema9_closes


def build_mtf_original_snapshot(symbol, day, prev_close, opening, completed, *, token, history):
    """Evaluate the unchanged V55 Long-priority screen on validated MTF geometry."""
    if set(opening) != set(range(15)):
        raise ValueError("Incomplete original opening bars")
    ds, hs, cl, _ = _rolling_mtf(day, token=token, **history)
    opening5 = [rules.bar([opening[k] for k in range(i, i + 5)]) for i in (0, 5, 10)]
    info = rules.screen(symbol, (day - dt.date(1970, 1, 1)).days, opening5, hs, ds, cl, prev_close)
    return dict(zip("d base repeat h m t hist gain ma body wick vol".split(), info[0]),
                d=day.isoformat(), s=symbol, bars=dict(completed)) if info else None


def build_validated_mtf_fallback_snapshot(symbol, day, prev_close, opening, completed, *, token, history):
    """Build the original fallback snapshot with validated genuine daily close inputs."""
    return build_mtf_fallback_snapshot(
        symbol, day, prev_close, opening, {}, history["hourly_ohlcv"], history["m15_closes"],
        completed, token=token, daily_closes=history["daily_closes"],
    )


def _ema200_from_series(values: list[float]) -> float | None:
    if len(values) < 200:
        return None
    ema = sum(values[:200]) / 200.0
    for val in values[200:]:
        ema += (val - ema) * 2.0 / 201.0
    return ema


def build_mtf_fallback_snapshot(
    symbol: str,
    day: dt.date,
    prev_close: float,
    opening_1m_bars: dict[int, list[float]],
    daily_ohlcv: dict[dt.date, list[float]],
    hourly_ohlcv: dict[dt.date, dict[int, list[float]]],
    m15_closes: dict[dt.date, dict[int, float]],
    completed_1m_bars: dict[int, list[float]],
    *,
    token: int | None = None,
    daily_closes: dict[dt.date, float] | None = None,
) -> dict | None:
    """Build exact Hybrid fallback snapshot from validated multi-timeframe inputs."""
    if not isinstance(opening_1m_bars, dict) or set(opening_1m_bars) != set(range(15)):
        raise ValueError("Missing complete 15-minute opening bars")
    if not isinstance(prev_close, (int, float)) or not math.isfinite(prev_close) or prev_close <= 0:
        raise ValueError("Invalid previous close")

    open_list = [opening_1m_bars[i] for i in range(15)]
    o, h, l, c, vol = rules.bar(open_list)
    if not (h > l > 0 and c > 0 and vol > 0):
        raise ValueError("Invalid opening bar")
    m = (h + l) / 2.0
    gain = c / prev_close - 1.0
    rng = h - l
    body = (c - o) / rng
    wick = (h - c) / rng
    if not (c > 100 and vol > 100000 and 0.04 - 1e-9 <= gain <= 0.10 + 1e-9 and body > 0 and c > m):
        return None

    cutoff_180 = day - dt.timedelta(days=180)
    cutoff_365 = day - dt.timedelta(days=365)

    if daily_closes is None:
        daily_closes = {d: bar[3] for d, bar in daily_ohlcv.items()}
    ds, hs, cl, all_15m_85 = _rolling_mtf(day, daily_closes, hourly_ohlcv, m15_closes, token)
    if len(hs) < 35 or len(cl) < 9:
        raise ValueError("Insufficient prior Hybrid history")

    five_bars = [rules.bar(open_list[i : i + 5]) for i in range(0, 15, 5)]
    vwap_num = sum(((b[1] + b[2] + b[3]) / 3.0) * b[4] for b in five_bars)
    vwap_den = sum(b[4] for b in five_bars)
    vwap = vwap_num / vwap_den if vwap_den > 0 else c
    ma20 = sum(([x[3] for x in hs[-19:]] + [c])) / 20.0
    strength = int(c >= vwap - 1e-9 and c >= ma20 - 1e-9)

    ema200 = features.daily_ema200(daily_closes, before_day=day)

    c1h, c4h = [], []
    for d in sorted(hourly_ohlcv):
        if not (cutoff_365 <= d < day):
            continue
        reg = is_regular_session(token, d) if token is not None else (len(hourly_ohlcv[d]) >= 6)
        if not reg:
            continue
        hb = hourly_ohlcv[d]
        for idx in sorted(hb):
            c1h.append(hb[idx][3])
        if 3 in hb:
            c4h.append(hb[3][3])
        last_idx = max(hb)
        if last_idx >= 4:
            c4h.append(hb[last_idx][3])
    ema4, ema1 = _ema200_from_series(c4h), _ema200_from_series(c1h)

    daily_180 = [
        rules.bar([bar for _, bar in sorted(hourly_ohlcv[d].items())])
        for d in sorted(hourly_ohlcv)
        if cutoff_180 <= d < day and
        (is_regular_session(token, d) if token is not None else len(hourly_ohlcv[d]) >= 6)
    ]
    zones = features.rejection_zones(daily_180, [(3, ema200), (2, ema4), (1, ema1)])
    major = []
    for strict in (True, False):
        choices = [z for z in zones if z[0] > h and (not strict or z[3] > 0)]
        if choices:
            near = min(z[0] for z in choices)
            major.append(list(min((z for z in choices if z[0] <= near * 1.0125), key=lambda z: (-z[3], -z[2], z[0]))))
        else:
            major.append(None)

    levels = rules.piv(hs[-140:]) + rules.piv(ds[-40:])
    lows = [x[2] for x in ds[-40:]]
    levels += [x for i, x in enumerate(lows) if 2 <= i < len(lows) - 2 and x == min(lows[i - 2 : i + 3]) and x > prev_close]
    pivot = min((x for x in levels if x > h), default=0.0)

    if len(all_15m_85) < 9:
        raise ValueError("Insufficient EMA9 history")
    ema9 = sum(all_15m_85[:9]) / 9
    for price in all_15m_85[9:] + [c]:
        ema9 += (price - ema9) * 0.2
    base = max(x[1] for x in hs[-35:-4]) >= 1.03 * prev_close and max(x[1] for x in hs[-4:]) <= 1.05 * min(x[2] for x in hs[-4:])
    ma199 = int(len(cl) >= 199 and c > sum(cl[-199:]) / 199.0)

    return {
        "s": symbol,
        "d": day.isoformat(),
        "h": h,
        "l": l,
        "m": m,
        "c": c,
        "gain": gain,
        "vol": vol,
        "body": body,
        "wick": wick,
        "strength": strength,
        "base": int(base),
        "repeat": int(sum(abs(p - pivot) <= 0.005 * pivot for p in levels) >= 2),
        "ma": ma199,
        "major": major,
        "pivot": pivot,
        "bars": dict(completed_1m_bars),
        "hist": cl[-19:] + [c],
        "ema9": ema9,
    }


def write_mtf_manifest(
    day: dt.date,
    total_mapped: int,
    validated_symbols: dict[str, int],
    *,
    disagreements: dict[str, str] | None = None,
    root: Path | None = None,
) -> Path:
    """Write a separate MTF candidate manifest without modifying strict_eligible_<day>.json."""
    target = (root or features.cache_root()) / f"mtf_eligible_{day.isoformat()}.json"
    payload = {
        "manifest_label": MTF_MANIFEST_LABEL,
        "schema_version": MTF_SCHEMA_VERSION,
        "validated_as_of": day.isoformat(),
        "total_mapped_universe": int(total_mapped),
        "mtf_validated_count": len(validated_symbols),
        "validated_symbols": {s: int(validated_symbols[s]) for s in sorted(validated_symbols)},
        "strict_disagreements": dict(disagreements or {}),
    }
    features._atomic_write_json(target, payload)
    return target
