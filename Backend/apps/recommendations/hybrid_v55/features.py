"""Kite-backed historical feature loader, incremental cache and parity builder for V55 Hybrid."""
from __future__ import annotations

import collections
import csv
import datetime as dt
import io
import json
import math
import os
import tempfile
from pathlib import Path

import requests

from ..v55 import paper, rules


def cache_root() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WiseInvestor" / "HybridCache"


def _atomic_write_json(target: Path, payload: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as fp:
        tmp = Path(fp.name)
    try:
        tmp.write_text(json.dumps(payload, allow_nan=False), encoding="utf8")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


def _unique_keys(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate cache key")
    return data


def history_features(hist: dict[dt.date, dict[int, list[float]]], day: dt.date):
    """Build 85-calendar-day daily, hourly and 15m-close history strictly prior to `day`."""
    ds, hs, cl = [], [], []
    cutoff = day - dt.timedelta(days=85)
    for session_day, current in sorted(hist.items()):
        if session_day >= day or session_day < cutoff:
            continue
        if len(current) < 60 or not all(i in current for i in range(3)):
            ds, hs, cl = [], [], []
            continue
        bars_75 = []
        for k in range(75):
            bars_75.append(current[k] if k in current else [bars_75[-1][3]] * 4 + [0])
        ds.append(rules.bar(bars_75))
        hs.extend(rules.bar(bars_75[k : k + 12]) for k in range(0, 75, 12))
        cl.extend(bars_75[k][3] for k in range(2, 75, 3))
    return ds, hs, cl


def daily_ema200(refs: dict[dt.date, float], before_day: dt.date | None = None) -> float | None:
    """200-close SMA seed + alpha=2/201 EMA across sorted daily closes."""
    seed = []
    ema = None
    for d, close in sorted(refs.items()):
        if before_day is not None and d >= before_day:
            continue
        if not isinstance(close, (int, float)) or not math.isfinite(close) or close <= 0:
            continue
        if ema is None:
            seed.append(float(close))
            if len(seed) == 200:
                ema = sum(seed) / 200.0
        else:
            ema += (float(close) - ema) * 2.0 / 201.0
    return ema


def intraday_emas(hist: dict[dt.date, dict[int, list[float]]], day: dt.date) -> tuple[float | None, float | None]:
    """NSE trading-day aligned 4H (48-bar) and 1H (12-bar) EMAs from completed prior 365d sessions."""
    samples = {12: [], 48: []}
    cutoff = day - dt.timedelta(days=365)
    for session_day, bars in sorted(hist.items()):
        if not (cutoff <= session_day < day) or len(bars) < 60 or not all(i in bars for i in range(3)):
            continue
        for step in (12, 48):
            for k in range(0, 75, step):
                closes = [bars[j][3] for j in range(k, min(k + step, 75)) if j in bars]
                if closes:
                    samples[step].append(closes[-1])
    result = {}
    for step, closes in samples.items():
        if len(closes) < 200:
            result[step] = None
            continue
        ema = sum(closes[:200]) / 200.0
        for close in closes[200:]:
            ema += (close - ema) * 2.0 / 201.0
        result[step] = ema
    return result[48], result[12]


def rejection_zones(ds: list[tuple], emas: list[tuple[int, float | None]]) -> list[tuple[float, float, int, int]]:
    """Completed bearish swing-reaction zones with 1.25% clustering and 5-session episode separation."""
    events = []
    for i in range(1, len(ds) - 5):
        o, h, l, c, _v = ds[i]
        if h < max(ds[i - 1][1], ds[i + 1][1]) * 0.99:
            continue
        after = min(b[3] for b in ds[i + 1 : i + 6])
        for p in {h, max(o, c)}:
            if after <= p * 0.98:
                events.append((i, p))
    result = []
    for _, anchor in events:
        matches = collections.defaultdict(list)
        for i, p in events:
            if abs(p / anchor - 1.0) <= 0.0125:
                matches[i].append(p)
        independent = []
        for i in sorted(matches):
            if not independent or i - independent[-1][0] >= 5:
                independent.append((i, min(matches[i], key=lambda p: abs(p - anchor))))
        if len(independent) < 2:
            continue
        prices = sorted(x[1] for x in independent)
        mid = len(prices) // 2
        center = prices[mid] if len(prices) % 2 else (prices[mid - 1] + prices[mid]) / 2.0
        alignment = max(
            (rank for rank, val in emas if val is not None and abs(val / center - 1.0) <= 0.0125),
            default=0,
        )
        result.append((center, center, len(independent), alignment))
    return result


def _load_symbol_cache(token: int) -> tuple[dict[dt.date, float], dict[dt.date, dict[int, list[float]]]]:
    p = cache_root() / f"{int(token)}.json"
    if not p.exists():
        return {}, {}
    try:
        raw = json.loads(p.read_text(encoding="utf8"), object_pairs_hook=_unique_keys)
        if not isinstance(raw, dict) or type(raw.get("token")) is not int or raw["token"] != int(token):
            return {}, {}
        if any(dt.date.fromisoformat(k).isoformat() != k for k in (*raw.get("daily", {}), *raw.get("hist5m", {}))):
            return {}, {}
        if any(type(v) not in (int, float) for v in raw.get("daily", {}).values()):
            return {}, {}
        if any(str(int(k)) != k or not isinstance(v, list) for bars in raw.get("hist5m", {}).values() for k, v in bars.items()):
            return {}, {}
        daily = {dt.date.fromisoformat(k): float(v) for k, v in raw.get("daily", {}).items()}
        hist5m = {
            dt.date.fromisoformat(d): {int(k): list(v) for k, v in bars.items()}
            for d, bars in raw.get("hist5m", {}).items()
        }
        return daily, hist5m
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return {}, {}


def _save_symbol_cache(token: int, daily: dict[dt.date, float], hist5m: dict[dt.date, dict[int, list[float]]]) -> None:
    p = cache_root() / f"{int(token)}.json"
    payload = {
        "token": int(token),
        "daily": {d.isoformat(): v for d, v in sorted(daily.items())},
        "hist5m": {d.isoformat(): {str(k): v for k, v in sorted(bars.items())} for d, bars in sorted(hist5m.items())},
    }
    _atomic_write_json(p, payload)


def _chunks(start, end, span):
    while start <= end:
        last = min(end, start + dt.timedelta(days=span))
        yield start, last
        start = last + dt.timedelta(days=1)


def _candles(read, path, start, end):
    data = read(path, **{"from": start, "to": end})
    if not isinstance(data, dict) or not isinstance(data.get("candles"), list):
        raise ValueError("Malformed historical response")
    for row in data["candles"]:
        if not isinstance(row, list) or len(row) not in (6, 7) or not isinstance(row[0], str):
            raise ValueError("Malformed historical row")
        yield row


def _completed_history(day):
    clock = paper.now().astimezone(paper.IST)
    return day <= clock.date() or (
        day == clock.date() + dt.timedelta(days=1) and clock.time() >= dt.time(15, 30)
    )


def fetch_symbol_history(
    read,
    token: int,
    day: dt.date,
    *,
    use_cache: bool = True,
    recovery=None,
    daily_start: dt.date = dt.date(2015, 1, 1),
) -> tuple[dict[dt.date, float], dict[dt.date, dict[int, list[float]]]]:
    """Fetch or incrementally update daily closes (from listing) and 365d 5m history strictly < `day`."""
    if not _completed_history(day):
        raise ValueError("Prior session not complete")
    daily, hist5m = _load_symbol_cache(token) if use_cache else ({}, {})
    prev_day = day - dt.timedelta(days=1)

    from .sessions import expected_bars

    cutoff_5m = day - dt.timedelta(days=365)
    updated = False
    if recovery is not None:
        # One request per affected interval/day, never a cold scan backfill.
        days, slots = recovery
        daily_ranges = [(d, d) for d in days]
        minute_ranges = [(d, d) for d in slots]
    else:
        start = max((d for d in daily if d < day), default=daily_start - dt.timedelta(days=1))
        daily_ranges = _chunks(start + dt.timedelta(days=1), prev_day, 1500)
        window = [d for d in hist5m if cutoff_5m <= d < day]
        first = cutoff_5m
        if window and min(window) <= cutoff_5m + dt.timedelta(days=10):
            first = max(window) + dt.timedelta(days=1)
        minute_ranges = _chunks(first, prev_day, 59)

    for d_cursor, d_end in daily_ranges:
        candles = _candles(read, f"instruments/historical/{int(token)}/day",
                           f"{d_cursor} 00:00:00", f"{d_end} 23:59:59")
        previous = None
        for row in candles:
            stamp = dt.datetime.fromisoformat(row[0])
            if stamp.utcoffset() is None:
                raise ValueError("Daily timestamp must include timezone")
            local = stamp.astimezone(paper.IST)
            cd = local.date()
            if (local.time() != dt.time() or not d_cursor <= cd <= d_end or
                    (previous and cd <= previous) or not _valid_bar(row[1:6])):
                raise ValueError("Invalid or out-of-order daily candle")
            previous = cd
            daily[cd] = float(row[4])
            updated = True

    for m_cursor, m_end in minute_ranges:
        candles = _candles(read, f"instruments/historical/{int(token)}/5minute",
                           f"{m_cursor} 09:15:00", f"{m_end} 15:29:59")
        previous_stamp = None
        for row in candles:
            t = dt.datetime.fromisoformat(row[0])
            if t.utcoffset() is None:
                raise ValueError("Historical candle timestamp must include timezone")
            t = t.astimezone(paper.IST)
            k = paper.offset(t)
            if t.second or t.microsecond or not 0 <= k < 375 or k % 5 or (previous_stamp and t <= previous_stamp):
                raise ValueError("Historical candles must be chronological and aligned to five minutes")
            previous_stamp = t
            if not m_cursor <= t.date() <= m_end:
                raise ValueError("Candle outside requested chunk")
            bar = row[1:6]
            if not _valid_bar(bar):
                raise ValueError("Invalid historical OHLCV")
            if recovery is not None:
                if k // 5 not in expected_bars(token, t.date()):
                    raise ValueError("Outside expected session")
                if k // 5 not in slots[t.date()]:
                    continue
            hist5m.setdefault(t.date(), {})[k // 5] = bar
            updated = True

    if use_cache and updated:
        _save_symbol_cache(token, daily, hist5m)

    return (
        {d: v for d, v in daily.items() if d < day},
        {d: b for d, b in hist5m.items() if cutoff_5m <= d < day},
    )


def _valid_bar(bar):
    if not isinstance(bar, (list, tuple)) or len(bar) != 5 or any(type(v) not in (int, float) or not math.isfinite(v) for v in bar):
        return False
    o, h, l, c, volume = bar
    return 0 < l <= min(o, c) <= max(o, c) <= h and volume >= 0


def validate_symbol_cache(token: int, day: dt.date | None = None, *, expected_sessions=None, listing_date=None) -> bool:
    """Require a verified, complete session calendar from the EMA seed start through day-1.

    listing_date may exclude pre-listing sessions. Without a calendar, missing daily
    and intraday sessions could be absent together, so completeness is unknown.
    """
    return _valid_history(token, day or paper.now().date(), *_load_symbol_cache(token), expected_sessions, listing_date)


def _valid_history(token, day, daily, hist5m, expected_sessions, listing_date):
    from .sessions import expected_bars

    if not _completed_history(day):
        return False
    closes = {d: v for d, v in daily.items() if d < day and (listing_date is None or d >= listing_date)}
    if len(closes) < 200 or not hist5m or expected_sessions is None:
        return False
    if any(not math.isfinite(v) or v <= 0 for v in closes.values()):
        return False
    if listing_date is not None and listing_date >= day:
        return False
    sessions = {d for d in expected_sessions if d < day and (listing_date is None or d >= listing_date)}
    if not sessions or (day - max(sessions)).days > 7:
        return False
    cutoff = day - dt.timedelta(days=365)
    if listing_date is None and min(closes) > cutoff + dt.timedelta(days=10):
        return False
    required = {d for d in sessions if d >= cutoff}
    if not required or not required <= closes.keys() or {d for d in hist5m if cutoff <= d < day} != required:
        return False
    if dt.date(2027, 10, 29) in required:
        return False
    for d in required:
        bars = hist5m[d]
        if set(bars) != set(expected_bars(token, d)):
            return False
        if any(not _valid_bar(bar) for bar in bars.values()):
            return False
    return True


def reconcile_nse_eq_universe(read, *, as_of: dt.date | None = None) -> dict:
    """Intersect Kite NSE EQ instruments with official NSE EQUITY_L.csv; fail closed if unavailable."""
    if as_of is not None and type(as_of) is not dt.date:
        raise ValueError("Universe as-of date must be a date")
    raw_kite = read("instruments/NSE")
    kite_eq = {}
    for row in csv.DictReader(io.StringIO(raw_kite)):
        symbol = row.get("tradingsymbol", "").strip()
        if row.get("segment") == "NSE" and row.get("instrument_type") == "EQ" and symbol:
            token = int(row["instrument_token"])
            if token <= 0 or symbol in kite_eq:
                raise ValueError("Invalid or duplicate Kite equity")
            kite_eq[symbol] = token
    response = requests.get(
        "https://archives.nseindia.com/content/equities/EQUITY_L.csv",
        timeout=15,
        allow_redirects=False,
    )
    response.raise_for_status()
    if response.status_code != 200:
        raise RuntimeError("Official NSE EQUITY_L.csv unavailable")
    nse_eq = {}
    for row in csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")), skipinitialspace=True):
        symbol = row.get("SYMBOL", "").strip()
        if row.get("SERIES", "").strip() == "EQ" and symbol:
            if symbol in nse_eq:
                raise ValueError("Duplicate NSE equity")
            nse_eq[symbol] = (row.get("DATE OF LISTING") or "").strip()
    if len(nse_eq) < 1000 or len(kite_eq) < 1000:
        raise RuntimeError("Incomplete NSE or Kite equity master")
    required_nse = {
        sym: listing for sym, listing in nse_eq.items()
        if as_of is None or not listing or dt.datetime.strptime(listing, "%d-%b-%Y").date() <= as_of
    }
    if len(required_nse) < 1000:
        raise RuntimeError("Incomplete NSE equity master for requested session")
    mapped = {sym: kite_eq[sym] for sym in sorted(kite_eq.keys() & required_nse.keys())}
    if len(set(mapped.values())) != len(mapped):
        raise ValueError("Ambiguous NSE token mapping")
    return {
        "mapped": mapped,
        "listing_dates": {
            sym: dt.datetime.strptime(required_nse[sym], "%d-%b-%Y").date() for sym in mapped if required_nse[sym]
        },
        "official_nse_eq_count": len(nse_eq),
        "future_listing_excluded_count": len(nse_eq) - len(required_nse),
        "nse_eq_count": len(required_nse),
        "kite_eq_count": len(kite_eq),
        "mapped_count": len(mapped),
        "missing_from_kite": sorted(required_nse.keys() - kite_eq.keys()),
        "excluded_non_equity_count": len(kite_eq.keys() - nse_eq),
    }


def listed_history(token, listing_date):
    """A token can retain prices from a predecessor listing."""
    daily, bars = _load_symbol_cache(token)
    return {d: v for d, v in daily.items() if d >= listing_date}, bars


def cache_checker(universe: dict, day: dt.date):
    """Bind both validation passes to the same exchange calendar and master."""
    from .sessions import historical_sessions

    sessions = historical_sessions(day)
    listings = universe["listing_dates"]
    if any(not isinstance(listings.get(sym), dt.date) or listings[sym] > day for sym in universe["mapped"]):
        raise ValueError("Missing or out-of-range NSE listing dates")

    def valid(symbol, history=None):
        if history is not None:
            return _valid_history(universe["mapped"][symbol], day, *history, sessions, listings[symbol])
        return validate_symbol_cache(
            universe["mapped"][symbol], day, expected_sessions=sessions, listing_date=listings[symbol]
        )

    return valid


def prewarm_universe(read, symbols_to_tokens, day, *, listing_dates, guard=None):
    """One bounded pass. Count only revalidated histories and stop on provider failures."""
    from .sessions import historical_sessions

    sessions = historical_sessions(day)
    outcomes = {}
    for sym, tok in sorted(symbols_to_tokens.items()):
        if guard is not None:
            guard()
        evidence = {}
        validate_and_recover_symbol(read, sym, tok, day, listing_dates.get(sym), sessions,
                                    prewarm=True, evidence=evidence)
        outcomes[sym] = evidence
        if evidence["reason"] in {"authentication", "rate_limit", "network", "upstream_5xx",
                                  "provider_error", "malformed_payload", "cache_io"}:
            break
    warmed = sum(item["reason"] == "eligible" for item in outcomes.values())
    return {"warmed": warmed, "failed": len(outcomes) - warmed, "outcomes": outcomes,
            "not_attempted": len(symbols_to_tokens) - len(outcomes)}


def build_original_snapshot(symbol, day, prev_close, opening, history, daily, completed, *, token=None):
    """Build the Long-priority input using the existing V55 screen, with complete bars only."""
    if set(opening) != set(range(15)):
        raise ValueError("Incomplete original opening bars")
    cutoff = day - dt.timedelta(days=85)
    sessions = {d for d in daily if cutoff <= d < day}
    prior = {d: bars for d, bars in history.items() if cutoff <= d < day}
    from .sessions import expected_bars
    if not sessions or set(prior) != sessions or any(
        set(bars) != set(expected_bars(token, d) if token is not None else range(75)) for d, bars in prior.items()
    ):
        raise ValueError("Incomplete original historical sessions; missing bars cannot be filled")
    opening5 = [rules.bar([opening[k] for k in range(i, i + 5)]) for i in (0, 5, 10)]
    # Preserve Long's own handling of verified shortened sessions. No cache slots are invented.
    candidate = paper.candidate(symbol, prev_close, day, opening5, prior)
    return dict(candidate, d=day.isoformat(), bars=dict(completed)) if candidate else None


def build_fallback_snapshot(
    symbol: str,
    day: dt.date,
    prev_close: float,
    opening_1m_bars: dict[int, list[float]],
    history_5m: dict[dt.date, dict[int, list[float]]],
    daily_closes: dict[dt.date, float],
    completed_1m_bars: dict[int, list[float]],
) -> dict | None:
    """Build an exact point-in-time Hybrid fallback snapshot. Fails closed on missing data."""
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

    ds, hs, cl = history_features(history_5m, day)
    if len(hs) < 35 or len(cl) < 9:
        raise ValueError("Insufficient prior Hybrid history")

    # Opening VWAP + 20-period 1H MA strength check
    five_bars = [rules.bar(open_list[i : i + 5]) for i in range(0, 15, 5)]
    vwap_num = sum(((b[1] + b[2] + b[3]) / 3.0) * b[4] for b in five_bars)
    vwap_den = sum(b[4] for b in five_bars)
    vwap = vwap_num / vwap_den if vwap_den > 0 else c
    ma20 = sum(([x[3] for x in hs[-19:]] + [c])) / 20.0
    strength = int(c >= vwap - 1e-9 and c >= ma20 - 1e-9)

    ema200 = daily_ema200(daily_closes, before_day=day)
    ema4, ema1 = intraday_emas(history_5m, day)
    daily_180 = [
        rules.bar([bb[k] for k in sorted(bb)])
        for dd, bb in sorted(history_5m.items())
        if day - dt.timedelta(days=180) <= dd < day and len(bb) >= 60 and all(i in bb for i in range(3))
    ]
    zones = rejection_zones(daily_180, [(3, ema200), (2, ema4), (1, ema1)])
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
    closes = [
        bars[k + 2][3] for d, bars in sorted(history_5m.items())
        if day - dt.timedelta(days=85) <= d < day
        for k in range(0, 75, 3) if all(i in bars for i in range(k, k + 3))
    ]
    if len(closes) < 9:
        raise ValueError("Insufficient EMA9 history")
    ema9 = sum(closes[:9]) / 9
    for price in closes[9:] + [c]:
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


def update_strict_eligible_manifest(
    day: dt.date,
    total_mapped: int,
    validated_symbols: dict[str, int],
    *,
    root: Path | None = None,
) -> Path:
    """Atomically write/update the strict-eligible manifest whenever validation passes."""
    target = (root or cache_root()) / f"strict_eligible_{day.isoformat()}.json"
    payload = {
        "manifest_label": "STRICT_ELIGIBLE_V55_HYBRID",
        "validated_as_of": day.isoformat(),
        "total_mapped_universe": int(total_mapped),
        "strict_validated_count": len(validated_symbols),
        "sparse_372_enabled": False,
        "validated_symbols": {s: int(validated_symbols[s]) for s in sorted(validated_symbols)},
    }
    _atomic_write_json(target, payload)
    return target


def validate_and_recover_symbol(
    read,
    symbol: str,
    token: int,
    day: dt.date,
    listing_date: dt.date | None,
    expected_sessions,
    *,
    recover: bool = True,
    evidence: dict | None = None,
    prewarm: bool = False,
) -> tuple[bool, str, tuple[dict[dt.date, float], dict[dt.date, dict[int, list[float]]]] | None, bool]:
    """Dynamically validate a symbol's history and incrementally recover missing history if permitted.

    Returns (is_eligible, outcome_bucket, history_or_none, was_recovered).
    outcome_bucket is one of: 'eligible', 'ineligible', 'missing_data'.
    """
    from .sessions import expected_bars

    def result(reason, history=None, repaired=False):
        if evidence is not None:
            evidence["reason"] = reason
        bucket = reason if reason in ("eligible", "ineligible") else "missing_data"
        return history is not None, bucket, history, repaired

    if evidence is not None:
        evidence.clear()
    if type(listing_date) is not dt.date:
        return result("missing_listing")
    if not _completed_history(day):
        return result("incomplete_session")
    if expected_sessions is None:
        return result("missing_calendar")
    sessions = {d for d in expected_sessions if listing_date <= d < day}
    if listing_date >= day:
        return result("ineligible")
    if not sessions or (day - max(sessions)).days > 7:
        return result("missing_calendar")
    if dt.date(2027, 10, 29) in sessions and (day - dt.date(2027, 10, 29)).days <= 365:
        return result("missing_calendar")
    if len(sessions) < 200:
        return result("ineligible")
    cutoff = day - dt.timedelta(days=365)

    def snapshot():
        closes, bars = listed_history(token, listing_date)
        return ({d: v for d, v in closes.items() if d < day},
                {d: b for d, b in bars.items() if cutoff <= d < day})

    daily, hist5m = snapshot()
    if evidence is not None:
        evidence["older_daily_gaps"] = sorted(str(d) for d in sessions - daily.keys() if d < cutoff)
        evidence["extra_daily"] = sorted(map(str, daily.keys() - sessions))
    if _valid_history(token, day, daily, hist5m, sessions, listing_date):
        return result("eligible", (daily, hist5m))
    if not recover or read is None:
        return result("missing_data")
    # Preserve the existing 365-day completeness rule and 200-close seed minimum.
    days = sorted((d for d in sessions if (d >= cutoff or len(daily) < 200 or d in daily)
                   and (not math.isfinite(daily.get(d, 0)) or daily.get(d, 0) <= 0)), reverse=True)
    slots = {}
    for d in sorted(sessions, reverse=True):
        if d < cutoff:
            break
        bars = hist5m.get(d, {})
        missing = [i for i in expected_bars(token, d) if not _valid_bar(bars.get(i))]
        if missing:
            slots[d] = missing
    if evidence is not None:
        evidence.update(source="kite_history", token=token, daily=list(map(str, days)),
                        missing_slots={str(d): v for d, v in slots.items()})
    if not days and not slots:
        return result("invalid_cache")
    if len(days) + len(slots) > 4:
        if not prewarm:
            return result("prewarm_required")
        days = days[:2] if slots else days[:4]
        slots = dict(list(slots.items())[:4 - len(days)])
    try:
        fetch_symbol_history(read, token, day, recovery=(days, slots))
    except (requests.Timeout, requests.ConnectionError, TimeoutError, ConnectionError):
        return result("network")
    except (requests.HTTPError, RuntimeError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status is None and str(exc).startswith("Kite data HTTP "):
            status = str(exc).removeprefix("Kite data HTTP ")
        if str(status) in ("401", "403"):
            return result("authentication")
        if str(status) == "429":
            return result("rate_limit")
        if str(status).isdigit() and 500 <= int(status) < 600:
            return result("upstream_5xx")
        return result("provider_error")
    except (KeyError, TypeError, ValueError, OverflowError):
        return result("malformed_payload")
    except requests.RequestException:
        return result("provider_error")
    except OSError:
        return result("cache_io")
    daily, hist5m = snapshot()
    if evidence is not None:
        evidence["merged_daily"] = [str(d) for d in days if 0 < daily.get(d, 0) < math.inf]
        evidence["merged_slots"] = {str(d): [i for i in indices if _valid_bar(hist5m.get(d, {}).get(i))]
                                    for d, indices in slots.items()}
    if _valid_history(token, day, daily, hist5m, sessions, listing_date):
        return result("eligible", (daily, hist5m), True)
    return result("missing_data")
