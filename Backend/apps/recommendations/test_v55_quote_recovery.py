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

    def test_opening_quote_before_completed_candle_is_retried_not_used_to_reject_stock(self):
        prior=START+timedelta(minutes=14,seconds=59)
        def read(path, *, i, _retry_deadline=None):
            return {"NSE:A":packet(CLOCK if _retry_deadline else prior)}
        with patch.object(paper,"now",return_value=CLOCK):
            valid,gaps,report=paper.collect_opening_quotes(read,["A"],START,lambda *a,**k:None)
        self.assertEqual(set(valid),{"A"})
        self.assertEqual(gaps,{})
        self.assertEqual(report["per_symbol"]["A"]["initial_reason"],"Quote predates completed opening candle")
        self.assertEqual(report["completed_opening_cutoff"],(START+timedelta(minutes=15)).isoformat())


class OpeningExclusionTests(SimpleTestCase):
    def test_reject_only_exact_complete_bars(self):
        valid={i:[105,107,103,104,50000] for i in range(3)}
        self.assertIn("did not close",paper.opening_bar_exclusion(valid))
        self.assertIsNone(paper.opening_bar_exclusion({0:valid[0],1:valid[1]}))
        valid[2]=[104,109,103,108,50000]
        self.assertIsNone(paper.opening_bar_exclusion(valid))
        valid[2]=[104,109,103,float("nan"),50000]
        self.assertIsNone(paper.opening_bar_exclusion(valid))

    def test_recovery_never_treats_missing_or_viable_candles_as_an_exclusion(self):
        rejected={i:[105,107,103,104,50000] for i in range(3)}
        viable={i:[104,109,103,108,50000] for i in range(3)}
        gaps={"A":"missing","B":"missing","C":"missing"}
        decisions={s:("Data gap","missing") for s in gaps}
        diagnostics={}
        with patch.object(paper,"now",return_value=CLOCK), patch.object(paper,"candles",side_effect=[{START.date():rejected},{START.date():viable},{}]):
            paper.recover_opening_exclusions(None,{"A":1,"B":2,"C":3},START,gaps,decisions,diagnostics,set(),CLOCK+timedelta(seconds=10))
        self.assertEqual(set(gaps),{"B","C"})
        self.assertEqual(diagnostics["remaining_count"],2)
        self.assertEqual(set(diagnostics["candle_exclusions"]),{"A"})


