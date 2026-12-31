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

    def test_bounded_post_opening_refresh_separates_quiet_from_stale_and_recovers(self):
        from .hybrid_v55.watch_prefilter import bounded_post_opening_refresh

        oe = dt.datetime(2026, 12, 30, 9, 30, tzinfo=paper.IST)
        clock = oe + dt.timedelta(seconds=20)
        deadline = oe + dt.timedelta(seconds=60)
        quotes = {
            "RECOVER": {"timestamp": (oe - dt.timedelta(seconds=10)).isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}},
            "QUIET": {"timestamp": (oe - dt.timedelta(seconds=20)).isoformat(), "last_price": 100.0, "volume": 500, "ohlc": {"close": 100.0, "high": 100.0, "low": 100.0}},
            "FRESH": {"timestamp": clock.isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}},
        }
        gaps = {"STALE": "Quote older than 90 seconds"}

        def fake_read(which, i=None, **kwargs):
            return {
                "NSE:RECOVER": {"timestamp": clock.isoformat(), "last_price": 106.0, "volume": 210000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}},
                "NSE:QUIET": {"timestamp": (oe - dt.timedelta(seconds=20)).isoformat(), "last_price": 100.0, "volume": 500, "ohlc": {"close": 100.0, "high": 100.0, "low": 100.0}},
                "NSE:STALE": {"timestamp": (clock - dt.timedelta(seconds=180)).isoformat(), "last_price": 100.0, "volume": 500, "ohlc": {"close": 100.0, "high": 100.0, "low": 100.0}},
            }

        out = bounded_post_opening_refresh(
            fake_read, quotes, gaps, oe, deadline=deadline, max_batches=1, batch_size=300, now_fn=lambda: clock
        )
        self.assertEqual(out["recovered"], ["RECOVER"])
        self.assertEqual(out["still_pre_0930_quiet"], ["QUIET"])
        self.assertEqual(out["still_stale_or_missing"], ["STALE"])
        self.assertIn("RECOVER", out["prefilter"]["watch"])
        self.assertIn("FRESH", out["prefilter"]["watch"])
        self.assertEqual(out["prefilter"]["rejected"], {})

    def test_shared_confirmation_queue_deduplicates_across_long_and_hybrid(self):
        from .hybrid_v55.watch_prefilter import shared_confirmation_queue

        start = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
        deadline = start + dt.timedelta(minutes=24, seconds=59)
        calls = []

        def fake_read(path, **params):
            calls.append(path)
            return {"candles": [[(start + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 1000] for k in range(3)]}

        q = shared_confirmation_queue()
        q._cache.clear()
        orig_now = paper.now
        paper.now = lambda: start + dt.timedelta(minutes=15, seconds=5)
        try:
            r_long = q.confirm_opening(fake_read, ["DEDUP"], {"DEDUP": 77}, start, org_id=8, session_fp="shared-fp", deadline=deadline)
            r_hyb = q.confirm_opening(fake_read, ["DEDUP"], {"DEDUP": 77}, start, org_id=8, session_fp="shared-fp", deadline=deadline)
        finally:
            paper.now = orig_now
            q._cache.clear()
        self.assertEqual(len(calls), 1)
        self.assertTrue(r_long["complete"])
        self.assertTrue(r_hyb["complete"])
        self.assertEqual(r_hyb["cache_hits"], 1)

    def test_shared_opening_snapshot_runs_refresh_once_and_reuses_across_long_and_hybrid(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from django.test import override_settings
        from .hybrid_v55 import forward
        from .hybrid_v55.watch_prefilter import shared_confirmation_queue
        from .shared_market_data import MarketDataHub

        start = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
        opening_end = start + dt.timedelta(minutes=15)  # 09:30:00
        clock = [opening_end + dt.timedelta(seconds=5)]  # 09:30:05
        symbols = ["PRECLOSE", "RECOVER", "STALE", "WATCH"]
        tokens = {s: idx + 1 for idx, s in enumerate(symbols)}

        quote_calls = []
        hist_calls = []
        refresh_round = [False]

        def raw_read(path, **params):
            if path == "quote":
                batch = list(params["i"])
                quote_calls.append(batch)
                out = {}
                for name in batch:
                    s = name[4:]
                    if s == "WATCH":
                        out[name] = {"timestamp": clock[0].isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}
                    elif s == "PRECLOSE":
                        out[name] = {"timestamp": (opening_end - dt.timedelta(seconds=10)).isoformat(), "last_price": 50.0, "volume": 1000, "ohlc": {"close": 100.0, "high": 51.0, "low": 49.0}}
                    elif s == "RECOVER":
                        ts = clock[0] if refresh_round[0] else (opening_end - dt.timedelta(seconds=5))
                        out[name] = {"timestamp": ts.isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}
                    elif s == "STALE":
                        out[name] = {"timestamp": (clock[0] - dt.timedelta(seconds=180)).isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}
                if len(batch) == len(symbols) and not refresh_round[0]:
                    refresh_round[0] = True
                return out
            if path.startswith("instruments/historical/"):
                hist_calls.append(path)
                parts = path.split("/")
                interval = parts[-1]
                if interval == "5minute":
                    return {"candles": [[(start + dt.timedelta(minutes=5 * k)).isoformat(), 101.0, 107.0, 100.0, 106.0, 120000] for k in range(3)]}
                return {"candles": []}
            raise AssertionError(f"Unexpected path: {path}")

        def attach_hub(fn, hub, org_id, sess_fp):
            fn._shared_hub = hub
            fn._shared_org_id = org_id
            fn._shared_session_fp = sess_fp
            return fn

        q = shared_confirmation_queue()
        q._cache.clear()
        with tempfile.TemporaryDirectory() as tmp:
            hub = MarketDataHub(cache_dir=Path(tmp) / "hub")
            long_read = attach_hub(lambda path, **p: raw_read(path, **p), hub, 8, "sess-8")
            hyb_read = attach_hub(lambda path, **p: raw_read(path, **p), hub, 8, "sess-8")
            long_progress = []
            hyb_progress = []

            def fake_wait(s, m):
                return None

            with patch.object(paper, "now", side_effect=lambda: clock[0]), \
                 patch.object(paper, "wait", side_effect=fake_wait):
                try:
                    paper._scan_market(
                        long_read,
                        start,
                        tokens,
                        symbols,
                        100000,
                        Path(tmp) / "long.json",
                        lambda msg, **kw: long_progress.append((msg, kw)),
                        None,
                        None,
                        {s: "01-Jan-2020" for s in symbols},
                    )
                except ValueError:
                    pass
                long_quote_calls = len(quote_calls)
                self.assertEqual(long_quote_calls, 3)  # 1 startup probe + 1 initial batch + 1 bounded post-opening refresh
                reconciled = next(kw for msg, kw in long_progress if msg == "Opening quotes reconciled")
                self.assertEqual(reconciled["missing_quotes"], 2)  # PRECLOSE + STALE unresolved
                self.assertTrue(reconciled["quote_diagnostics"]["post_opening_refresh"])
                self.assertEqual(reconciled["quote_diagnostics"]["recovered_count"], 1)
                self.assertEqual(reconciled["quote_diagnostics"]["still_pre_0930_quiet"], ["PRECLOSE"])
                self.assertEqual(reconciled["quote_diagnostics"]["still_stale_or_missing"], ["STALE"])
                snap = hub.get_opening_snapshot(8, "sess-8", start.date())
                self.assertEqual(set(snap["quotes"]), {"WATCH", "RECOVER"})
                self.assertEqual(set(snap["gaps"]), {"PRECLOSE", "STALE"})
                self.assertFalse(set(snap["quotes"]) & set(snap["gaps"]))
                self.assertEqual(snap["fresh"] + snap["missing"], snap["attempted"])
                saved_journal = Path(tmp) / "long.json"
                if saved_journal.exists():
                    import json
                    doc = json.loads(saved_journal.read_text())
                    stage_by_sym = {
                        sym: stage
                        for stage, _reason, names in doc["scanner"]["groups"]
                        for sym in names
                    }
                    self.assertEqual(stage_by_sym["PRECLOSE"], "Data gap")
                    self.assertEqual(stage_by_sym["STALE"], "Data gap")

                # Verify Hybrid reuses the exact immutable recovered snapshot & queue cache
                long_hist_calls = len(hist_calls)
                with override_settings(
                    HYBRID_OWNER_PREVIEW_ENABLED=True,
                    HYBRID_KITE_PIPELINE_ENABLED=False,
                    HYBRID_TRADE_REVIEW_ENABLED=False,
                ), patch.object(forward, "_kite_feature_observations", return_value=iter(())):
                    gen = forward._opening_observations(
                        8,
                        start,
                        lambda msg, **kw: hyb_progress.append((msg, kw)),
                        lambda: None,
                        lambda: None,
                        hyb_read,
                        hyb_read,
                        tokens,
                        symbols,
                        {"mapped": tokens, "missing_from_kite": [], "listing_dates": {s: dt.date(2020, 1, 1) for s in symbols}},
                        lambda: False,
                        lambda: True,
                        None,
                    )
                    list(gen)
                self.assertEqual(len(quote_calls), long_quote_calls)  # ZERO duplicate quote requests
                self.assertEqual(len(hist_calls), long_hist_calls)    # ZERO duplicate opening REST confirmations
                fresh_msg = next(kw for msg, kw in hyb_progress if msg == "Opening quote freshness checked (incomplete universe preview)")
                self.assertEqual(fresh_msg["missing_or_stale"], 2)
                self.assertEqual(fresh_msg["recovered_quotes"], 1)
                q._cache.clear()

    def test_opening_confirmation_deadline_093130_distinct_from_0940(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from django.test import override_settings
        from .hybrid_v55 import forward
        from .hybrid_v55.watch_prefilter import shared_confirmation_queue
        from .shared_market_data import MarketDataHub

        start = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
        after_confirm_deadline = start + dt.timedelta(minutes=16, seconds=31)  # 09:31:31 IST (< 09:40!)
        symbols = ["WATCH"]
        tokens = {"WATCH": 101}
        hist_calls = []
        quote_calls = []

        def raw_read(path, **params):
            if path == "quote":
                quote_calls.append(path)
                return {
                    "NSE:WATCH": {
                        "timestamp": after_confirm_deadline.isoformat(),
                        "last_price": 106.0,
                        "volume": 200000,
                        "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0},
                    }
                }
            hist_calls.append(path)
            return {"candles": []}

        q = shared_confirmation_queue()
        q._cache.clear()
        with tempfile.TemporaryDirectory() as tmp:
            hub = MarketDataHub(cache_dir=Path(tmp) / "hub")
            read = lambda path, **p: raw_read(path, **p)
            read._shared_hub = hub
            read._shared_org_id = 8
            read._shared_session_fp = "sess-dl"
            hyb_progress = []

            with patch.object(paper, "now", return_value=after_confirm_deadline), \
                 patch.object(paper, "offset", return_value=16.5), \
                 patch.object(forward, "_kite_feature_observations", return_value=iter(())), \
                 override_settings(
                     HYBRID_OWNER_PREVIEW_ENABLED=True,
                     HYBRID_KITE_PIPELINE_ENABLED=False,
                     HYBRID_TRADE_REVIEW_ENABLED=False,
                 ):
                with self.assertRaisesRegex(forward.Blocked, "Missing or stale quotes"):
                    list(forward._opening_observations(
                    8,
                    start,
                    lambda msg, **kw: hyb_progress.append((msg, kw)),
                    lambda: None,
                    lambda: None,
                    read,
                    read,
                    tokens,
                    symbols,
                    {"mapped": tokens, "missing_from_kite": [], "listing_dates": {"WATCH": dt.date(2020, 1, 1)}},
                    lambda: False,
                    lambda: True,
                    None,
                ))
            self.assertEqual(hist_calls, [])
            self.assertEqual(quote_calls, [])
        q._cache.clear()

    def test_bounded_refresh_829_budget_accounting(self):
        from .hybrid_v55.watch_prefilter import bounded_post_opening_refresh

        oe = dt.datetime(2026, 12, 30, 9, 30, tzinfo=paper.IST)
        clock = oe + dt.timedelta(seconds=10)
        deadline = oe + dt.timedelta(seconds=50)
        quotes = {}
        gaps = {}
        # Exact 2026-12-30 partition: 19 watch, 1625 rejected, 829 missing_or_stale (650 pre-09:30 + 177 stale + 2 invalid)
        for i in range(19):
            quotes[f"W{i:03d}"] = {"timestamp": clock.isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}
        for i in range(1625):
            quotes[f"R{i:04d}"] = {"timestamp": clock.isoformat(), "last_price": 50.0, "volume": 50000, "ohlc": {"close": 100.0, "high": 55.0, "low": 49.0}}
        for i in range(650):
            quotes[f"P{i:03d}"] = {"timestamp": (oe - dt.timedelta(seconds=15)).isoformat(), "last_price": 102.0, "volume": 50000, "ohlc": {"close": 100.0, "high": 103.0, "low": 100.0}}
        for i in range(177):
            gaps[f"S{i:03d}"] = "Quote older than 90 seconds"
        for i in range(2):
            gaps[f"I{i:03d}"] = "invalid_quote_values"

        recover_set = {f"P{i:03d}" for i in range(100)}

        def fake_read(which, i=None, **kwargs):
            resp = {}
            for name in i:
                s = name[4:]
                if s in recover_set:
                    resp[name] = {"timestamp": clock.isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}
                elif s.startswith("P"):
                    resp[name] = quotes[s]
                else:
                    resp[name] = {"timestamp": (clock - dt.timedelta(seconds=180)).isoformat(), "last_price": 100.0, "volume": 100, "ohlc": {"close": 100.0, "high": 100.0, "low": 100.0}}
            return resp

        out = bounded_post_opening_refresh(
            fake_read, quotes, gaps, oe, deadline=deadline, max_batches=2, batch_size=300, now_fn=lambda: clock
        )
        self.assertEqual(len(out["attempted"]), 600)
        self.assertEqual(len(out["not_attempted"]), 229)
        self.assertEqual(len(out["recovered"]), 100)
        self.assertEqual(len(out["still_pre_0930_quiet"]), 550)
        self.assertEqual(len(out["still_stale_or_missing"]), 179)
        self.assertEqual(len(out["prefilter"]["rejected"]), 1625)
        self.assertEqual(len(out["prefilter"]["watch"]), 119)
        self.assertEqual(len(out["prefilter"]["missing_or_stale"]), 729)

    def test_late_refresh_response_and_tenant_scope_isolation(self):
        from .hybrid_v55.watch_prefilter import bounded_post_opening_refresh, shared_confirmation_queue

        oe = dt.datetime(2026, 12, 30, 9, 30, tzinfo=paper.IST)
        t = [oe + dt.timedelta(seconds=5)]
        deadline = oe + dt.timedelta(seconds=10)
        quotes = {"LATE": {"timestamp": (oe - dt.timedelta(seconds=5)).isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}}

        def late_read(which, i=None, **kwargs):
            t[0] = deadline + dt.timedelta(seconds=2)
            return {"NSE:LATE": {"timestamp": t[0].isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}}

        out = bounded_post_opening_refresh(
            late_read, quotes, {}, oe, deadline=deadline, max_batches=1, batch_size=300, now_fn=lambda: t[0]
        )
        self.assertEqual(out["recovered"], [])
        self.assertEqual(out["late_responses"], ["LATE"])
        self.assertEqual(out["still_pre_0930_quiet"], ["LATE"])
        self.assertEqual(out["prefilter"]["rejected"], {})

        # Tenant isolation on shared queue
        start = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
        dl = start + dt.timedelta(minutes=16, seconds=30)
        calls = []

        def hist_read(path, **params):
            calls.append(path)
            return {"candles": [[(start + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 1000] for k in range(3)]}

        q = shared_confirmation_queue()
        q._cache.clear()
        orig_now = paper.now
        paper.now = lambda: start + dt.timedelta(minutes=15, seconds=5)
        try:
            q.confirm_opening(hist_read, ["ISO"], {"ISO": 88}, start, org_id=8, session_fp="fp-a", deadline=dl)
            q.confirm_opening(hist_read, ["ISO"], {"ISO": 88}, start, org_id=9, session_fp="fp-a", deadline=dl)
            q.confirm_opening(hist_read, ["ISO"], {"ISO": 88}, start, org_id=8, session_fp="fp-b", deadline=dl)
        finally:
            paper.now = orig_now
            q._cache.clear()
        self.assertEqual(len(calls), 3)

    def test_end_of_session_and_dec31_next_day_lifecycle(self):
        import json
        import tempfile
        from pathlib import Path
        from .hybrid_v55 import sessions
        from .hybrid_v55.watch_prefilter import RestConfirmationQueue
        from .shared_market_data import MarketDataHub

        # 1. Dec 31 calendar includes completed Dec 30 session.
        dec31_sessions = sessions.historical_sessions(dt.date(2026, 12, 31))
        self.assertIn(dt.date(2026, 12, 30), dec31_sessions)
        self.assertEqual(max(dec31_sessions), dt.date(2026, 12, 30))

        # 2. Prior-day journal preserved; clean next-day start inherits balance.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "8"
            folder.mkdir()
            (folder / "2026-12-30.json").write_text(
                json.dumps({"complete": True, "balance": 102500.5}), encoding="utf-8"
            )
            self.assertEqual(paper.prior_session_balance(folder, dt.date(2026, 12, 31)), 102500.5)

            # 3. Session rotation isolates MarketDataHub opening snapshots.
            hub = MarketDataHub(cache_dir=Path(tmp) / "hub")
            hub.publish_opening_snapshot(
                org_id=8,
                session_fp="sess-dec30",
                day=dt.date(2026, 12, 30),
                quotes={"WATCH": {"timestamp": "2026-12-30T09:30:05+05:30"}},
                gaps={},
                diagnostics={"recovered_count": 0},
                attempted=1,
            )
            self.assertIsNotNone(hub.get_opening_snapshot(8, "sess-dec30", dt.date(2026, 12, 30)))
            self.assertIsNone(hub.get_opening_snapshot(8, "sess-dec31", dt.date(2026, 12, 30)))
            self.assertIsNone(hub.get_opening_snapshot(8, "sess-dec30", dt.date(2026, 12, 31)))

        # 4. Cancelled/expired request releases inflight slot and remains retryable.
        start = dt.datetime(2026, 12, 31, 9, 15, tzinfo=paper.IST)
        clock = start + dt.timedelta(minutes=15, seconds=5)
        dl = start + dt.timedelta(minutes=16, seconds=30)
        q = RestConfirmationQueue(now_fn=lambda: clock)
        attempt = [0]

        def fail_then_ok(path, **params):
            attempt[0] += 1
            if attempt[0] == 1:
                raise RuntimeError("Kite session expired")
            return {"candles": [[(start + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 1000] for k in range(3)]}

        first = q.confirm_opening(fail_then_ok, ["RETRY"], {"RETRY": 55}, start, org_id=8, session_fp="sess-dec31", deadline=dl)
        self.assertFalse(first["complete"])
        self.assertEqual(first["unresolved"], ["RETRY"])
        self.assertEqual(first["errors"]["RETRY"], "RuntimeError")
        self.assertEqual(q._inflight, {})
        second = q.confirm_opening(fail_then_ok, ["RETRY"], {"RETRY": 55}, start, org_id=8, session_fp="sess-dec31", deadline=dl)
        self.assertTrue(second["complete"])
        self.assertEqual(attempt[0], 2)

    def test_iter_quote_batches_caps_at_500_and_url_limit_without_drops_or_dups(self):
        from urllib.parse import urlencode
        from .hybrid_v55.watch_prefilter import KITE_QUOTE_MAX_BATCH, MAX_QUOTE_URL_BYTES, iter_quote_batches

        # Mix of realistic short & long NSE symbols (up to 16 chars)
        symbols = [f"LONGEXSYM{i:04d}" if i % 3 == 0 else f"SYM{i:04d}" for i in range(2473)]
        batches = iter_quote_batches(symbols, batch_size=999)  # clamped to 500
        flat = [s for b in batches for s in b]
        self.assertEqual(flat, symbols)  # exact order, zero drops, zero duplicates
        for b in batches:
            self.assertLessEqual(len(b), KITE_QUOTE_MAX_BATCH)
            url = "https://api.kite.trade/quote?" + urlencode([("i", "NSE:" + s) for s in b])
            self.assertLessEqual(len(url), MAX_QUOTE_URL_BYTES)
        # 2,473 symbols must need fewer than the old 9 batches
        self.assertLessEqual(len(batches), 6)

    def test_refresh_500_attempts_all_829_and_keeps_sets_disjoint(self):
        from .hybrid_v55.watch_prefilter import KITE_QUOTE_MAX_BATCH, bounded_post_opening_refresh

        oe = dt.datetime(2026, 12, 30, 9, 30, tzinfo=paper.IST)
        clock = oe + dt.timedelta(seconds=20)
        deadline = oe + dt.timedelta(seconds=55)
        quotes, gaps = {}, {}
        for i in range(19):
            quotes[f"W{i:03d}"] = {"timestamp": clock.isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}
        for i in range(1625):
            quotes[f"R{i:04d}"] = {"timestamp": clock.isoformat(), "last_price": 50.0, "volume": 50000, "ohlc": {"close": 100.0, "high": 55.0, "low": 49.0}}
        for i in range(650):
            quotes[f"P{i:03d}"] = {"timestamp": (oe - dt.timedelta(seconds=15)).isoformat(), "last_price": 102.0, "volume": 50000, "ohlc": {"close": 100.0, "high": 103.0, "low": 100.0}}
        for i in range(177):
            gaps[f"S{i:03d}"] = "Quote older than 90 seconds"
        for i in range(2):
            gaps[f"I{i:03d}"] = "invalid_quote_values"

        recover_set = {f"P{i:03d}" for i in range(120)} | {f"S{i:03d}" for i in range(15)}
        batch_sizes_seen = []

        def fake_read(which, i=None, **kw):
            batch_sizes_seen.append(len(i))
            out = {}
            for name in i:
                s = name[4:]
                if s in recover_set:
                    out[name] = {"timestamp": clock.isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}
                elif s.startswith("P"):
                    out[name] = quotes[s]
                elif s.startswith("S"):
                    out[name] = {"timestamp": (clock - dt.timedelta(seconds=180)).isoformat(), "last_price": 100.0, "volume": 100, "ohlc": {"close": 100.0, "high": 100.0, "low": 100.0}}
                else:
                    out[name] = {"timestamp": clock.isoformat(), "last_price": -1.0, "volume": -1, "ohlc": {"close": 0.0, "high": 0.0, "low": 0.0}}
            return out

        res = bounded_post_opening_refresh(
            fake_read, quotes, gaps, oe, deadline=deadline, max_batches=2, batch_size=KITE_QUOTE_MAX_BATCH, now_fn=lambda: clock
        )
        self.assertEqual(len(batch_sizes_seen), 2)
        self.assertTrue(all(n <= KITE_QUOTE_MAX_BATCH for n in batch_sizes_seen))
        self.assertEqual(len(res["attempted"]), 829)
        self.assertEqual(res["not_attempted"], [])
        self.assertEqual(len(res["recovered"]), 135)
        w = set(res["prefilter"]["watch"])
        r = set(res["prefilter"]["rejected"])
        m = set(res["prefilter"]["missing_or_stale"])
        all_syms = set(quotes) | set(gaps)
        self.assertEqual(w | r | m, all_syms)
        self.assertEqual(w & r, set())
        self.assertEqual(w & m, set())
        self.assertEqual(r & m, set())

    def test_500_batch_falls_back_once_to_300_on_provider_error(self):
        from .hybrid_v55.watch_prefilter import KITE_QUOTE_MAX_BATCH, QUOTE_FALLBACK_BATCH, bounded_post_opening_refresh

        oe = dt.datetime(2026, 12, 30, 9, 30, tzinfo=paper.IST)
        clock = oe + dt.timedelta(seconds=15)
        deadline = oe + dt.timedelta(seconds=55)
        quotes = {
            f"SYM{i:03d}": {"timestamp": (oe - dt.timedelta(seconds=10)).isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}
            for i in range(420)
        }
        seen_sizes = []

        def flaky_read(which, i=None, **kw):
            seen_sizes.append(len(i))
            if len(i) > QUOTE_FALLBACK_BATCH:
                raise RuntimeError("HTTP 414 URI Too Long")
            return {
                name: {"timestamp": clock.isoformat(), "last_price": 106.0, "volume": 200000, "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0}}
                for name in i
            }

        res = bounded_post_opening_refresh(
            flaky_read, quotes, {}, oe, deadline=deadline, max_batches=1, batch_size=KITE_QUOTE_MAX_BATCH, now_fn=lambda: clock
        )
        self.assertEqual(seen_sizes, [420, 300, 120])
        self.assertEqual(res["fallbacks_used"], 1)
        self.assertEqual(len(res["recovered"]), 420)
        self.assertEqual(res["prefilter"]["missing_or_stale"], {})
        self.assertEqual(res["not_attempted"], [])


    def test_independent_expired_and_failed_refresh_accounting(self):
        from .hybrid_v55.watch_prefilter import bounded_post_opening_refresh
        oe = dt.datetime(2026,12,30,9,30,tzinfo=paper.IST)
        deadline = oe + dt.timedelta(seconds=55)
        candidates = {f"S{i:03d}": "missing" for i in range(420)}
        calls=[]
        clock=[deadline]
        def read(path, i=None, **kw):
            calls.append(len(i))
            raise RuntimeError("Kite data HTTP 414" if len(calls)==1 else "Kite data HTTP 429")
        r=bounded_post_opening_refresh(read, {}, candidates, oe, deadline=deadline,max_batches=1,now_fn=lambda:clock[0])
        self.assertEqual(calls,[])
        self.assertEqual(set(r["not_attempted"]),set(candidates))
        clock[0]=oe+dt.timedelta(seconds=10)
        r=bounded_post_opening_refresh(read, {}, candidates, oe, deadline=deadline,max_batches=1,now_fn=lambda:clock[0])
        self.assertEqual(calls,[420,300])
        self.assertEqual(set(r["attempted"]),set(candidates))
        self.assertEqual(r["not_attempted"],[])
        self.assertEqual(set(r["prefilter"]["missing_or_stale"]),set(candidates))

    def test_independent_non_size_errors_never_split_initial_or_refresh(self):
        import requests
        from unittest.mock import patch
        from .hybrid_v55.watch_prefilter import bounded_post_opening_refresh
        start=dt.datetime(2026,12,30,9,15,tzinfo=paper.IST)
        oe=start+dt.timedelta(minutes=15)
        clock=oe+dt.timedelta(seconds=5)
        symbols=[f"S{i:03d}" for i in range(420)]
        for err in (RuntimeError("Kite data HTTP 403"),RuntimeError("Kite data HTTP 429"),requests.Timeout("timeout"),ValueError("Malformed envelope")):
            calls=[]
            def read(path,i=None,**kw):
                calls.append(len(i))
                raise err
            with self.subTest(type=type(err).__name__,error=str(err)):
                with patch.object(paper,"now",return_value=clock):
                    if isinstance(err, (requests.Timeout, RuntimeError)) and "403" not in str(err):
                        valid, gaps, report = paper.collect_opening_quotes(read,symbols,start,lambda *a,**kw:None)
                        self.assertEqual(valid, {})
                        self.assertEqual(set(gaps), set(symbols))
                        self.assertEqual(report["remaining_count"], len(symbols))
                        self.assertTrue(all(size == 420 for size in calls))
                    else:
                        with self.assertRaises(type(err)):
                            paper.collect_opening_quotes(read,symbols,start,lambda *a,**kw:None)
                        self.assertEqual(calls,[420])
                calls.clear()
                r=bounded_post_opening_refresh(read, {}, {s:"missing" for s in symbols}, oe, deadline=oe+dt.timedelta(seconds=55),max_batches=1,now_fn=lambda:clock)
                self.assertEqual(calls,[420])
                self.assertEqual(r["fallbacks_used"],0)

    def test_independent_late_initial_and_oversize_url_block(self):
        from unittest.mock import patch
        from .hybrid_v55.watch_prefilter import iter_quote_batches
        start=dt.datetime(2026,12,30,9,15,tzinfo=paper.IST)
        clock=[start+dt.timedelta(minutes=15,seconds=5)]
        calls=[]
        def read(path,i=None,**kw):
            calls.append(kw["_retry_deadline"])
            clock[0]=start+dt.timedelta(minutes=16,seconds=1)
            return {"NSE:S":{"timestamp":clock[0].isoformat(),"last_price":106.,"volume":200000,"ohlc":{"close":100.,"high":107.,"low":100.}}}
        with patch.object(paper,"now",side_effect=lambda:clock[0]):
            valid, gaps, _ = paper.collect_opening_quotes(read,["S"],start,lambda *a,**kw:None)
        self.assertEqual(valid, {})
        self.assertEqual(gaps, {"S": "late_opening_response"})
        self.assertEqual(calls,[start+dt.timedelta(minutes=16)])
        with self.assertRaisesRegex(ValueError,"Single instrument"):
            iter_quote_batches(["x"*9000])
        with self.assertRaisesRegex(ValueError,"Single instrument"):
            iter_quote_batches(["x"*200],max_url_bytes=80)

    def test_independent_fallback_physical_budget_and_partition(self):
        from .hybrid_v55.watch_prefilter import bounded_post_opening_refresh
        oe=dt.datetime(2026,12,30,9,30,tzinfo=paper.IST)
        clock=oe+dt.timedelta(seconds=5)
        calls=[]
        names=[f"S{i:04d}" for i in range(1000)]
        def read(path,i=None,**kw):
            calls.append(len(i))
            if len(i)>300:
                raise RuntimeError("Kite data HTTP 414")
            return {s:{"timestamp":clock.isoformat(),"last_price":106.,"volume":200000,"ohlc":{"close":100.,"high":107.,"low":100.}} for s in i}
        r=bounded_post_opening_refresh(read,{}, {s:"missing" for s in names},oe,deadline=oe+dt.timedelta(seconds=55),max_batches=2,now_fn=lambda:clock)
        self.assertEqual(calls,[500,300,200,300])
        a=set(r["attempted"]);n=set(r["not_attempted"])
        self.assertFalse(a&n)
        self.assertEqual(a|n,set(names))
        self.assertEqual(len(n),200)
        self.assertEqual(len(r["recovered"]),800)

    def test_independent_actual_reader_429_retry_not_multiplied_and_full_success(self):
        from unittest.mock import patch
        from .shared_market_data import MarketDataHub
        from urllib.parse import urlencode
        start=dt.datetime(2026,12,30,9,15,tzinfo=paper.IST)
        clock=start+dt.timedelta(minutes=15,seconds=5)
        names=[f"LONGEXSYM{i:04d}" if i%3==0 else f"SYM{i:04d}" for i in range(2473)]
        requests_seen=[]
        class MockLimiter:
            def acquire(self,*args,**kw):
                assert kw["retry_deadline"] == start+dt.timedelta(minutes=16)
        class Response:
            def __init__(self, code, symbols):
                self.status_code=code
                self.symbols=symbols
            def json(self):
                return {"status":"success","data":{s:{"timestamp":clock.isoformat(),"last_price":106.,"volume":200000,"ohlc":{"close":100.,"high":107.,"low":100.}} for s in self.symbols}}
        status=[429]
        def fetch(url, **kw):
            self.assertEqual(url,"https://api.kite.trade/quote")
            self.assertFalse(kw["allow_redirects"])
            batch=kw["params"]["i"]
            requests_seen.append(batch)
            self.assertLessEqual(len(url+"?"+urlencode([("i",s) for s in batch])),8000)
            return Response(status[0],batch)
        with patch("apps.marketdata.local_kite_quotes.read_local_kite_session",return_value=("mock-key","mock-token")), patch.object(paper.requests,"get",side_effect=fetch), patch.object(paper,"now",return_value=clock), patch.object(paper.time,"sleep"):
            hub=MarketDataHub(rate_limiter=MockLimiter())
            read=paper.connect(8,hub=hub)
            failed_quotes, failed_gaps, _ = paper.collect_opening_quotes(read,names[:420],start,lambda *a,**kw:None)
            self.assertEqual(failed_quotes, {})
            self.assertEqual(set(failed_gaps), set(names[:420]))
            self.assertEqual([len(x) for x in requests_seen],[420,420,420])
            requests_seen.clear()
            status[0]=200
            v,g,d=paper.collect_opening_quotes(read,names,start,lambda *a,**kw:None)
            self.assertLessEqual(len(requests_seen),6)
            self.assertEqual([s[4:] for b in requests_seen for s in b],names)
            self.assertEqual(set(v),set(names))
            self.assertEqual(g,{})
            # Reuse through the very same shared acquisition entry point, no duplicate provider read.
            count=len(requests_seen)
            paper.collect_opening_quotes(read,names,start,lambda *a,**kw:None)
            self.assertEqual(len(requests_seen),count)
