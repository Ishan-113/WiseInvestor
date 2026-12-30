"""Scoped Kite GET-only adapter. The shared V55 reader handles quotes and candles."""
import csv
from datetime import timedelta
from io import StringIO

import requests
from apps.marketdata.local_kite_quotes import active_local_kite_session

from ..shared_market_data import SHARED_HUB, session_fingerprint
from ..v55 import paper
from .engine import candles, finite, fresh, select, stamp


class NiftyReadCache:
    """Share provider throttling, while letting delayed 5m bars be retried."""

    rate_limiter = SHARED_HUB.rate_limiter

    @staticmethod
    def get_or_fetch(**kwargs):
        if kwargs["path"].endswith("/5minute"):
            kwargs["cacheable"] = False
        return SHARED_HUB.get_or_fetch(**kwargs)


def record_completed_candles(state, observations, start):
    completed = state.setdefault("completed_candles", {})
    for symbol, rows in observations.items():
        if not isinstance(rows, list):
            continue
        logged = completed.setdefault(symbol, [])
        for index, candle in enumerate(rows[len(logged):], start=len(logged)):
            opened = start + timedelta(minutes=5 * index)
            logged.append(dict(
                start_at=opened.isoformat(), end_at=(opened + timedelta(minutes=5)).isoformat(),
                open=candle[0], high=candle[1], low=candle[2], close=candle[3], volume=candle[4],
            ))


def observe(org_id, state, start, clock=paper.now):
    identity = active_local_kite_session()
    if not identity or identity[2] != org_id:
        raise ValueError("Verified same-organization Kite market-data login required")
    read = paper.connect(org_id, require_scoped=True, hub=NiftyReadCache())
    key, token, _ = identity
    index = "NSE:NIFTY 50"
    cutoff = start + timedelta(minutes=375)

    def guard():
        if active_local_kite_session() != identity:
            raise ValueError("Scoped Kite login changed during observation")
        if not start <= clock() < cutoff:
            raise ValueError("Regular NSE session is closed")

    def master():
        guard()
        fingerprint = session_fingerprint(key, token)
        SHARED_HUB.rate_limiter.acquire(f"{org_id}:{fingerprint}", "instruments", now_fn=clock)
        response = requests.get("https://api.kite.trade/instruments/NFO", headers={
            "X-Kite-Version": "3", "Authorization": f"token {key}:{token}",
        }, timeout=8, allow_redirects=False)
        if response.status_code != 200:
            raise ValueError(f"Kite NFO instrument master HTTP {response.status_code}")
        return response.content.decode("utf-8-sig")

    def get(path, **params):
        guard()
        return read(path, _retry_deadline=min(cutoff, clock() + timedelta(seconds=8)), **params)

    if not state.get("contracts"):
        raw = SHARED_HUB.get_or_fetch(org_id=org_id, session_fp=session_fingerprint(key, token),
                                     day=start.date(), path="instruments/NFO", params={},
                                     fetcher=master, cacheable=True)
        spot = get("quote", i=[index]).get(index, {})
        at = clock()
        price = spot.get("last_price")
        if (not fresh(spot.get("timestamp"), at, 15) or not finite(price) or price <= 0
                or stamp(spot["timestamp"]) < start):
            raise ValueError("NIFTY 50 underlying quote missing or stale")
        if at >= start + timedelta(minutes=15):
            raise ValueError("Contract selection missed opening window (09:15–09:30 IST)")
        cfg = state["config"]
        state.update(contracts=select(csv.DictReader(StringIO(raw)), price, at,
                                      cfg["expiry_mode"], cfg["strike_mode"]),
                     source="Kite", selected_at=at.isoformat(), selected_spot=price,
                     selection_quote_at=stamp(spot["timestamp"]).isoformat())

    initial = clock()
    closed_count = int((initial - start).total_seconds() // 300)
    end = start + timedelta(minutes=closed_count * 5)
    format_time = "%Y-%m-%d %H:%M:%S"
    observations = {}
    if closed_count >= 3 and (state.get("bar_boundary") != end.isoformat()
                              or any(isinstance(b, str) for b in state.get("bars", {}).values())):
        for contract in state["contracts"]:
            symbol = contract["symbol"]
            existing = state.get("bars", {}).get(symbol)
            if state.get("bar_boundary") == end.isoformat() and isinstance(existing, list):
                observations[symbol] = existing
                continue
            try:
                raw = get(f'instruments/historical/{contract["token"]}/5minute',
                          **{"from": start.strftime(format_time),
                             "to": (end - timedelta(seconds=1)).strftime(format_time)})
                observations[symbol] = candles(raw["candles"], start, end)
            except (ValueError, TypeError, KeyError, RuntimeError, TimeoutError, requests.RequestException):
                observations[symbol] = "Invalid, missing or unavailable completed five-minute option candles"
        state["bar_boundary"] = end.isoformat()
        state["bars"] = observations
        record_completed_candles(state, observations, start)
    quotes = get("quote", i=[index, *("NFO:" + c["symbol"] for c in state["contracts"])])
    guard()
    at = clock()
    spot = quotes.get(index, {})
    state["underlying"] = spot.get("last_price") if (
        fresh(spot.get("timestamp"), at, 15) and finite(spot.get("last_price"))
        and spot["last_price"] > 0) else None
    state["underlying_quote_at"] = stamp(spot["timestamp"]).isoformat() if state["underlying"] else None
    return quotes, at, end
