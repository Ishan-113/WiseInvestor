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
            if _retry_deadline is None:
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
            if _retry_deadline is None:return {}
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
            _,gaps,report=paper.collect_opening_quotes(read,["A"],START,lambda *a,**k:None)
        self.assertEqual(len(calls),1)
        self.assertFalse(report["per_symbol"]["A"]["retry_attempted"])

    def test_retry_failure_does_not_convert_missing_quote_to_valid(self):
        def read(path, *, i, _retry_deadline=None):
            if _retry_deadline: raise TimeoutError()
            return {"NSE:OK":packet(CLOCK)}
        with patch.object(paper,"now",return_value=CLOCK):
            valid,gaps,report=paper.collect_opening_quotes(read,["OK","A"],START,lambda *a,**k:None)
        self.assertEqual(set(valid),{"OK"})
        self.assertEqual(gaps["A"],"Quote absent from broker response")
        self.assertEqual(report["batches"][-1]["error"],"TimeoutError")

    def test_90_seconds_valid_but_91_invalid(self):
        self.assertTrue(paper.current_quote(packet(CLOCK-timedelta(seconds=90)),CLOCK))
        self.assertFalse(paper.current_quote(packet(CLOCK-timedelta(seconds=91)),CLOCK))
