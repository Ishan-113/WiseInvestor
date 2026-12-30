"""Causal streaming 1-minute bar aggregation and 300-candidate <90s benchmark tests."""
import datetime as dt
from contextlib import contextmanager
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import Mock

from apps.recommendations.hybrid_v55.kite_stream import (
    MAX_TOKENS_PER_WS_CONNECTION,
    KiteMinuteBarAggregator,
    KiteStream,
    full_ticks,
)
from apps.recommendations.shared_market_data import MarketDataHub
from apps.recommendations.v55 import paper


class KiteStreamAggregatorTests(TestCase):
    start = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
    token = 257

    def tick(self, delta, volume, quantity, *, price=100, trade_delta=None):
        return {
            "instrument_token": self.token, "exchange_timestamp": self.start + dt.timedelta(seconds=delta),
            "last_trade_time": self.start + dt.timedelta(seconds=delta if trade_delta is None else trade_delta),
            "last_price": price, "volume_traded": volume, "last_quantity": quantity,
        }

    def packet(self, tick):
        data = [0] * 16
        for index, key in [(0, "instrument_token"), (2, "last_quantity"), (4, "volume_traded")]:
            data[index] = tick[key]
        data[1] = round(tick["last_price"] * 100)
        data[11] = int(tick["last_trade_time"].timestamp())
        data[15] = int(tick["exchange_timestamp"].timestamp())
        return struct.pack(">HH16I", 1, 184, *data) + b"\0" * 120

    def test_300_candidates_aggregate_and_read_under_1s_with_exact_ohlcv_and_volume_delta(self):
        start = dt.datetime(2026, 12, 30, 9, 15, 0, tzinfo=paper.IST)
        agg = KiteMinuteBarAggregator(start)
        tokens = list(range(1, 301))
        agg.subscribe(tokens)

        # Feed 2 ticks per minute for minutes 0..25 across 300 tokens
        t0 = time.monotonic()
        for m in range(26):
            ts1 = start + dt.timedelta(minutes=m, seconds=10)
            ts2 = start + dt.timedelta(minutes=m, seconds=50)
            for tok in tokens:
                base = 100.0 + m
                agg.on_tick({"instrument_token": tok, "exchange_timestamp": ts1, "last_price": base, "volume_traded": (m + 1) * 1000 - 400})
                agg.on_tick({"instrument_token": tok, "exchange_timestamp": ts2, "last_price": base + 1.0, "volume_traded": (m + 1) * 1000})

        # Before minute 25 closes (09:40:30), must fail closed!
        bars_early, err_early = agg.completed_bars(1, 25, start + dt.timedelta(minutes=25, seconds=30))
        self.assertEqual(bars_early, {})
        self.assertEqual(err_early, "minute_not_closed")

        # After minute 25 closes (09:41:01), all 300 tokens resolve in << 90s
        clock = start + dt.timedelta(minutes=26, seconds=1)
        read_start = time.monotonic()
        for tok in tokens:
            bars, err = agg.completed_bars(tok, 25, clock)
            self.assertIsNone(err)
            self.assertEqual(len(bars), 26)
            self.assertEqual(bars[25], [125.0, 126.0, 125.0, 126.0, 1000.0])
        read_elapsed = time.monotonic() - read_start
        self.assertLess(read_elapsed, 1.0)

    def test_disconnect_missing_bar_and_subscription_cap_fail_closed(self):
        start = dt.datetime(2026, 12, 30, 9, 15, 0, tzinfo=paper.IST)
        agg = KiteMinuteBarAggregator(start)
        with self.assertRaises(ValueError):
            agg.subscribe(range(1, MAX_TOKENS_PER_WS_CONNECTION + 2))

        agg.subscribe([101])
        agg.on_tick({"instrument_token": 101, "exchange_timestamp": start + dt.timedelta(seconds=5), "last_price": 100.0, "volume_traded": 500})
        agg.mark_disconnected(start + dt.timedelta(minutes=1))
        bars, err = agg.completed_bars(101, 0, start + dt.timedelta(minutes=1, seconds=5))
        self.assertEqual(bars, {})
        self.assertEqual(err, "stream_disconnected_or_gap")

    def test_strict_volume_and_exchange_watermark(self):
        agg = KiteMinuteBarAggregator(self.start, strict_feed=True)
        agg.subscribe([self.token])
        agg.on_tick(self.tick(-30, 300, 300))
        agg.on_tick(self.tick(1, 310, 10))
        agg.on_tick(self.tick(3, 330, 20, price=105))
        clock = self.start + dt.timedelta(seconds=62)
        self.assertEqual(agg.completed_bars(self.token, 0, clock)[1], "awaiting_exchange_watermark")
        agg.on_tick(self.tick(61, 330, 20, price=105, trade_delta=3))
        self.assertEqual(agg.completed_bars(self.token, 0, clock), ({0: [100, 105, 100, 105, 30]}, None))
        agg.on_tick(self.tick(62, 355, 10))
        self.assertEqual(agg.completed_bars(self.token, 0, clock)[1], "stream_disconnected_or_gap")

    def test_missing_baseline_and_late_closed_trade_fail_closed(self):
        agg = KiteMinuteBarAggregator(self.start, strict_feed=True)
        agg.subscribe([self.token])
        agg.on_tick(self.tick(1, 310, 10))
        self.assertEqual(agg.completed_bars(self.token, 0, self.start)[1], "stream_disconnected_or_gap")
        agg = KiteMinuteBarAggregator(self.start, strict_feed=True)
        agg.subscribe([self.token])
        agg.on_tick(self.tick(-30, 300, 300))
        agg.on_tick(self.tick(3, 310, 10))
        agg.on_tick(self.tick(61, 310, 10, trade_delta=3))
        agg.on_tick(self.tick(62, 320, 10, trade_delta=59))
        self.assertEqual(agg.completed_bars(self.token, 0, self.start)[1], "stream_disconnected_or_gap")

    def test_wire_full_subscribe_and_decode(self):
        auth = ("fixture-key", "fixture-token", 8)
        wire_tick = self.tick(-1, 300, 300, price=101.25)
        packet = self.packet(wire_tick)
        self.assertEqual(list(full_ticks(packet)), [wire_tick])
        with self.assertRaises(ValueError):
            list(full_ticks(packet[:-1]))
        socket = Mock()

        @contextmanager
        def connector(uri, **options):
            self.assertTrue(uri.startswith("wss://ws.kite.trade/?"))
            self.assertIsNone(options["proxy"])
            yield socket

        feed = KiteStream(auth, [self.token], self.start, session=lambda: auth,
                          now=lambda: self.start - dt.timedelta(milliseconds=100), connector=connector)
        socket.recv.side_effect = [packet, '{"type":"error","data":"private provider message"}']
        feed.start()
        feed._thread.join(timeout=2)
        feed.close()
        self.assertEqual([json.loads(call.args[0]) for call in socket.send.call_args_list], [
            {"a": "subscribe", "v": [self.token]}, {"a": "mode", "v": ["full", [self.token]]},
        ])
        self.assertTrue(feed.connected_once)
        self.assertEqual(feed.received_ticks, 1)
        self.assertEqual(feed.status, "kite_stream_provider_error")

    def test_shared_producer_and_process_lease(self):
        with TemporaryDirectory() as directory:
            hub = MarketDataHub(cache_dir=Path(directory))
            other = MarketDataHub(cache_dir=Path(directory))
            factory = Mock()
            with hub.opening_stream(8, "session", self.start, [self.token], factory) as long:
                with hub.opening_stream(8, "session", self.start, [self.token], factory) as hybrid:
                    self.assertIs(long, hybrid)
                long.close.assert_not_called()
                with self.assertRaisesRegex(RuntimeError, "another scanner process"):
                    with other.opening_stream(8, "session", self.start, [self.token], factory):
                        self.fail("Second producer acquired owned lease")
                with self.assertRaisesRegex(RuntimeError, "different session"):
                    with hub.opening_stream(9, "session", self.start, [self.token], factory):
                        self.fail("Other organization reused lease")
                factory.assert_called_once()
            long.close.assert_called_once()
