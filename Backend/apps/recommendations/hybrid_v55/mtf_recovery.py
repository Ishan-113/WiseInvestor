"""Bounded, resumable recovery of missing MTF history outside the scanner."""
from datetime import datetime, time, timedelta

from ..v55 import paper
from . import features, mtf_cache
from .sessions import expected_bars


def _plan(token, gaps):
    for interval, dates in gaps.items():
        for day, slots in sorted(dates.items(), reverse=True):
            fetch_interval = interval
            if interval == "15minute" and not mtf_cache.is_regular_session(token, day):
                # Native shortened-session anchoring is unverified; use complete original 5m groups.
                fetch_interval = "5minute"
                indices = {i for slot in slots for i in range(3 * slot, 3 * slot + 3)}
            else:
                indices = slots
            yield interval, fetch_interval, day, indices


def _read_slots(read, token, day, interval, indices):
    step = {"day": 0, "60minute": 60, "15minute": 15, "5minute": 5}[interval]
    midnight = datetime.combine(day, time())
    anchor = midnight.replace(hour=9, minute=15) if step else midnight
    begin = anchor + timedelta(minutes=min(indices) * step)
    end = anchor + timedelta(minutes=max(indices) * step)
    end_arg = end if step else end.replace(hour=23, minute=59, second=59)
    rows = features._candles(read, f"instruments/historical/{token}/{interval}", str(begin), str(end_arg))
    selected, previous = {}, None
    for row in rows:
        stamp = datetime.fromisoformat(row[0])
        if stamp.utcoffset() is None:
            raise ValueError("MTF candle timestamp must include timezone")
        local = stamp.astimezone(paper.IST).replace(tzinfo=None)
        if not begin <= local <= end or previous is not None and local <= previous:
            raise ValueError("MTF candle out of order or outside the request")
        elapsed = (local - anchor).total_seconds()
        if step and elapsed % (60 * step):
            raise ValueError("MTF candle timestamp is not on the requested grid")
        index = int(elapsed // (60 * step)) if step else 0
        bar = row[1:6]
        if not features._valid_bar(bar):
            raise ValueError("Invalid MTF candle OHLCV")
        previous = local
        if index in indices:
            selected[index] = bar
    return selected


def recover_mtf_history(read, token, symbol, day, listing_date, sessions, *, guard, request_budget):
    """Recover exact gaps with a shared reader; persist only verified observations.

    The caller owns one cache writer, the same-organization session check and
    Long/opening priority guard. A failed request leaves the previous checkpoint.
    """
    if type(request_budget) is not int or request_budget <= 0:
        raise ValueError("A positive request budget is required")
    history = mtf_cache._read_history(token, symbol, day, listing_date, sessions)
    gaps, reason = mtf_cache._history_gaps(
        token, day, history["daily_closes"], history["hourly_ohlcv"], history["m15_closes"], sessions, listing_date
    )
    if reason not in {"missing_daily_seed", "missing_daily_365d", "missing_60m_365d", "missing_15m_85d"}:
        return {"reason": reason, "requests": 0, "remaining": gaps}

    native = mtf_cache.load_mtf_symbol_cache(token) or {
        "daily_ohlcv": {}, "hourly_ohlcv": {}, "m15_closes": {},
    }
    daily, hourly, quarter = (native[k] for k in ("daily_ohlcv", "hourly_ohlcv", "m15_closes"))
    requests = 0
    for their_interval, fetch_interval, prior_day, indices in _plan(token, gaps):
        guard()
        rows = _read_slots(read, token, prior_day, fetch_interval, indices)
        requests += 1
        guard()
        if their_interval == "day" and rows:
            daily[prior_day] = rows[0]
            history["daily_closes"][prior_day] = rows[0][3]
        elif their_interval == "60minute" and rows:
            hourly.setdefault(prior_day, {}).update(rows)
            history["hourly_ohlcv"].setdefault(prior_day, {}).update(rows)
        elif their_interval == "15minute":
            if fetch_interval == "5minute":
                closes = {
                    slot: rows[slot * 3 + 2][3]
                    for slot in gaps["15minute"][prior_day]
                    if rows.keys() >= set(range(slot * 3, slot * 3 + 3))
                    and slot * 3 + 2 in expected_bars(token, prior_day)
                }
            else:
                closes = {i: bar[3] for i, bar in rows.items()}
            quarter.setdefault(prior_day, {}).update(closes)
            history["m15_closes"].setdefault(prior_day, {}).update(closes)
        if rows:
            mtf_cache.save_mtf_symbol_cache(
                token, symbol, listing_date, daily, hourly, quarter, source="kite_native_with_verified_short_5m"
            )
        if requests >= request_budget:
            break
    gaps, reason = mtf_cache._history_gaps(
        token, day, history["daily_closes"], history["hourly_ohlcv"], history["m15_closes"], sessions, listing_date
    )
    return {"reason": reason, "requests": requests, "remaining": gaps}
