"""Advisory watch-only pre-filter & deduplicated REST confirmation queue.

Grounded in 2026-12-30 live midday Kite WebSocket evidence:
- WS transport delivered 300/300 symbols (0.488s connect, 1.93s p50 latency),
  but 31.3% of trade volume updates jumped multiple trades between conflated
  ~1s snapshots (29/75 exact 1m closes, 2/15 exact 5m OHLC).
- Therefore WS is strictly ADVISORY (queue ordering only). Every authoritative
  strategy decision consumes finalized Kite REST historical candles.
- Every pre-filter rule is a mathematically necessary condition of the V55
  opening screen across Long, Weighted Risky, and Compression so it cannot
  falsely exclude a genuinely qualifying stock.
- When `opening_end` is supplied, quotes timestamped before the completed
  opening window remain in `missing_or_stale` (unresolved), never `rejected`.
"""
from __future__ import annotations

import copy
import datetime as dt
import math
import threading
import time
from typing import Callable

from ..v55 import paper

# Exact V55 opening screen thresholds (read-only mirror; do not alter strategy rules)
MIN_OPENING_CLOSE = 100.0
MIN_OPENING_VOLUME = 100_000.0
MIN_OPENING_GAIN_RATIO = 1.04 - 1e-9
MAX_OPENING_GAIN_RATIO = 1.10 + 1e-9


def conservative_quote_filter(
    quotes: dict[str, dict],
    gaps: dict[str, str],
    *,
    opening_end: dt.datetime | None = None,
) -> dict[str, list[str] | dict[str, str]]:
    """Partition universe using ONLY mathematically necessary quote bounds.

    Guarantees zero false negatives relative to:
        c > 100, v > 100000, 1.04 - 1e-9 <= c/prev <= 1.10 + 1e-9,
        and low <= c <= high.
    Any symbol with a missing, stale, malformed, or pre-`opening_end` quote
    stays in `missing_or_stale` (never `rejected`).
    """
    watch: list[str] = []
    rejected: dict[str, str] = {}
    missing_or_stale: dict[str, str] = dict(gaps)
    opening_end_ist = opening_end.astimezone(paper.IST) if opening_end is not None else None

    for sym in sorted(quotes):
        if sym in missing_or_stale:
            continue
        q = quotes[sym]
        if opening_end_ist is not None:
            raw_ts = q.get("exchange_timestamp") or q.get("timestamp")
            if isinstance(raw_ts, str):
                try:
                    raw_ts = dt.datetime.fromisoformat(raw_ts)
                except ValueError:
                    missing_or_stale[sym] = "invalid_quote_timestamp"
                    continue
            if not isinstance(raw_ts, dt.datetime):
                missing_or_stale[sym] = "missing_quote_timestamp"
                continue
            # Kite quote API returns naive IST timestamps (e.g. '2026-12-30 09:30:08').
            ts_ist = (
                raw_ts.replace(tzinfo=paper.IST)
                if raw_ts.utcoffset() is None
                else raw_ts.astimezone(paper.IST)
            )
            if ts_ist.date() != opening_end_ist.date():
                missing_or_stale[sym] = "wrong_session_quote_timestamp"
                continue
            if ts_ist < opening_end_ist:
                missing_or_stale[sym] = "quote_timestamp_before_opening_end"
                continue
        try:
            ohlc = q["ohlc"]
            prev = float(ohlc["close"])
            high = float(ohlc["high"])
            low = float(ohlc.get("low", 0.0))
            vol = float(q["volume"])
        except (KeyError, TypeError, ValueError):
            missing_or_stale[sym] = "malformed_quote"
            continue
        if (
            not all(math.isfinite(x) for x in (prev, high, low, vol))
            or prev <= 0
            or high <= 0
            or vol < 0
            or low < 0
            or (low > 0 and high < low)
        ):
            missing_or_stale[sym] = "invalid_quote_values"
            continue
        if high <= MIN_OPENING_CLOSE:
            rejected[sym] = "day_high_at_or_below_100"
        elif vol <= MIN_OPENING_VOLUME:
            rejected[sym] = "day_volume_at_or_below_100k"
        elif high < MIN_OPENING_GAIN_RATIO * prev:
            rejected[sym] = "day_high_below_min_4pct_gain"
        elif low > 0 and low > MAX_OPENING_GAIN_RATIO * prev:
            rejected[sym] = "day_low_above_max_10pct_gain"
        else:
            watch.append(sym)

    return {
        "watch": watch,
        "rejected": rejected,
        "missing_or_stale": missing_or_stale,
    }


