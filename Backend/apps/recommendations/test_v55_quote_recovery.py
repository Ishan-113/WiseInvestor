from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import SimpleTestCase
from .v55 import paper

START = datetime(2026,12,24,9,15,tzinfo=paper.IST)
CLOCK = START+timedelta(minutes=15,seconds=10)


def packet(stamp):
    return dict(timestamp=stamp.isoformat(),ohlc={"close":100,"high":106},volume=200000)


class QuoteRecoveryTests(SimpleTestCase):
    def test_prior_balance_ignores_audit_sidecar_but_not_latest_real_journal(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / '2026-12-22.json').write_text(json.dumps({'complete': True, 'balance': 101000}))
            (folder / '2026-12-23.json').write_text(json.dumps({'complete': True, 'balance': 102000}))
            (folder / '2026-12-23.resistance_audit.json').write_text(json.dumps({'day': '2026-12-23', 'details': {}}))
            (folder / '20261223.json').write_text('{}')  # Not a canonical date journal.
            (folder / '2026-12-24.json').write_text('{}')  # Today's journal is not prior.
            self.assertEqual(paper.prior_session_balance(folder, START.date()), 102000)

    def test_prior_genuine_incomplete_or_malformed_journal_blocks_before_data_access(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / '1'
            folder.mkdir()
            (folder / '2026-12-22.json').write_text(json.dumps({'complete': True, 'balance': 101000}))
            path = folder / '2026-12-23.json'
            with patch.object(paper, 'now', return_value=START), patch.object(paper, 'connect') as connect:
                for payload in ('{"complete": false}', '{', '{"complete":true}', '{"complete":true,"balance":NaN}', '{"complete":1,"balance":100000}'):
                    with self.subTest(payload=payload):
                        path.write_text(payload)
                        with self.assertRaises(ValueError):
                            paper.main(folder)
                connect.assert_not_called()

    def test_balance_defaults_only_when_no_date_journal_exists(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / '2026-12-23.resistance_audit.json').write_text('{}')
            self.assertEqual(paper.prior_session_balance(folder, START.date()), 100000)

    def test_classifies_distinct_failures_and_retries_only_failed_packets(self):
        requested=[]
        def read(path, *, i, _retry_deadline=None):
            self.assertEqual(path,"quote")
            requested.append((i,_retry_deadline))
            if len(requested) == 1:
                return {"NSE:OK":packet(CLOCK),"NSE:STALE":packet(CLOCK-timedelta(seconds=91)),
                        "NSE:FUTURE":packet(CLOCK+timedelta(seconds=1)),
                        "NSE:INVALID":{"timestamp":"bad"},
                        "NSE:MALFORMED":{"timestamp":CLOCK.isoformat()}}
            return {"NSE:MISSING":packet(CLOCK), "NSE:STALE":packet(CLOCK),
                    "NSE:FUTURE":packet(CLOCK+timedelta(seconds=1))}
        with patch.object(paper,"now",return_value=CLOCK):
            valid, gaps, report=paper.collect_opening_quotes(read,
                ["OK","MISSING","STALE","FUTURE","INVALID","MALFORMED"],START,lambda *a,**k:None)
        self.assertEqual(set(valid),{"OK","MISSING","STALE"})
        self.assertEqual(set(gaps),{"FUTURE","INVALID","MALFORMED"})
        self.assertEqual(report["initial_count"],5)
        self.assertEqual(report["recovered_count"],2)
        self.assertEqual(report["remaining_count"],3)
        self.assertEqual(report["per_symbol"]["STALE"]["initial_reason"],"Quote older than 90 seconds")
        self.assertEqual(report["per_symbol"]["MISSING"]["initial_reason"],"Quote absent from broker response")
        self.assertEqual(report["per_symbol"]["FUTURE"]["initial_reason"],"Future-dated quote timestamp")
        self.assertEqual(report["per_symbol"]["INVALID"]["initial_reason"],"Missing or invalid quote timestamp")
        self.assertEqual(report["per_symbol"]["MALFORMED"]["initial_reason"],"Malformed quote price or volume")
        self.assertNotIn("NSE:OK",requested[1][0])
        self.assertEqual(len(requested),2)
        self.assertLessEqual(requested[1][1],START+timedelta(minutes=16))

    def test_late_retry_is_discarded_and_after_cutoff_no_retry(self):
        clock=CLOCK
        calls=[]
        def read(path, *, i, _retry_deadline=None):
            nonlocal clock
            calls.append(i)
            if len(calls) == 1:return {}
            clock=_retry_deadline+timedelta(seconds=1)
            return {"NSE:A":packet(clock)}
        with patch.object(paper,"now",side_effect=lambda:clock):
            valid,gaps,report=paper.collect_opening_quotes(read,["A"],START,lambda *a,**k:None)
        self.assertEqual(valid,{})
        self.assertEqual(report["recovered_count"],0)
        self.assertTrue(report["per_symbol"]["A"]["late_retry"])
        self.assertEqual(gaps["A"],"Quote absent from broker response")
        calls.clear()
        clock=START+timedelta(minutes=16)
        with patch.object(paper,"now",side_effect=lambda:clock):
            valid, gaps, _ = paper.collect_opening_quotes(read,["A"],START,lambda *a,**k:None)
        self.assertEqual(valid, {})
        self.assertEqual(gaps, {"A": "opening_deadline_expired"})
        self.assertEqual(calls,[])

    def test_retry_failure_does_not_convert_missing_quote_to_valid(self):
        calls=[]
        def read(path, *, i, _retry_deadline=None):
            calls.append(i)
            if len(calls) > 1: raise TimeoutError()
            return {"NSE:OK":packet(CLOCK)}
        with patch.object(paper,"now",return_value=CLOCK):
            valid,gaps,report=paper.collect_opening_quotes(read,["OK","A"],START,lambda *a,**k:None)
        self.assertEqual(set(valid),{"OK"})
        self.assertEqual(gaps["A"],"Quote absent from broker response")
        self.assertEqual(report["batches"][-1]["error"],"TimeoutError")

    def test_90_seconds_valid_but_91_invalid(self):
        self.assertTrue(paper.current_quote(packet(CLOCK-timedelta(seconds=90)),CLOCK))
        self.assertFalse(paper.current_quote(packet(CLOCK-timedelta(seconds=91)),CLOCK))

    def test_rest_intraday_restores_only_previously_accepted_older_bar(self):
        from tempfile import TemporaryDirectory
        from .v55 import rules

        clock = [START + timedelta(minutes=15, seconds=5)]
        quote = {"timestamp": clock[0].isoformat(), "ohlc": {"close": 100, "high": 106}, "volume": 200000}
        calls = []
        event = dict(d=(START.date() - datetime(1970, 1, 1).date()).days, s="A", h=499.99, m=490, t=540,
                     gain=.06, body=.8, wick=.1, vol=600000, hist=[480]*9,
                     base=True, repeat=False, ma=True, bars={})

        def scan(read, token, start, limit, step, stream):
            calls.append(limit)
            if limit == 15:
                return {start.date(): {0: [100, 102, 99, 101, 1], 1: [101, 104, 100, 103, 1], 2: [103, 106, 102, 105, 1]}}
            if limit == 16:
                return {start.date(): {15: [500, 499, 495, 498, 1]}}
            if limit == 17:
                # Minute 15 was accepted on the prior boundary; REST now omits it.
                return {start.date(): {16: [500, 520, 499, 510, 1]}}
            raise StopIteration

        def wait(start, limit):
            clock[0] = start + timedelta(minutes=limit, seconds=5)

        class BoundaryReached(Exception):
            pass

        real_run = rules.run
        def run_to_current_boundary(events, *args, **kwargs):
            if 16 in events[0]["bars"]:
                selected = kwargs["selected"]
                result = real_run(events, *args, **kwargs)
                self.assertEqual([item["i"] for item in selected], [16])
                raise BoundaryReached
            return real_run(events, *args, **kwargs)

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.json"
            with patch.object(paper, "now", side_effect=lambda: clock[0]), \
                 patch.object(paper, "wait", side_effect=wait), \
                 patch.object(paper, "candles", return_value={}), \
                 patch.object(paper, "collect_opening_quotes", return_value=({"A": quote}, {}, {})), \
                 patch.object(paper, "scan_candles", side_effect=scan), \
                 patch.object(paper, "candidate", return_value=event), \
                 patch.object(paper, "run", side_effect=run_to_current_boundary):
                with self.assertRaises(BoundaryReached):
                    paper._scan_market(lambda *a, **k: {}, START, {"A": 7}, ["A"], 100000,
                                       path, lambda *a, **k: None, None, None, {"A": "01-Jan-2020"})

            self.assertEqual(calls, [15, 16, 17])
            saved = json.loads(path.read_text())
            self.assertEqual(saved["asof"], (START + timedelta(minutes=16)).isoformat(timespec="seconds"))
            self.assertFalse(saved["complete"])

    def test_prefix_restore_never_fills_an_unobserved_older_bar(self):
        session_key = (START.date() - datetime(1970, 1, 1).date()).days
        event = {"d": session_key, "bars": {}}
        partial = paper.restore_accepted_prefix(event, {16: [100, 102, 99, 101, 1]}, START.date(), 17)
        self.assertEqual(sorted(k for k in range(15, 17) if k not in partial), [15])

    def test_prefix_restore_rejects_conflict_and_foreign_session(self):
        session_key = (START.date() - datetime(1970, 1, 1).date()).days
        event = {"d": session_key, "bars": {}}
        event["bars"][15] = [100, 101, 99, 100]
        with self.assertRaisesRegex(ValueError, "conflicts with accepted minute 15"):
            paper.restore_accepted_prefix(event, {15: [100, 102, 99, 101, 1], 16: [100, 102, 99, 101, 1]}, START.date(), 17)
        with self.assertRaisesRegex(ValueError, "another session"):
            paper.restore_accepted_prefix(event, {}, START.date() + timedelta(days=1), 17)

    def test_real_candidate_screen_date_is_accepted_for_prefix_restore(self):
        history = {}
        for offset in range(1, 7):
            bars = {i: [100, 105, 95, 104, 100] for i in range(75)}
            history[START.date() - timedelta(days=offset)] = bars
        history[START.date() - timedelta(days=3)][30] = [100, 120, 95, 104, 100]
        opening = [[100, 108, 98, 106, 40000] for _ in range(3)]

        event = paper.candidate("SYNTHETIC", 100, START.date(), opening, history)
        self.assertIsNotNone(event)
        self.assertEqual(event["d"], START.date().isoformat())
        accepted = {15: [500, 499, 495, 498]}
        restored = paper.restore_accepted_prefix(event | {"bars": accepted}, {16: [500, 520, 499, 510, 1]}, START.date(), 17)
        self.assertEqual(restored[15], accepted[15])
        self.assertIn(16, restored)


    def test_opening_collector_attempts_third_batch_under_same_deadline(self):
        names = [f"S{i:04}" for i in range(1047)]
        requested = []
        seen = set()
        def read(path, *, i, _retry_deadline=None):
            self.assertEqual(path, "quote")
            requested.append((len(i), _retry_deadline))
            result = {key: packet(CLOCK) for key in i if key in seen}
            seen.update(i)
            return result
        with patch.object(paper, "now", return_value=CLOCK):
            valid, gaps, report = paper.collect_opening_quotes(read, names, START, lambda *a, **k: None)
        self.assertEqual(report["initial_count"], 1047)
        self.assertEqual(report["recovered_count"], 1047)
        self.assertEqual(len(valid), 1047)
        self.assertFalse(gaps)
        self.assertEqual(report["not_attempted"], [])
        self.assertEqual(len([b for b in report["batches"] if b["phase"] == "retry"]), 3)
