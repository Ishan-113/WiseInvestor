"""Tests for advisory WS watch pre-filter and deduplicated REST confirmation."""
import datetime as dt
import threading

from django.test import SimpleTestCase

from .hybrid_v55.watch_prefilter import (
    RestConfirmationQueue,
    conservative_quote_filter,
    order_with_advisory_ws,
)
from .v55 import paper


class WatchPrefilterTests(SimpleTestCase):
    def test_conservative_filter_has_zero_false_negatives_and_isolates_gaps(self):
        quotes = {
            "QUALIFY": {"last_price": 106.0, "volume": 150000, "ohlc": {"close": 100.0, "high": 107.0, "low": 101.0}},
            "LOW_PRICE": {"last_price": 99.0, "volume": 500000, "ohlc": {"close": 95.0, "high": 100.0, "low": 94.0}},
            "LOW_VOL": {"last_price": 106.0, "volume": 100000, "ohlc": {"close": 100.0, "high": 106.0, "low": 101.0}},
            "LOW_GAIN": {"last_price": 103.5, "volume": 500000, "ohlc": {"close": 100.0, "high": 103.9, "low": 100.0}},
            "ABOVE_CAP": {"last_price": 112.0, "volume": 500000, "ohlc": {"close": 100.0, "high": 115.0, "low": 110.5}},
            "EDGE_OK": {"last_price": 104.0, "volume": 100001, "ohlc": {"close": 100.0, "high": 104.0, "low": 100.0}},
            "MALFORMED": {"last_price": 106.0, "volume": float("nan"), "ohlc": {"close": 100.0, "high": 106.0}},
            "ZERO_HIGH": {"last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 0.0, "low": 0.0}},
            "NEG_VOL": {"last_price": 106.0, "volume": -1, "ohlc": {"close": 100.0, "high": 106.0, "low": 100.0}},
            "INVERTED": {"last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 102.0, "low": 105.0}},
        }
        gaps = {"STALE": "Quote older than 90 seconds"}
        res = conservative_quote_filter(quotes, gaps)
        self.assertEqual(res["watch"], ["EDGE_OK", "QUALIFY"])
        self.assertEqual(set(res["rejected"]), {"LOW_PRICE", "LOW_VOL", "LOW_GAIN", "ABOVE_CAP"})
        self.assertEqual(set(res["missing_or_stale"]), {"STALE", "MALFORMED", "ZERO_HIGH", "NEG_VOL", "INVERTED"})

    def test_pre_0930_quote_timestamp_stays_unresolved_not_rejected(self):
        opening_end = dt.datetime(2026, 12, 30, 9, 30, tzinfo=paper.IST)
        quotes = {
            "AT_0930": {
                "timestamp": opening_end.isoformat(),
                "last_price": 106.0, "volume": 200000,
                "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0},
            },
            "PRE_0930": {
                "timestamp": (opening_end - dt.timedelta(seconds=30)).isoformat(),
                "last_price": 99.0, "volume": 500,
                "ohlc": {"close": 100.0, "high": 99.5, "low": 98.0},
            },
            "NO_TS": {
                "last_price": 99.0, "volume": 500,
                "ohlc": {"close": 100.0, "high": 99.5, "low": 98.0},
            },
        }
        res = conservative_quote_filter(quotes, {}, opening_end=opening_end)
        self.assertEqual(res["watch"], ["AT_0930"])
        self.assertEqual(res["rejected"], {})
        self.assertEqual(res["missing_or_stale"]["PRE_0930"], "quote_timestamp_before_opening_end")
        self.assertEqual(res["missing_or_stale"]["NO_TS"], "missing_quote_timestamp")

    def test_advisory_ws_only_reorders_never_excludes(self):
        quotes = {
            "A": {"last_price": 105.0, "volume": 500000, "ohlc": {"close": 100.0}},
            "B": {"last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0}},
            "C": {"last_price": 103.0, "volume": 900000, "ohlc": {"close": 100.0}},
        }
        ordered = order_with_advisory_ws(["A", "B", "C"], quotes, {"B": 106.0, "C": 101.0})
        self.assertEqual(set(ordered), {"A", "B", "C"})
        self.assertEqual(ordered[0], "B")

    def test_partial_not_complete_and_retryable(self):
        start = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
        deadline = start + dt.timedelta(minutes=16, seconds=30)
        clock = [start + dt.timedelta(minutes=15, seconds=5)]
        attempt = [0]

        def fake_read(path, **params):
            attempt[0] += 1
            count = 2 if attempt[0] == 1 else 3
            return {"candles": [[(start + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 1000] for k in range(count)]}

        q = RestConfirmationQueue(now_fn=lambda: clock[0])
        r1 = q.confirm_opening(fake_read, ["SYM"], {"SYM": 1}, start, org_id=8, session_fp="s1", deadline=deadline)
        self.assertFalse(r1["complete"])
        self.assertEqual(r1["missing_bars"], ["SYM"])
        self.assertEqual(r1["confirmed"], {})

        # Retry MUST re-fetch (partial was NOT cached) and succeed cleanly
        r2 = q.confirm_opening(fake_read, ["SYM"], {"SYM": 1}, start, org_id=8, session_fp="s1", deadline=deadline)
        self.assertTrue(r2["complete"])
        self.assertEqual(r2["requests_made"], 1)
        self.assertEqual(attempt[0], 2)

        # Returned cached bars must be deep-copied (mutation cannot leak)
        r2["confirmed"]["SYM"][0][3] = 9999.0
        r3 = q.confirm_opening(fake_read, ["SYM"], {"SYM": 1}, start, org_id=8, session_fp="s1", deadline=deadline)
        self.assertEqual(r3["cache_hits"], 1)
        self.assertEqual(r3["confirmed"]["SYM"][0][3], 101.0)

    def test_cache_identity_isolates_org_session_and_token(self):
        start = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
        deadline = start + dt.timedelta(minutes=16, seconds=30)
        clock = [start + dt.timedelta(minutes=15, seconds=5)]
        calls = []

        def fake_read(path, **params):
            calls.append(path)
            return {"candles": [[(start + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 1000] for k in range(3)]}

        q = RestConfirmationQueue(now_fn=lambda: clock[0])
        q.confirm_opening(fake_read, ["SYM"], {"SYM": 1}, start, org_id=8, session_fp="fpA", deadline=deadline)
        q.confirm_opening(fake_read, ["SYM"], {"SYM": 1}, start, org_id=9, session_fp="fpA", deadline=deadline)
        q.confirm_opening(fake_read, ["SYM"], {"SYM": 1}, start, org_id=8, session_fp="fpB", deadline=deadline)
        q.confirm_opening(fake_read, ["SYM"], {"SYM": 2}, start, org_id=8, session_fp="fpA", deadline=deadline)
        self.assertEqual(len(calls), 4)

    def test_concurrent_consumers_single_flight_and_late_response_rejected(self):
        start = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
        deadline = start + dt.timedelta(minutes=16, seconds=30)
        clock = [start + dt.timedelta(minutes=15, seconds=5)]
        entered = threading.Event()
        release = threading.Event()
        calls = []

        def slow_read(path, **params):
            calls.append(path)
            entered.set()
            release.wait(timeout=5)
            return {"candles": [[(start + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 1000] for k in range(3)]}

        q = RestConfirmationQueue(now_fn=lambda: clock[0])
        results = {}

        def run(name):
            results[name] = q.confirm_opening(slow_read, ["SYM"], {"SYM": 1}, start, org_id=8, session_fp="fp", deadline=deadline)

        t1 = threading.Thread(target=run, args=("a",))
        t2 = threading.Thread(target=run, args=("b",))
        t1.start()
        self.assertTrue(entered.wait(timeout=5))
        t2.start()
        threading.Event().wait(0.05)
        release.set()
        t1.join(timeout=5)
        t2.join(timeout=5)

        self.assertEqual(len(calls), 1)
        self.assertTrue(results["a"]["complete"])
        self.assertTrue(results["b"]["complete"])
        self.assertEqual(results["a"]["cache_hits"] + results["b"]["cache_hits"], 1)

        # Late response arriving after deadline must NOT be accepted or cached
        def late_read(path, **params):
            clock[0] = deadline + dt.timedelta(seconds=2)
            return {"candles": [[(start + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 1000] for k in range(3)]}

        late_out = q.confirm_opening(late_read, ["LATE"], {"LATE": 99}, start, org_id=8, session_fp="fp", deadline=deadline)
        self.assertFalse(late_out["complete"])
        self.assertEqual(late_out["late_responses"], ["LATE"])
        self.assertEqual(late_out["unresolved"], ["LATE"])
        self.assertEqual(late_out["confirmed"], {})

    def test_19_50_300_candidate_deadline_accounting(self):
        start = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
        deadline = start + dt.timedelta(minutes=16, seconds=30)

        for n, expect_complete in ((19, True), (50, True), (300, False)):
            clock = [start + dt.timedelta(minutes=15, seconds=0)]
            syms = [f"S{i:03d}" for i in range(n)]
            tokens = {s: i + 1 for i, s in enumerate(syms)}

            def fake_read(path, **params):
                clock[0] += dt.timedelta(seconds=0.894)
                return {"candles": [[(start + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 1000] for k in range(3)]}

            q = RestConfirmationQueue(now_fn=lambda: clock[0])
            res = q.confirm_opening(fake_read, syms, tokens, start, org_id=8, session_fp="fp", deadline=deadline)
            self.assertEqual(res["complete"], expect_complete, f"n={n}")
            self.assertEqual(len(res["confirmed"]) + len(res["unresolved"]), n)
            if not expect_complete:
                self.assertGreater(len(res["unresolved"]), 190)
                self.assertLessEqual(res["requests_made"], 101)
