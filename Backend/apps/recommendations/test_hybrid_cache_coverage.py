"""Offline coverage checks for the Hybrid historical cache validator."""
import datetime as dt
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from apps.recommendations.hybrid_v55 import features


class HybridCacheCoverageTests(TestCase):
    day = dt.date(2026, 12, 29)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = patch.object(features, "cache_root", return_value=Path(self.tmp.name))
        self.root.start()
        self.addCleanup(self.root.stop)
        dates = [self.day - dt.timedelta(days=i) for i in range(1, 366)]
        self.daily = {d: 100.0 for d in dates if d.weekday() < 5}
        self.sessions = set(self.daily)
        bar = [100.0, 101.0, 99.0, 100.0, 1000.0]
        self.bars = {d: {i: bar[:] for i in range(75)} for d in self.daily}

    def validate(self):
        features._save_symbol_cache(123, self.daily, self.bars)
        return features.validate_symbol_cache(123, self.day, expected_sessions=self.sessions)

    def test_complete_synthetic_history_is_accepted(self):
        self.assertTrue(self.validate())

    def test_insufficient_daily_seed_is_rejected(self):
        self.daily = dict(list(self.daily.items())[:199])
        self.assertFalse(self.validate())

    def test_truncated_intraday_history_is_rejected(self):
        self.bars = {next(iter(self.bars)): next(iter(self.bars.values()))}
        self.assertFalse(self.validate())

    def test_invalid_ohlcv_is_rejected(self):
        next(iter(self.bars.values()))[0] = [100.0, 90.0, 99.0, 100.0, 1000.0]
        self.assertFalse(self.validate())

    def test_missing_daily_and_intraday_session_is_rejected(self):
        missing = next(iter(self.daily))
        del self.daily[missing], self.bars[missing]
        self.assertFalse(self.validate())

    def test_missing_bar_is_rejected(self):
        del next(iter(self.bars.values()))[20]
        self.assertFalse(self.validate())

    def test_calendar_required(self):
        self.validate()
        self.assertFalse(features.validate_symbol_cache(123, self.day))

    def test_listing_date_excludes_prelisting_sessions(self):
        listing = sorted(self.sessions)[30]
        self.daily = {d: v for d, v in self.daily.items() if d >= listing}
        self.bars = {d: v for d, v in self.bars.items() if d >= listing}
        features._save_symbol_cache(123, self.daily, self.bars)
        self.assertTrue(features.validate_symbol_cache(123, self.day, expected_sessions=self.sessions, listing_date=listing))
        self.assertFalse(features.validate_symbol_cache(123, self.day, expected_sessions=self.sessions))

    def test_stale_calendar_is_rejected(self):
        self.sessions = {d for d in self.sessions if d < self.day - dt.timedelta(days=10)}
        self.daily = {d: v for d, v in self.daily.items() if d in self.sessions}
        self.bars = {d: v for d, v in self.bars.items() if d in self.sessions}
        self.assertFalse(self.validate())

    def test_noncanonical_bar_index_is_rejected(self):
        self.validate()
        path = Path(self.tmp.name) / "123.json"
        text = path.read_text(encoding="utf8").replace('"0":', '"00":', 1)
        path.write_text(text, encoding="utf8")
        self.assertFalse(features.validate_symbol_cache(123, self.day, expected_sessions=self.sessions))

    def test_unordered_or_unaligned_provider_candles_are_rejected(self):
        date = self.day - dt.timedelta(days=364)
        for times in (("09:20:00", "09:15:00"), ("09:16:00",)):
            with self.subTest(times=times):
                rows = [[f"{date}T{time}+0530", 100, 101, 99, 100, 1000] for time in times]
                with self.assertRaises(ValueError):
                    features.fetch_symbol_history(lambda *args, **kwargs: {"candles": rows}, 123, self.day,
                                                  use_cache=False, daily_start=self.day)

    def test_daily_chunk_and_duplicate_checks(self):
        day = self.day - dt.timedelta(days=1)
        row = [f"{day}T00:00:00+0530", 100, 101, 99, 100, 1000]
        for rows in ([row, row], [[str(day), *row[1:]]], [[f"{self.day}T00:00:00+0530", *row[1:]]],
                     [[row[0], 100, 95, 99, 100, 1000]]):
            with self.assertRaises(ValueError):
                features.fetch_symbol_history(lambda *a, **kw: {"candles":rows}, 123, self.day, daily_start=day)
        self.assertFalse((Path(self.tmp.name) / "123.json").exists())

    def test_exact_muhurat_and_auction_slots(self):
        from .hybrid_v55.sessions import expected_bars

        short = dt.date(2026, 11, 8)
        self.assertEqual(expected_bars(738561, short), range(61, 72))
        self.assertEqual(expected_bars(738561, dt.date(2026, 11, 9)), range(72))
        self.assertEqual(expected_bars(738561, dt.date(2026, 12, 7)), range(75))
        self.sessions.add(short)
        self.daily[short] = 100
        self.bars[short] = {i: [100,101,99,100,1] for i in range(61, 75)}
        self.assertTrue(self.validate())
        del self.bars[short][61]
        self.assertFalse(self.validate())

    def test_duplicate_cache_key_rejected(self):
        self.assertTrue(self.validate())
        path = Path(self.tmp.name) / "123.json"
        path.write_text('{"token": 456, ' + path.read_text()[1:])
        self.assertFalse(features.validate_symbol_cache(123, self.day, expected_sessions=self.sessions))

    def test_old_pre365d_special_session_daily_gap_does_not_invalidate_complete_history(self):
        old_gap = dt.date(2017, 10, 19)
        old_keep = dt.date(2017, 10, 18)
        self.sessions = self.sessions | {old_gap, old_keep}
        self.daily[old_keep] = 100.0
        self.assertTrue(self.validate())

    def test_pre_listing_daily_closes_on_same_token_accepted(self):
        listing = sorted(self.sessions)[30]
        self.bars = {d: v for d, v in self.bars.items() if d >= listing}
        features._save_symbol_cache(123, self.daily, self.bars)
        self.assertTrue(features.validate_symbol_cache(123, self.day, expected_sessions=self.sessions, listing_date=listing))
