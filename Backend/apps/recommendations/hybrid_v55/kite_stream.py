"""Causal Kite WebSocket tick-to-1-minute bar aggregator for <90s multi-candidate readiness.

Official Kite WebSocket (wss://ws.kite.trade) supports up to 3,000 instrument
tokens per connection. This module aggregates genuine live ticks into completed
1-minute [open, high, low, close, volume] bars without fabricating missing bars
or exposing open/forming candles before minute close.
"""
from __future__ import annotations

from contextlib import contextmanager
import datetime as dt
import json
import logging
import math
import socket
import struct
import threading
import time
from typing import Iterable
from urllib.parse import urlencode

from ..v55 import paper


MAX_TOKENS_PER_WS_CONNECTION = 3000
_FULL_PACKET = struct.Struct(">16I")
_SIZE = struct.Struct(">H")
_SILENT_LOG = logging.Logger("kite-stream-private", level=logging.CRITICAL + 1)


@contextmanager
def _kite_socket(uri, **options):
    from websockets.sync.client import connect

    # Passing an established TCP socket prevents reconnect/redirect to a different endpoint.
    with socket.create_connection(("ws.kite.trade", 443), timeout=5) as connection:
        with connect(uri, sock=connection, **options) as websocket:
            yield websocket


def full_ticks(frame: bytes):
    """Decode Kite full-mode NSE equity packets. Short packets carry no trade timestamp."""
    if len(frame) <= 1:
        return
    count = _SIZE.unpack_from(frame)[0]
    if not 0 < count <= MAX_TOKENS_PER_WS_CONNECTION:
        raise ValueError("Invalid Kite frame packet count")
    offset = 2
    for _ in range(count):
        if offset + 2 > len(frame):
            raise ValueError("Truncated Kite packet length")
        size = _SIZE.unpack_from(frame, offset)[0]
        offset += 2
        if offset + size > len(frame):
            raise ValueError("Truncated Kite packet")
        if size == 184:
            fields = _FULL_PACKET.unpack_from(frame, offset)
            # Opening scanner subscriptions are NSE cash equity tokens only.
            if fields[0] & 255 == 1:
                yield {
                    "instrument_token": fields[0], "last_price": fields[1] / 100,
                    "last_quantity": fields[2], "volume_traded": fields[4],
                    "last_trade_time": dt.datetime.fromtimestamp(fields[11], tz=dt.UTC),
                    "exchange_timestamp": dt.datetime.fromtimestamp(fields[15], tz=dt.UTC),
                }
        elif size not in (8, 28, 32, 44):
            raise ValueError("Unknown Kite packet size")
        offset += size
    if offset != len(frame):
        raise ValueError("Unexpected Kite frame trailer")