def order_with_advisory_ws(
    watch_symbols: list[str],
    quotes: dict[str, dict],
    advisory_last_prices: dict[str, float] | None = None,
) -> list[str]:
    """Order REST confirmation queue using advisory WS ticks & quote turnover.

    NEVER removes any symbol from `watch_symbols`; WS is ordering-only.
    """
    advisory = advisory_last_prices or {}

    def sort_key(sym: str):
        q = quotes.get(sym) or {}
        ohlc = q.get("ohlc") or {}
        try:
            prev = float(ohlc.get("close") or 0.0)
            vol = float(q.get("volume") or 0.0)
            last_px = float(q.get("last_price") or prev)
        except (TypeError, ValueError):
            prev = vol = last_px = 0.0
        ws_raw = advisory.get(sym)
        in_band = 0
        if prev > 0 and ws_raw is not None:
            try:
                ws_px = float(ws_raw)
                if math.isfinite(ws_px) and ws_px > MIN_OPENING_CLOSE:
                    ratio = ws_px / prev
                    if MIN_OPENING_GAIN_RATIO <= ratio <= MAX_OPENING_GAIN_RATIO:
                        in_band = 1
            except (TypeError, ValueError):
                pass
        turnover = vol * last_px if (math.isfinite(vol) and math.isfinite(last_px)) else 0.0
        return (-in_band, -turnover, sym)

    return sorted(watch_symbols, key=sort_key)


class RestConfirmationQueue:
    """Single-flight deduplicated REST finalized-candle confirmer with strict deadline.

    Guarantees:
    - Partial candles never report `complete=True` and are never cached (remain retryable).
    - Cache key includes `(org_id, session_fp, day, token, start_iso, limit, step)`.
    - Simultaneous consumers genuinely single-flight via per-key `threading.Event`.
    - Responses arriving after `deadline` are rejected into `late_responses` + `unresolved`.
    - Deep copies prevent mutable cached data from leaking across consumers.
    """

    def __init__(self, *, now_fn: Callable[[], dt.datetime] = paper.now) -> None:
        self._lock = threading.Lock()
        self._now = now_fn
        self._cache: dict[tuple, dict[int, list[float]]] = {}
        self._inflight: dict[tuple, threading.Event] = {}

    def confirm_opening(
        self,
        read,
        symbols: list[str],
        tokens: dict[str, int],
        start: dt.datetime,
        *,
        org_id: int = 0,
        session_fp: str = "",
        limit: int = 15,
        step: int = 5,
        deadline: dt.datetime,
        min_spacing_seconds: float = 0.0,
    ) -> dict[str, object]:
        """Fetch finalized REST candles in order until `deadline` expires."""
        start_ist = start.astimezone(paper.IST)
        deadline_ist = deadline.astimezone(paper.IST)
        day = start_ist.date()
        confirmed: dict[str, dict[int, list[float]]] = {}
        missing_bars: list[str] = []
        unresolved: list[str] = []
        late_responses: list[str] = []
        errors: dict[str, str] = {}
        requests_made = 0
        cache_hits = 0
        coalesced_waits = 0
        last_req_at = 0.0
        t0 = time.monotonic()

        expected_keys = set(range(limit // step))
        for sym in symbols:
            if self._now().astimezone(paper.IST) >= deadline_ist:
                unresolved.append(sym)
                continue
            token = int(tokens[sym])
            cache_key = (
                int(org_id),
                str(session_fp),
                day.isoformat(),
                token,
                start_ist.isoformat(),
                int(limit),
                int(step),
            )
            owner = False
            event = None
            while True:
                with self._lock:
                    cached = self._cache.get(cache_key)
                    if cached is not None:
                        cache_hits += 1
                        confirmed[sym] = copy.deepcopy(cached)
                        break
                    inflight_ev = self._inflight.get(cache_key)
                    if inflight_ev is None:
                        event = threading.Event()
                        self._inflight[cache_key] = event
                        owner = True
                        break
                coalesced_waits += 1
                remaining = (deadline_ist - self._now().astimezone(paper.IST)).total_seconds()
                if remaining <= 0 or not inflight_ev.wait(timeout=remaining):
                    unresolved.append(sym)
                    break
            if sym in confirmed or sym in unresolved:
                continue
            if not owner:
                unresolved.append(sym)
                continue
            try:
                if min_spacing_seconds > 0 and last_req_at > 0:
                    wait = min_spacing_seconds - (time.monotonic() - last_req_at)
                    if wait > 0:
                        if self._now().astimezone(paper.IST) + dt.timedelta(seconds=wait) >= deadline_ist:
                            unresolved.append(sym)
                            continue
                        time.sleep(wait)
                last_req_at = time.monotonic()
                requests_made += 1
                bars = paper.candles(read, token, start_ist, limit, step, retry_deadline=deadline_ist).get(day, {})
                if self._now().astimezone(paper.IST) > deadline_ist:
                    late_responses.append(sym)
                    unresolved.append(sym)
                    continue
                if set(bars) == expected_keys:
                    clean = copy.deepcopy(bars)
                    with self._lock:
                        self._cache[cache_key] = clean
                    confirmed[sym] = copy.deepcopy(clean)
                else:
                    missing_bars.append(sym)
            except Exception as exc:
                errors[sym] = type(exc).__name__
                unresolved.append(sym)
            finally:
                with self._lock:
                    self._inflight.pop(cache_key, None)
                    if event is not None:
                        event.set()

        elapsed = round(time.monotonic() - t0, 4)
        return {
            "complete": len(unresolved) == 0 and len(missing_bars) == 0,
            "confirmed": confirmed,
            "missing_bars": missing_bars,
            "unresolved": unresolved,
            "late_responses": late_responses,
            "errors": errors,
            "requests_made": requests_made,
            "cache_hits": cache_hits,
            "coalesced_waits": coalesced_waits,
            "elapsed_seconds": elapsed,
        }
