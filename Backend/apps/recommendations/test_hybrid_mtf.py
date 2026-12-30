"""Parity, validation, and fail-closed tests for V55 Hybrid multi-timeframe path."""
import datetime as dt
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from apps.recommendations.hybrid_v55 import features, mtf_cache, mtf_recovery, sessions
from apps.recommendations.v55 import rules


class HybridMTFTests(TestCase):
    day = dt.date(2026, 12, 30)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = patch.object(features, "cache_root", return_value=Path(self.tmp.name))
        self.root.start()
        self.addCleanup(self.root.stop)

        dates = [self.day - dt.timedelta(days=i) for i in range(1, 366)]
        self.sessions = {d for d in dates if d.weekday() < 5}
        bar = [100.0, 102.0, 99.0, 101.0, 1000.0]
        self.bars5m = {d: {i: bar[:] for i in range(75)} for d in self.sessions}
        self.daily_closes = {d: 101.0 for d in self.sessions}
        self.daily_ohlcv = {d: list(rules.bar([self.bars5m[d][i] for i in range(75)])) for d in self.sessions}
        self.hourly_ohlcv = {
            d: {
                idx: list(rules.bar([self.bars5m[d][j] for j in range(k, min(k + 12, 75))]))
                for idx, k in enumerate(range(0, 75, 12))
            }
            for d in self.sessions
        }
        self.m15_closes = {
            d: {idx: self.bars5m[d][k][3] for idx, k in enumerate(range(2, 75, 3))}
            for d in self.sessions
        }

    def test_exact_fallback_snapshot_parity_with_5m_path(self):
        opening = {k: [106.0, 108.0, 105.5, 107.5, 20000.0] for k in range(15)}
        completed = {15: [107.5, 108.2, 107.2, 108.0, 3000.0]}
        snap_5m = features.build_fallback_snapshot(
            "TESTSYM", self.day, 101.0, opening, self.bars5m, self.daily_closes, completed
        )
        snap_mtf = mtf_cache.build_mtf_fallback_snapshot(
            "TESTSYM", self.day, 101.0, opening, self.daily_ohlcv, self.hourly_ohlcv, self.m15_closes, completed
        )
        self.assertEqual(snap_5m, snap_mtf)

    def test_mtf_accepts_complete_higher_timeframe_even_without_5m_cache_and_writes_separate_manifest(self):
        tok = 999123
        listing = min(self.sessions) - dt.timedelta(days=30)
        mtf_cache.save_mtf_symbol_cache(
            tok, "MTFONLY", listing, self.daily_ohlcv, self.hourly_ohlcv, self.m15_closes
        )
        loaded = mtf_cache.load_mtf_symbol_cache(tok)
        self.assertIsNotNone(loaded)
        ok, reason = mtf_cache.validate_mtf_history(
            tok, self.day, loaded["daily_ohlcv"], loaded["hourly_ohlcv"], loaded["m15_closes"], self.sessions, listing
        )
        self.assertTrue(ok)
        self.assertEqual(reason, "eligible")

        manifest_path = mtf_cache.write_mtf_manifest(
            self.day, 2470, {"MTFONLY": tok}, disagreements={"MTFONLY": "strict_missing_5m"}
        )
        self.assertTrue(manifest_path.exists())
        self.assertFalse((Path(self.tmp.name) / f"strict_eligible_{self.day.isoformat()}.json").exists())
        data = json.loads(manifest_path.read_text(encoding="utf8"))
        self.assertEqual(data["manifest_label"], "MULTITIMEFRAME_V55_HYBRID")
        self.assertEqual(data["mtf_validated_count"], 1)

    def test_mtf_fails_closed_on_missing_60m_or_15m_or_insufficient_daily_seed(self):
        tok = 999124
        listing = min(self.sessions) - dt.timedelta(days=30)
        # Missing 1 60m bar
        bad_hourly = {d: dict(v) for d, v in self.hourly_ohlcv.items()}
        del bad_hourly[max(self.sessions)][3]
        ok, reason = mtf_cache.validate_mtf_history(
            tok, self.day, self.daily_ohlcv, bad_hourly, self.m15_closes, self.sessions, listing
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "missing_60m_365d")

        # Missing 1 15m close in 85d window
        bad_m15 = {d: dict(v) for d, v in self.m15_closes.items()}
        del bad_m15[max(self.sessions)][10]
        ok, reason = mtf_cache.validate_mtf_history(
            tok, self.day, self.daily_ohlcv, self.hourly_ohlcv, bad_m15, self.sessions, listing
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "missing_15m_85d")

        # Insufficient daily seed (<200 sessions)
        recent_listing = sorted(self.sessions)[-50]
        ok, reason = mtf_cache.validate_mtf_history(
            tok, self.day, self.daily_ohlcv, self.hourly_ohlcv, self.m15_closes, self.sessions, recent_listing
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "ineligible")

    def test_exact_geometry_and_ema_inputs_across_auction_and_muhurat(self):
        token, symbol = 738561, "TEST"
        day = self.day
        listing = min(self.sessions)
        calendar = self.sessions | {dt.date(2026, 11, 8)}
        history5 = {
            d: {i: [100, 110, 99, 100 + i / 100, 1000] for i in sessions.expected_bars(token, d)}
            for d in calendar
        }
        official = {d: 115 for d in calendar}
        features._save_symbol_cache(token, official, history5)
        hist, reason = mtf_cache.load_validated_mtf_history(token, symbol, day, listing, calendar)
        self.assertEqual(reason, "eligible")
        opening = {k: [105, 107, 104, 106, 20000] for k in range(15)}
        completed = {15: opening[0]}
        expected_long = features.build_original_snapshot(
            symbol, day, 101, opening, history5, official, completed, token=token
        )
        self.assertIsNotNone(expected_long)
        self.assertEqual(expected_long, mtf_cache.build_mtf_original_snapshot(
            symbol, day, 101, opening, completed, token=token, history=hist
        ))
        with patch.object(features, "rejection_zones", wraps=features.rejection_zones) as zones:
            expected = features.build_fallback_snapshot(symbol, day, 101, opening, history5, official, completed)
            expected_zones = zones.call_args
            observed = mtf_cache.build_validated_mtf_fallback_snapshot(
                symbol, day, 101, opening, completed, token=token, history=hist
            )
            self.assertEqual(zones.call_args, expected_zones)
        self.assertEqual(expected, observed)
        self.assertTrue(all(c == 115 for c in hist["daily_closes"].values()))

    def test_recovery_reads_only_the_missing_interval_and_resumes(self):
        token, symbol = 999123, "TEST"
        target = max(self.sessions)
        listing = min(self.sessions)
        del self.hourly_ohlcv[target][3]
        mtf_cache.save_mtf_symbol_cache(token, symbol, listing, self.daily_ohlcv, self.hourly_ohlcv, self.m15_closes)
        calls = []

        def read(path, **window):
            calls.append((path, window))
            return {"candles": [[f"{target}T12:15:00+05:30", 100, 102, 99, 101, 1000]]}

        for _ in range(2):
            result = mtf_recovery.recover_mtf_history(
                read, token, symbol, self.day, listing, self.sessions, guard=lambda: None, request_budget=1
            )
            self.assertEqual(result["reason"], "eligible")
        self.assertEqual(calls, [(f"instruments/historical/{token}/60minute",
                                  {"from": f"{target} 12:15:00", "to": f"{target} 12:15:00"})])

    def test_invalid_or_unobserved_still_blocks(self):
        token, symbol = 999123, "TEST"
        listing = min(self.sessions)
        incomplete = max(self.sessions)
        del self.bars5m[incomplete][3]
        features._save_symbol_cache(token, self.daily_closes, self.bars5m)
        hist, reason = mtf_cache.load_validated_mtf_history(token, symbol, self.day, listing, self.sessions)
        self.assertIsNone(hist)
        self.assertEqual(reason, "missing_60m_365d")
        mtf_cache.save_mtf_symbol_cache(token, "OTHER", listing,
                                        self.daily_ohlcv, self.hourly_ohlcv, self.m15_closes)
        self.assertEqual(mtf_cache.load_validated_mtf_history(token, symbol, self.day, listing, self.sessions),
                         (None, "mtf_cache_identity"))