class KiteMinuteBarAggregator:
    """Thread-safe causal 1-minute OHLCV aggregator from Kite WebSocket ticks."""

    def __init__(self, session_start: dt.datetime, *, max_stale_seconds: int = 90,
                 strict_feed: bool = False) -> None:
        if session_start.utcoffset() is None:
            raise ValueError("Kite session start requires a timezone")
        self.session_start = session_start.astimezone(paper.IST)
        self.max_stale_seconds = max_stale_seconds
        self.strict_feed = strict_feed
        self._lock = threading.Lock()
        self._subscribed: set[int] = set()
        self._connected: bool = False
        self._last_tick_at: dict[int, dt.datetime] = {}
        self._last_trade_at: dict[int, dt.datetime] = {}
        self._last_trade_price: dict[int, float] = {}
        self._bars: dict[tuple[int, int], list[float]] = {}
        # Baseline cumulative day volume at the start of each minute_index
        self._minute_start_vol: dict[tuple[int, int], float] = {}
        self._prev_cum_vol: dict[int, float] = {}
        self._gap_tokens: set[int] = set()

    def subscribe(self, tokens: Iterable[int]) -> None:
        toks = set(tokens)
        if not toks or any(type(t) is not int or t <= 0 for t in toks):
            raise ValueError("Invalid Kite subscription")
        with self._lock:
            if len(self._subscribed | toks) > MAX_TOKENS_PER_WS_CONNECTION:
                raise ValueError("Kite WebSocket subscription limit exceeded")
            self._subscribed |= toks
            self._connected = True

    def mark_disconnected(self, at: dt.datetime) -> None:
        with self._lock:
            self._connected = False
            if at >= self.session_start:
                self._gap_tokens |= self._subscribed
            else:
                self._prev_cum_vol.clear()
                self._last_tick_at.clear()
                self._last_trade_at.clear()
                self._last_trade_price.clear()

    def on_tick(self, tick: dict) -> None:
        """Ingest one Kite WebSocket tick (full/quote mode)."""
        tok = int(tick["instrument_token"])
        if tok not in self._subscribed:
            return
        ts = tick.get("exchange_timestamp")
        if isinstance(ts, str):
            ts = dt.datetime.fromisoformat(ts)
        if not isinstance(ts, dt.datetime) or ts.utcoffset() is None:
            raise ValueError("Tick exchange_timestamp must include timezone")
        trade_at = tick.get("last_trade_time", ts)
        if not isinstance(trade_at, dt.datetime) or trade_at.utcoffset() is None:
            raise ValueError("Trade timestamp must include timezone")
        ts, trade_at = ts.astimezone(paper.IST), trade_at.astimezone(paper.IST)
        price = float(tick["last_price"])
        cum_vol = float(tick["volume_traded"])
        if ts.date() != self.session_start.date():
            return
        with self._lock:
            if tok in self._gap_tokens:
                return
            if price == cum_vol == 0 and trade_at < self.session_start:
                if ts < self.session_start:
                    self._prev_cum_vol.setdefault(tok, 0)
                return
            if not (math.isfinite(price) and price > 0 and math.isfinite(cum_vol) and cum_vol >= 0):
                self._gap_tokens.add(tok)
                return
            if trade_at.date() != ts.date():
                if ts < self.session_start and cum_vol == 0 and tok not in self._prev_cum_vol:
                    self._prev_cum_vol[tok] = 0
                return
            old_vol = self._prev_cum_vol.get(tok)
            old_quote = self._last_tick_at.get(tok, ts)
            old_trade = self._last_trade_at.get(tok, trade_at)
            if trade_at > ts or ts < old_quote or trade_at < old_trade or (old_vol is not None and cum_vol < old_vol):
                self._gap_tokens.add(tok)
                return
            self._last_tick_at[tok] = ts
            if trade_at < self.session_start:
                self._prev_cum_vol[tok] = cum_vol
                self._last_trade_at[tok] = trade_at
                self._last_trade_price[tok] = price
                return
            if old_vol == cum_vol:
                if trade_at != old_trade or price != self._last_trade_price[tok]:
                    self._gap_tokens.add(tok)
                return
            if self.strict_feed and (old_vol is None or cum_vol - old_vol != tick.get("last_quantity")
                                     or trade_at < old_quote.replace(second=0, microsecond=0)):
                self._gap_tokens.add(tok)
                return
            m = int((trade_at - self.session_start).total_seconds() // 60)
            # The first 360 minutes precede the closing auction continuously.
            if not 0 <= m < (360 if self.strict_feed else 375):
                return
            key = (tok, m)
            bar = self._bars.get(key)
            if bar is None:
                base_vol = old_vol or 0.0
                self._minute_start_vol[key] = base_vol
                self._bars[key] = [price, price, price, price, cum_vol - base_vol]
            else:
                bar[1] = max(bar[1], price)
                bar[2] = min(bar[2], price)
                bar[3] = price
                bar[4] = cum_vol - self._minute_start_vol[key]
            self._prev_cum_vol[tok] = cum_vol
            self._last_trade_at[tok] = trade_at
            self._last_trade_price[tok] = price

    def completed_bars(self, token: int, last_minute: int, clock: dt.datetime) -> tuple[dict[int, list[float]], str | None]:
        """Return strictly completed 1m bars 0..last_minute if causal and gap-free."""
        with self._lock:
            return self._completed_bars(token, last_minute, clock)

    def _completed_bars(self, token, last_minute, clock):
        if clock.utcoffset() is None or not 0 <= last_minute < (360 if self.strict_feed else 375):
            return {}, "stream_session_boundary"
        tok = int(token)
        clock = clock.astimezone(paper.IST)
        if clock.date() != self.session_start.date():
            return {}, "stream_session_boundary"
        if tok in self._gap_tokens:
            return {}, "stream_disconnected_or_gap"
        if not self._connected:
            return {}, "stream_not_connected"
        cutoff_dt = self.session_start + dt.timedelta(minutes=last_minute + 1)
        if clock < cutoff_dt:
            return {}, "minute_not_closed"
        last_tick = self._last_tick_at.get(tok)
        if last_tick is None or not 0 <= (clock - last_tick).total_seconds() <= self.max_stale_seconds:
            return {}, "stream_stale_or_no_ticks"
        if self.strict_feed and last_tick < cutoff_dt:
            return {}, "awaiting_exchange_watermark"
        out: dict[int, list[float]] = {}
        for m in range(last_minute + 1):
            bar = self._bars.get((tok, m))
            if bar is None:
                return {}, f"missing_stream_bar_{m}"
            out[m] = list(bar)
        return out, None


class KiteStream:
    """One bounded full-mode socket tied to the portal's active scoped login."""

    def __init__(self, auth, tokens, start, *, session, now=paper.now, connector=None):
        self.bars = KiteMinuteBarAggregator(start, strict_feed=True)
        self.tokens = tuple(sorted(set(tokens)))
        if not self.tokens or len(self.tokens) > MAX_TOKENS_PER_WS_CONNECTION or any(
            type(token) is not int or token <= 0 or token & 255 != 1 for token in self.tokens
        ):
            raise ValueError("Kite transport requires at most 3000 NSE equity tokens")
        self.status = "kite_stream_connecting"
        self.failure_code = ""
        self.connected_once = False
        self.received_frames = 0
        self.received_ticks = 0
        self.stop = threading.Event()
        self._thread = threading.Thread(
            target=self._receive, args=(auth, session, now, connector), name="v55-kite-market-data", daemon=True,
        )

    def start(self):
        self._thread.start()

    def close(self):
        self.stop.set()
        self._thread.join()

    def _receive(self, auth, session, now, connector):
        start = self.bars.session_start
        # No credentials or exception messages are logged, including failed upgrade URLs.
        try:
            if connector is None:
                connector = _kite_socket
            key, token, _ = auth
            query = urlencode({"api_key": key, "access_token": token})
            for attempt in range(3):
                if self.stop.is_set() or session() != auth or now().date() != start.date():
                    self.status = "kite_stream_session_expired"
                    return
                try:
                    with connector(
                        "wss://ws.kite.trade/?" + query, proxy=None, open_timeout=5,
                        close_timeout=1, max_size=1024 * 1024, logger=_SILENT_LOG,
                    ) as socket:
                        socket.send(json.dumps({"a": "subscribe", "v": self.tokens}))
                        socket.send(json.dumps({"a": "mode", "v": ["full", self.tokens]}))
                        self.bars.subscribe(self.tokens)
                        self.connected_once = True
                        self.status = "kite_stream_subscribed"
                        check = 0
                        while not self.stop.is_set() and now() < start + dt.timedelta(minutes=362):
                            if time.monotonic() >= check:
                                if session() != auth:
                                    self.status = "kite_stream_session_expired"
                                    return
                                check = time.monotonic() + 1
                            try:
                                frame = socket.recv(timeout=1)
                            except TimeoutError:
                                continue
                            if isinstance(frame, str):
                                if json.loads(frame).get("type") == "error":
                                    self.status = "kite_stream_provider_error"
                                    return
                                continue
                            self.received_frames += 1
                            clock = now()
                            ticks = tuple(full_ticks(frame))
                            if any(t["exchange_timestamp"] > clock + dt.timedelta(seconds=2) for t in ticks):
                                raise ValueError("Future exchange timestamp")
                            for tick in ticks:
                                self.bars.on_tick(tick)
                                self.received_ticks += 1
                            if self.received_ticks:
                                self.status = "kite_stream_receiving"
                        return
                except Exception as exc:
                    self.status = "kite_stream_disconnected"
                    self.failure_code = type(exc).__name__
                    self.bars.mark_disconnected(now())
                    if attempt < 2:
                        self.stop.wait(attempt + 1)
        except Exception:
            self.status = "kite_stream_unavailable"
        finally:
            self.bars.mark_disconnected(now())
