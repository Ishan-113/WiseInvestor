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
import re
import requests
import threading
import time
from typing import Callable
from urllib.parse import urlencode

from ..v55 import paper

# Official Kite Connect v3 /quote per-request limit and safe fallback batch size.
KITE_QUOTE_MAX_BATCH = 500
QUOTE_FALLBACK_BATCH = 300
MAX_QUOTE_URL_BYTES = 8000
_QUOTE_URL_PREFIX_LEN = len("https://api.kite.trade/quote?")


def iter_quote_batches(
    symbols: list[str],
    *,
    batch_size: int = KITE_QUOTE_MAX_BATCH,
    max_url_bytes: int = MAX_QUOTE_URL_BYTES,
) -> list[list[str]]:
    """Split symbols into disjoint ordered batches within Kite's 500-symbol & URL caps.

    Never exceeds `KITE_QUOTE_MAX_BATCH` (500) and never drops or duplicates symbols.
    """
    cap = max(1, min(int(batch_size), KITE_QUOTE_MAX_BATCH))
    url_cap = min(MAX_QUOTE_URL_BYTES, int(max_url_bytes))
    if url_cap <= _QUOTE_URL_PREFIX_LEN:
        raise ValueError("Quote URL cap too small")
    batches: list[list[str]] = []
    current: list[str] = []
    url_len = _QUOTE_URL_PREFIX_LEN
    for sym in symbols:
        single_len = len(urlencode([("i", "NSE:" + sym)]))
        if _QUOTE_URL_PREFIX_LEN + single_len > url_cap:
            raise ValueError("Single instrument exceeds quote URL cap")
        part_len = single_len + (1 if current else 0)
        if current and (len(current) >= cap or url_len + part_len > url_cap):
            batches.append(current)
            current = [sym]
            url_len = _QUOTE_URL_PREFIX_LEN + len(urlencode([("i", "NSE:" + sym)]))
        else:
            current.append(sym)
            url_len += part_len
    if current:
        batches.append(current)
    return batches

def quote_size_failure(exc: Exception) -> bool:
    """Only explicit provider request-size/URI limits permit a smaller-batch retry."""
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if status is not None:
        return status in (413, 414)
    # Compatibility with existing reader and exact legacy mock message.
    return isinstance(exc, RuntimeError) and bool(re.fullmatch(
        r"(?:Kite data HTTP|HTTP) (?:413|414)(?: (?:Payload Too Large|URI Too Long|Request Entity Too Large))?", str(exc)
    ))


def transient_quote_failure(exc: Exception) -> bool:
    """Retryable transport/temporary provider failures only; auth and payload errors stay fatal."""
    if isinstance(exc, (requests.Timeout, requests.ConnectionError, TimeoutError, ConnectionError)):
        return True
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if status is None and isinstance(exc, RuntimeError):
        match = re.fullmatch(r"Kite data HTTP (429|502|503|504)", str(exc))
        status = int(match.group(1)) if match else None
    return status in (429, 502, 503, 504)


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

    def __init__(self, *, now_fn: Callable[[], dt.datetime] | None = None) -> None:
        self._lock = threading.Lock()
        self._now_fn = now_fn
        self._cache: dict[tuple, dict[int, list[float]]] = {}
        self._inflight: dict[tuple, threading.Event] = {}

    def _now(self) -> dt.datetime:
        return self._now_fn() if self._now_fn is not None else paper.now()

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


_SHARED_CONFIRMATION_QUEUE = RestConfirmationQueue()


def shared_confirmation_queue() -> RestConfirmationQueue:
    """Process-wide single-flight REST confirmation queue shared by Long & Hybrid."""
    return _SHARED_CONFIRMATION_QUEUE


