"""Synthetic Dec 28 opening, recovery and original-priority checks."""
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .v55 import paper, portal, operations

OPEN = datetime(2026, 12, 28, 9, 15, tzinfo=paper.IST)


@override_settings(DEBUG=True)
class OpeningRehearsal(SimpleTestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())) / "8"
        self.folder.mkdir()
        self.org = SimpleNamespace(pk=8)
        self.path = self.folder / "2026-12-28.json"
        self.enterContext(patch.object(portal, "journal", return_value=self.folder))
        self.clock = OPEN + timedelta(minutes=15, seconds=4)
        self.enterContext(patch.object(paper, "now", side_effect=lambda: self.clock))

    def test_gap_is_not_no_signal(self):
        state = dict(complete=True, trades=[], missing_quotes=617, coverage_complete=False)
        self.path.write_text(json.dumps(state))
        status = operations.scan_status(self.org, OPEN.date(), self.clock)
        self.assertEqual(status["status"], "blocked")
        self.assertIsNone(status["last_completed"])
        self.assertFalse(portal.fresh(dict(state, complete=False, asof=self.clock.isoformat()), self.clock))

    def test_retry_before_commit_only(self):
        self.enterContext(patch.object(portal, "read_local_kite_session", return_value=True))
        thread = self.enterContext(patch.object(portal.threading, "Thread"))
        self.path.with_suffix(".started").touch()
        self.path.with_suffix(".error").write_text("PermissionError")
        self.path.with_suffix(".progress").write_text("old")
        self.assertIsNone(portal.start_scan(self.org, object()))
        lock = self.path.with_suffix(".lock")
        self.assertEqual(int(lock.read_text()), os.getpid())
        self.assertTrue(any(p.read_text()=="old" for p in self.folder.rglob("*.progress")))
        self.assertIsNotNone(portal.start_scan(self.org, object()))
        lock.unlink()
        self.path.write_text("{}")
        self.path.with_suffix(".error").touch()
        self.assertIsNotNone(portal.start_scan(self.org, object()))
        thread.assert_called_once()

    def market(self, *, qualify=False, damaged=False, concurrent=False):
        import threading
        from .hybrid_v55 import forward, live_fallback
        from .test_original_reconstruction import candidate
        source, dates = candidate()
        symbols = [f"FIX{i:04d}" for i in range(2470)]
        csv = "SYMBOL,SERIES\n" + "".join(f"{s},EQ\n" for s in symbols)
        response = SimpleNamespace(content=csv.encode(), status_code=200, raise_for_status=lambda: None)
        self.enterContext(patch.object(paper.requests, "get", return_value=response))
        master = "tradingsymbol,instrument_token,segment,instrument_type\n" + "".join(
            f"{s},{i+1},NSE,EQ\n" for i, s in enumerate(symbols))
        barrier = threading.Barrier(2, timeout=10) if concurrent else None
        self.quotes = 0
        self.initial = self.clock
        clocks = threading.local()
        def now():
            return getattr(clocks, "stamp", self.initial)
        def advance(seconds):
            clocks.stamp = now() + timedelta(seconds=seconds)
        self.advance = advance
        self.enterContext(patch.object(paper, "now", now))
        import time
        for module in (paper, forward, live_fallback):
            self.enterContext(patch.object(module, "time", SimpleNamespace(sleep=advance, monotonic=time.monotonic)))
        self.enterContext(patch.object(forward,"active_local_kite_session",return_value=("fixture","mock",8)))
        history = [[(OPEN.replace(year=d.year,month=d.month,day=d.day)+timedelta(minutes=5*k)).isoformat(), *v]
                   for d in paper.history_sessions(OPEN.date()) for k,v in source["history"][dates[0]].items()]
        def read(which, **params):
            if which == "instruments/NSE":
                if barrier: barrier.wait()
                return master
            if which == "quote":
                if isinstance(params["i"],str) or paper.offset(now())<15:
                    return {}
                self.quotes += 1
                retry = "_retry_deadline" in params
                result = {}
                for name in params["i"]:
                    n = int(name[-4:])
                    if n < 844 and (not retry or n >= 227):
                        if n%2: continue
                        stamp = OPEN
                    else:
                        stamp = now()
                    result[name] = dict(timestamp=stamp.isoformat(),volume=600000,
                        ohlc=dict(close=99,high=106 if qualify and n==2469 else 99))
                return result
            token = int(which.split("/")[2])
            if params["from"][:10] != str(OPEN.date()):
                return {"candles":history if token==2470 else []}
            if damaged and token==229:
                raise TimeoutError("synthetic outage")
            if which.endswith("/minute"):
                rows = {k:[105,105.5,104.8,105,1000] for k in range(15,25)}
                rows[15]=[105,106.03,104.8,106.01,1000]
                rows[16]=[106,120,105,119,1000]
                step = 1
            else:
                rows = source["opening"] if token==2470 else {k:[98,99,97,98,100] for k in range(3)}
                if damaged and token==228: rows.pop(2)
                step = 5
            return {"candles":[[(OPEN+timedelta(minutes=k*step)).isoformat(),*v] for k,v in rows.items()]}
        read.opening_scope = os.urandom(16)
        read.opening_guard = lambda: None
        self.enterContext(patch.object(paper,"connect",return_value=read))
        self.addCleanup(paper._opening_cache.pop,(read.opening_scope,OPEN,tuple(symbols)),None)
        self.counts = {}
        def hybrid():
            return list(forward.kite_observations(8, OPEN, lambda message, **kw:self.counts.update(kw), lambda:None))
        return hybrid

    def test_preopen_parallel_gap_recovery_and_windows_reader(self):
        from concurrent.futures import ThreadPoolExecutor
        self.clock = OPEN - timedelta(minutes=4,seconds=9)
        hybrid = self.market(concurrent=True)
        progress = self.path.with_suffix(".progress")
        progress.write_text("{}")
        # Real Windows sharing violation on a replace while the progress reader is open.
        with progress.open() as reader, ThreadPoolExecutor(2) as pool:
            other = pool.submit(hybrid)
            task = pool.submit(paper.main,self.folder,require_scoped=True)
            observations = other.result(timeout=30)
            reader.close()
            task.result(timeout=30)
        state = json.loads(self.path.read_text())
        diag = state["scanner"]["quote_diagnostics"]
        self.assertEqual((diag["initial_count"],diag["recovered_count"],diag["candle_excluded_count"]),(844,227,617))
        self.assertEqual((self.counts["fresh_quotes"],self.counts["quote_gaps"]),(1853,617))
        self.assertEqual(self.quotes,11)
        self.assertTrue(state["coverage_complete"])
        self.assertEqual(state["trades"],[])
        self.assertEqual(len(observations[0]["symbols"]),2470)
        self.assertFalse(any(observations[0]["fallback"].values()))

    def test_opening_close_qualification_and_late_independent_priority(self):
        from .hybrid_v55 import forward
        hybrid = self.market(qualify=True)
        commits = []
        paper.main(self.folder,require_scoped=True,on_committed=lambda state:commits.append(state["asof"]))
        self.assertTrue(commits)
        state = json.loads(self.path.read_text())
        self.assertEqual([(r["ticker"],r["entry_time"]) for r in state["trades"]],[("FIX2469","09:30")])
        self.advance(3600)
        self.assertRaises(ValueError,paper.main,self.folder)
        with self.assertRaises(forward.OriginalQualified):
            hybrid()
        self.assertEqual(self.counts["original_qualified"],1)

    def test_incomplete_opening_and_timeout_block_both(self):
        from .hybrid_v55 import forward
        hybrid = self.market(damaged=True)
        paper.main(self.folder,require_scoped=True,on_committed=lambda *_:self.fail("Invalid commit"))
        state = json.loads(self.path.read_text())
        self.assertFalse(state["coverage_complete"])
        self.assertEqual(state["missing_quotes"],2)
        with self.assertRaises(forward.Blocked):
            hybrid()

    def test_quote_coverage_matrix_and_bounded_recovery(self):
        symbols = [f"S{i}" for i in range(2470)]
        for count in (0,1,600,617,2470):
            with self.subTest(count=count):
                def read(kind, *, i, **kwargs):
                    return {name:dict(timestamp=(self.clock if int(name[5:])>=count else OPEN).isoformat(),
                                      volume=100,ohlc=dict(close=100,high=101))
                            for name in i if int(name[5:])>=count or int(name[5:])%2}
                quotes,gaps,diag=paper.collect_opening_quotes(read,symbols,OPEN,lambda *a,**kw:None)
                self.assertEqual(len(quotes)+len(gaps),2470)
                self.assertEqual(len(gaps),count)
                self.assertEqual(set(gaps),set(symbols[:count]))
                self.assertEqual(sum(row["retry_attempted"] for row in diag["per_symbol"].values()),min(count,600))
                self.assertEqual(diag["initial_reasons"].get("Quote older than 90 seconds",0),count//2)
                self.assertEqual(diag["initial_reasons"].get("Quote absent from broker response",0),(count+1)//2)
                with patch.object(paper,"opening_bars",return_value={}) as bars:
                    paper.recover_opening_exclusions(read,{},OPEN,gaps,{},diag,set(),self.clock+timedelta(seconds=1))
                    bars.assert_not_called()
                    self.assertEqual(len(gaps),count)

    def test_provider_throttling_and_timeout_are_not_missing_quotes(self):
        from apps.marketdata import local_kite_quotes, kite_read_limits
        self.enterContext(patch.object(local_kite_quotes,"active_local_kite_session",return_value=("fake","mock",8)))
        self.enterContext(patch.object(kite_read_limits.time,"sleep"))
        for outcome,label in ((SimpleNamespace(status_code=429),"HTTP 429"),(paper.requests.Timeout(),"timeout")):
            with patch.object(paper.requests,"get") as http:
                if isinstance(outcome,Exception): http.side_effect=outcome
                else: http.return_value=outcome
                stages=[]
                with self.assertRaises((paper.ProviderHTTPError,paper.requests.Timeout)):
                    paper.collect_opening_quotes(paper.connect(8,require_scoped=True),["TEST"],OPEN,
                        lambda msg,**kw:stages.append(msg))
                self.assertIn(label,stages[-1])
                self.assertEqual(http.call_count,2)

    def test_launch_edges_and_dead_owner(self):
        from .hybrid_v55 import forward
        self.enterContext(patch.object(portal,"read_local_kite_session",return_value=True))
        self.enterContext(patch.object(portal.threading,"Thread"))
        self.enterContext(patch.object(forward,"_guard"))
        for i,(h,m,s,allowed) in enumerate(((9,14,0,True),(9,29,59,True),(9,30,0,True),(9,30,59,True),
                                          (9,31,0,False),(9,39,0,False),(9,40,0,False))):
            self.clock=OPEN.replace(hour=h,minute=m,second=s)
            with patch.object(portal,"journal",return_value=self.folder/str(i)), patch.object(forward,"root",return_value=self.folder/str(i)/"hy"):
                self.assertEqual(portal.start_scan(self.org,None) is None,allowed)
                self.assertIsNone(forward.start_scan(self.org,None,20000))
        self.clock=OPEN
        lock=self.path.with_suffix(".lock")
        lock.write_text("2147483647")
        self.path.with_suffix(".started").touch()
        with patch.object(portal,"owner_gone",return_value=True), patch.object(portal,"journal_root",return_value=self.folder.parent):
            self.assertFalse(portal.paper_monitoring_active())
            self.assertFalse(portal.worker_active(lock))
            self.assertIsNone(portal.start_scan(self.org,None))
        self.assertTrue(portal.worker_active(lock))
        self.clock+=timedelta(days=1)
        self.assertIsNone(portal.start_scan(self.org,None))