class SharedOpeningQuoteTests(SimpleTestCase):
    def setUp(self):
        paper._opening_cache.clear()
        self.addCleanup(paper._opening_cache.clear)

    def test_shared_scoped_identity_reuses_once_and_never_shares_cross_tenant(self):
        from apps.marketdata import local_kite_quotes
        active=[("key","token",31)]
        with patch.object(local_kite_quotes,"active_local_kite_session",side_effect=lambda:active[0]), patch.object(local_kite_quotes,"read_local_kite_session",return_value=("key","token")), patch.object(paper,"now",return_value=CLOCK), patch.object(paper,"collect_opening_quotes",return_value=({"A":packet(CLOCK)},{},{"recovered_count":0})) as collect:
            a=paper.connect(31,require_scoped=True)
            b=paper.connect(31)
            self.assertEqual(a.opening_scope,b.opening_scope)
            first=paper.collect_shared_opening_quotes(a,["A"],START,lambda x:None)
            first[0]["A"]["volume"]=0
            same=paper.collect_shared_opening_quotes(b,["A"],START,lambda x:None)
            self.assertEqual(same[0]["A"]["volume"],200000)
            collect.assert_called_once()
            active[0]=("key","token",32)
            with self.assertRaisesRegex(ValueError,"session changed"):
                paper.collect_shared_opening_quotes(a,["A"],START,lambda x:None)
            c=paper.connect(32,require_scoped=True)
            self.assertNotEqual(a.opening_scope,c.opening_scope)
            paper.collect_shared_opening_quotes(c,["A"],START,lambda x:None)
            self.assertEqual(collect.call_count,2)

    def test_gap_recovery_shares_only_complete_scoped_openings(self):
        from unittest.mock import Mock
        reader=Mock(opening_scope=b"fixture",opening_guard=Mock())
        bars={i:[105,107,103,104,50000] for i in range(3)}
        with patch.object(paper,"candles",side_effect=[{}, {START.date():bars}, {START.date():bars}]) as fetch:
            self.assertEqual(paper.opening_bars(reader,1234,START),{})
            paper.opening_bars(reader,1234,START)[0][0]=100
            self.assertEqual(paper.opening_bars(reader,1234,START)[0][0],105)
            self.assertEqual(fetch.call_count,2)
            reader.opening_scope=b"other"
            paper.opening_bars(reader,1234,START)
            self.assertEqual(fetch.call_count,3)
            reader.opening_guard.side_effect=ValueError("rotated")
            with self.assertRaisesRegex(ValueError,"rotated"):
                paper.opening_bars(reader,1234,START)

    def test_identical_openings_share_one_request_and_limit_wait(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from unittest.mock import Mock

        started, release = Event(), Event()
        bars = {i:[105,107,103,104,50000] for i in range(3)}
        reader = Mock(opening_scope=b"same-opening", opening_guard=Mock())

        def fetch(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(4))
            return {START.date():bars}

        with patch.object(paper,"candles",side_effect=fetch) as read, ThreadPoolExecutor(2) as pool:
            first = pool.submit(paper.opening_bars, reader, 97, START)
            try:
                self.assertTrue(started.wait(2))
                second = pool.submit(paper.opening_bars, reader, 97, START)
                with self.assertRaises(TimeoutError):
                    paper.opening_bars(reader, 97, START, deadline=paper.now())
            finally:
                release.set()
            self.assertEqual(first.result(), bars)
            self.assertEqual(second.result(), bars)
            self.assertIsNot(first.result(), second.result())
            read.assert_called_once()

    def test_unscoped_session_never_receives_shared_cache_identity(self):
        from apps.marketdata import local_kite_quotes
        with patch.object(local_kite_quotes,"active_local_kite_session",return_value=("key","token",None)), patch.object(local_kite_quotes,"read_local_kite_session",return_value=("key","token")):
            reader=paper.connect(31)
            self.assertFalse(hasattr(reader,"opening_scope"))

    def test_contended_cache_is_bounded_and_does_not_fire_duplicate_request(self):
        from unittest.mock import Mock
        read=lambda *args,**kwargs: None
        read.opening_guard=lambda: None
        read.opening_scope=b"fixture-scope"
        lock=Mock()
        lock.acquire.return_value=False
        with patch.object(paper,"now",return_value=CLOCK),patch.object(paper,"_opening_lock",lock),patch.object(paper,"collect_opening_quotes") as collect:
            with self.assertRaises(TimeoutError):
                paper.collect_shared_opening_quotes(read,["A"],START,lambda x:None)
            lock.acquire.assert_called_once_with(timeout=60)
            collect.assert_not_called()

    def test_scoped_provider_marker_requires_guard_and_survives_durable_commit(self):
        from unittest.mock import Mock
        symbols=[f"STOCK{i}" for i in range(1000)]
        master="tradingsymbol,instrument_token,segment,instrument_type\n"+"".join(f"{s},{i+1},NSE,EQ\n" for i,s in enumerate(symbols))
        universe="SYMBOL,SERIES\n"+"".join(f"{s},EQ\n" for s in symbols)
        reader=Mock(return_value=master)
        reader.opening_scope=b"synthetic-scope"
        reader.opening_guard=Mock()
        quotes={s:dict(ohlc=dict(close=100,high=101),volume=200000) for s in symbols}
        with TemporaryDirectory() as tmp, patch.object(paper,"now",return_value=CLOCK), patch.object(paper,"connect",return_value=reader), patch.object(paper.requests,"get",return_value=Mock(status_code=200,content=universe.encode())), patch.object(paper,"candles",return_value={}), patch.object(paper,"wait"), patch.object(paper,"collect_shared_opening_quotes",return_value=(quotes,{},{})):
            folder=Path(tmp)/"31"
            paper.main(folder,require_scoped=True)
            state=json.loads((folder/f"{START.date()}.json").read_text(encoding="utf8"))
            self.assertEqual((state["market_source"],state["organization"],state["day"]),(paper.SCOPED_SOURCE,31,str(START.date())))
            self.assertTrue(state["complete"])
            self.assertEqual(reader.opening_guard.call_count,2)

            reader.opening_guard.side_effect=[None,ValueError("session rotated")]
            with self.assertRaisesRegex(ValueError,"rotated"):
                paper.main(Path(tmp)/"32",require_scoped=True)
            self.assertFalse((Path(tmp)/"32"/f"{START.date()}.json").exists())