def bounded_post_opening_refresh(
    read,
    quotes: dict[str, dict],
    gaps: dict[str, str],
    opening_end: dt.datetime,
    *,
    deadline: dt.datetime,
    max_batches: int = 2,
    batch_size: int = KITE_QUOTE_MAX_BATCH,
    now_fn: Callable[[], dt.datetime] | None = None,
) -> dict[str, object]:
    """Bounded post-09:30 quote refresh for pre-09:30 and stale/missing symbols.

    Distinguishes genuinely quiet symbols (still carrying a valid same-day
    pre-09:30 timestamp after refresh) from stale (>90s) or missing quotes.
    Never invents candles and never treats unverified names as rejected.
    """
    clock_fn = now_fn if now_fn is not None else paper.now
    oe_ist = opening_end.astimezone(paper.IST)
    dl_ist = deadline.astimezone(paper.IST)
    cap = max(1, min(int(batch_size), KITE_QUOTE_MAX_BATCH))
    pf = conservative_quote_filter(quotes, gaps, opening_end=oe_ist)
    candidates = sorted(pf["missing_or_stale"])
    budget = max(0, int(max_batches)) * cap
    to_retry = candidates[:budget]
    # attempted means any provider-reader invocation; not_attempted is derived once by complement.
    physical_budget = max(0, int(max_batches)) + 2  # one explicit size fallback permits up to two additional calls

    refreshed_quotes = dict(quotes)
    remaining_gaps = dict(gaps)
    attempted: list[str] = []
    recovered: list[str] = []
    late: list[str] = []
    batches: list[dict[str, object]] = []
    errors: dict[str, str] = {}
    fallbacks_used = 0

    def _run_refresh_batch(batch: list[str]) -> tuple[bool, bool]:
        """Run one refresh batch; returns (succeeded, should_stop)."""
        nonlocal fallbacks_used
        now = clock_fn().astimezone(paper.IST)
        if (dl_ist - now).total_seconds() < 1 or len(batches) >= physical_budget:
            return False, True
        attempted.extend(batch)
        requested = now
        try:
            resp = read("quote", i=["NSE:" + s for s in batch], _retry_deadline=dl_ist)
            if not isinstance(resp, dict):
                raise ValueError("Invalid refresh quote response")
        except Exception as exc:
            errors[f"batch_{len(batches)}"] = type(exc).__name__
            batches.append({
                "phase": "retry",
                "requested_at": requested.isoformat(),
                "received_at": clock_fn().astimezone(paper.IST).isoformat(),
                "requested": len(batch),
                "error": type(exc).__name__,
            })
            if (len(batch) > QUOTE_FALLBACK_BATCH and not fallbacks_used
                    and quote_size_failure(exc)):
                fallbacks_used += 1
                sub_batches = iter_quote_batches(batch, batch_size=QUOTE_FALLBACK_BATCH)
                for sub in sub_batches:
                    ok, stop = _run_refresh_batch(sub)
                    if stop or not ok:
                        return False, True
                return True, False
            if transient_quote_failure(exc):
                return True, False
            return False, True
        received = clock_fn().astimezone(paper.IST)
        if received > dl_ist:
            late.extend(batch)
            batches.append({
                "phase": "retry",
                "requested_at": requested.isoformat(),
                "received_at": received.isoformat(),
                "requested": len(batch),
                "error": "Late response discarded",
            })
            return False, True
        batch_gaps = 0
        for sym in batch:
            q = resp.get("NSE:" + sym)
            issue = paper.opening_quote_issue(q, received)
            if issue:
                remaining_gaps[sym] = issue
                batch_gaps += 1
                continue
            check_pf = conservative_quote_filter({sym: q}, {}, opening_end=oe_ist)
            if sym in check_pf["missing_or_stale"]:
                refreshed_quotes[sym] = q
                remaining_gaps[sym] = check_pf["missing_or_stale"][sym]
                batch_gaps += 1
            else:
                refreshed_quotes[sym] = q
                remaining_gaps.pop(sym, None)
                recovered.append(sym)
        batches.append({
            "phase": "retry",
            "requested_at": requested.isoformat(),
            "received_at": received.isoformat(),
            "requested": len(batch),
            "gaps": batch_gaps,
        })
        return True, False

    planned = iter_quote_batches(to_retry, batch_size=cap)[: max(0, int(max_batches))]
    for batch in planned:
        # Once size fallback was needed, do not probe the same rejected large limit again.
        send_batches = iter_quote_batches(batch, batch_size=QUOTE_FALLBACK_BATCH) if fallbacks_used else [batch]
        for send_batch in send_batches:
            ok, stop = _run_refresh_batch(send_batch)
            if stop or not ok:
                break
        if stop or not ok:
            break

    not_attempted = sorted(set(candidates) - set(attempted))
    final_pf = conservative_quote_filter(refreshed_quotes, remaining_gaps, opening_end=oe_ist)
    still_pre_0930 = sorted(
        s for s, rsn in final_pf["missing_or_stale"].items()
        if rsn == "quote_timestamp_before_opening_end"
    )
    still_other = sorted(
        s for s, rsn in final_pf["missing_or_stale"].items()
        if rsn != "quote_timestamp_before_opening_end"
    )
    return {
        "quotes": refreshed_quotes,
        "gaps": remaining_gaps,
        "prefilter": final_pf,
        "attempted": sorted(dict.fromkeys(attempted)),
        "recovered": sorted(dict.fromkeys(recovered)),
        "late_responses": sorted(dict.fromkeys(late)),
        "batches": batches,
        "fallbacks_used": fallbacks_used,
        "still_pre_0930_quiet": still_pre_0930,
        "still_stale_or_missing": still_other,
        "not_attempted": sorted(dict.fromkeys(not_attempted)),
        "errors": errors,
    }
