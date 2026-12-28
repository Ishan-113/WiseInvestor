"""Offline regression coverage for the V55 scanner's review evidence."""
import datetime as dt
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from .v55 import paper, rules


class V55ScanEvidenceTests(TestCase):
    def test_first_observation_and_candle_close_are_distinct_and_retained(self):
        clock = dt.datetime(2026, 12, 21, 9, 10, tzinfo=paper.IST)
        symbols = ["DEMO"] + [f"T{i}" for i in range(999)]
        master = "tradingsymbol,instrument_token,segment,instrument_type\n" + "".join(
            f"{symbol},{i+1},NSE,EQ\n" for i, symbol in enumerate(symbols)
        )
        universe = "SYMBOL,SERIES\n" + "".join(f"{symbol},EQ\n" for symbol in symbols)
        observed = []
        candle_requests = []

        def read(path, **params):
            if path == "instruments/NSE":
                return master
            self.assertEqual(path, "quote")
            return {**{name:dict(timestamp=clock.isoformat(),ohlc={"close":99,"high":100},volume=100) for name in params["i"]}, "NSE:DEMO": {"timestamp": clock.isoformat(),
                                "ohlc": {"close": 99, "high": 106},
                                "volume": 200000}}

        def candles(_read, _token, start, limit, step=1):
            date = start.date()
            candle_requests.append((clock, _token, limit, step))
            if step == 5:
                if not limit:
                    return {
                        d: {
                            k: [99, 112 if k == 35 else 101, 97, 99, 10000]
                            for k in range(75)
                        }
                        for d in paper.history_sessions(date)
                    }
                return {date: {0: [102.5, 104, 102, 103, 200000],
                               1: [103, 105, 102.5, 104, 200000],
                               2: [104, 106, 103, 105, 200000]}}
            bars = {15: [105, 106.03, 104.8, 106.01]}
            bars.update({k: [107, 114, 106, 110] for k in range(16, limit)})
            return {date: bars}

        def wait(start, limit):
            nonlocal clock
            delay = 94 if limit >= 16 else 4
            clock = start + dt.timedelta(minutes=limit, seconds=delay)

        def observe(state, _pool, _first_by_symbol):
            observed.append(json.loads(json.dumps(state)))
            return set()

        with TemporaryDirectory() as tmp, patch.object(
            paper, "now", side_effect=lambda: clock
        ), patch.object(paper, "connect", return_value=read), patch.object(
            paper, "candles", side_effect=candles
        ), patch.object(paper, "wait", side_effect=wait), patch.object(
            paper.requests, "get"
        ) as get:
            get.return_value.status_code = 200
            get.return_value.content = universe.encode()
            folder = Path(tmp) / "1"
            paper.main(folder, on_snapshot=observe)
            saved = json.loads((folder / "2026-12-21.json").read_text())
            get.assert_called_once_with(
                "https://archives.nseindia.com/content/equities/EQUITY_L.csv", timeout=15, allow_redirects=False
            )

        demo_history = [c for c in candle_requests if c[1] == 1 and c[2:] == (0, 5)]
        self.assertEqual(len(demo_history), 2)  # Initial connectivity test, then prefetch.
        self.assertTrue(all(c[0].time() < dt.time(9,30) for c in demo_history))
        trade, = saved["trades"]
        first_trade, = observed[0]["trades"]
        self.assertTrue(saved["complete"])
        self.assertEqual(first_trade["reason"], "pending")
        self.assertEqual(trade["reason"], "target")
        self.assertEqual(trade["entry_time"], "09:30")
        self.assertEqual(trade["evidence"], first_trade["evidence"])
        evidence = trade["evidence"]
        self.assertEqual(evidence["signal_at"], "2026-12-21T09:31:00+05:30")
        self.assertEqual(evidence["observed_at"], "2026-12-21T09:32:34+05:30")
        self.assertEqual(evidence["observed_at"], trade["observed"])
        self.assertEqual(evidence["source"], "kite_historical_candles")
        self.assertEqual(evidence["breakout_level"], 106)
        self.assertAlmostEqual(evidence["opening_gain_pct"], (105 / 99 - 1) * 100, places=3)
        self.assertEqual(evidence["opening_volume"], 600000)
        self.assertAlmostEqual(evidence["room_to_resistance_pct"],
                               (112 / 106.01 - 1) * 100, places=3)
        self.assertEqual(evidence["pattern"], 27)
        self.assertEqual(evidence["proposed_quantity"], trade["shares"])
        for price in ("entry", "stop", "target"):
            self.assertEqual(evidence[price], trade[price])


    def test_opening_candles_use_only_current_session(self):
        start = dt.datetime(2026, 12, 23, 9, 15, tzinfo=paper.IST)
        calls = []
        def read(path, **params):
            calls.append(params)
            return {"candles": []}
        paper.candles(read, 1, start, 15, 5)
        paper.candles(read, 1, start, 0, 5)
        self.assertEqual(calls[0]["from"], "2026-12-23 09:15:00")
        self.assertEqual(calls[0]["to"], "2026-12-23 09:29:59")
        self.assertEqual(calls[1]["from"], (start-dt.timedelta(days=85)).strftime("%Y-%m-%d %H:%M:%S"))

    def test_historical_candle_timestamps_reject_ambiguous_or_conflicting_rows(self):
        start = dt.datetime(2026, 12, 23, 9, 15, tzinfo=paper.IST)
        valid = [start.isoformat(),100,102,99,101,1000]
        duplicate = [start.astimezone(dt.timezone.utc).isoformat(),100,102,99,101,1000]
        def retrieve(rows):
            return paper.candles(lambda *a, **k: {'candles':rows}, 1, start, 15, 5)
        self.assertEqual(retrieve([valid,duplicate])[start.date()],{0:valid[1:]})
        for rows in ([valid,[duplicate[0],100,103,99,102,1000]],
                     [[start.replace(tzinfo=None).isoformat(),*valid[1:]]],
                     [[(start+dt.timedelta(seconds=30)).isoformat(),*valid[1:]]]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                retrieve(rows)

    def test_wait_rechecks_clock_after_short_sleep(self):
        start=dt.datetime(2026,12,23,9,15,tzinfo=paper.IST)
        clock=start
        durations=[]
        def sleep(seconds):
            nonlocal clock
            durations.append(seconds)
            clock+=dt.timedelta(seconds=seconds)
        with patch.object(paper,"now",side_effect=lambda:clock), patch.object(paper.time,"sleep",side_effect=sleep):
            paper.wait(start,1)
        self.assertEqual(sum(durations),64)
        self.assertLessEqual(max(durations),15)

    def test_counts_extra_signals_without_changing_original_or_replay_fills(self):
        event = dict(d="2026-12-21", s="DEMO", h=499.99, m=490, t=540,
                     gain=.06, body=.8, wick=.1, vol=600000, hist=[480]*9,
                     base=True, repeat=False, ma=True,
                     bars={15: [500]*4, 16: [500, 541, 499, 540]})
        one_selection, repeated_selection = [], []
        _, _, solo = rules.run([event], selected=one_selection)
        _, _, deduplicated = rules.run([event] * 4, selected=repeated_selection)
        self.assertEqual(len(deduplicated), 1)
        self.assertEqual(solo[0]["duplicate_count"], 0)
        self.assertEqual(deduplicated[0]["duplicate_count"], 3)
        self.assertFalse(solo[0]["duplicate"])
        self.assertTrue(deduplicated[0]["duplicate"])
        for key in ("ticker", "entry", "stop", "target", "shares", "reason", "net"):
            self.assertEqual(deduplicated[0][key], solo[0][key])
        solo_replay = rules.budget_replay(one_selection)
        repeated_replay = rules.budget_replay(repeated_selection)
        self.assertEqual(solo_replay["net"], repeated_replay["net"])
        self.assertEqual(len(repeated_replay["trades"]), 1)
        self.assertEqual(repeated_replay["trades"][0]["duplicate_count"], 3)
