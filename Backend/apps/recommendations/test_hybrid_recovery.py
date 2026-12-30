import datetime as dt
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from apps.recommendations.hybrid_v55 import features as f
from apps.recommendations.hybrid_v55.sessions import historical_sessions, expected_bars

class RecoveryTests(TestCase):
    day = dt.date(2026, 12, 30)
    token = 123
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = patch.object(f, 'cache_root', return_value=Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)
        self.sessions = sorted(historical_sessions(self.day))[-280:]
        self.daily = {d: 100 for d in self.sessions}
        self.bars = {d: {i: [100,101,99,100,1] for i in expected_bars(self.token,d)}
                     for d in self.sessions if (self.day-d).days <= 365}
        self.d = self.sessions[-5]

    def run_case(self, read, **kw):
        f._save_symbol_cache(self.token,self.daily,self.bars)
        return f.validate_and_recover_symbol(read,'TEST',self.token,self.day,self.sessions[0],self.sessions,**kw)

    def test_rollover_needs_completed_prior_session_and_real_bars(self):
        tomorrow = self.day + dt.timedelta(days=1)
        sessions = historical_sessions(tomorrow)
        def check():
            return f._valid_history(self.token, tomorrow, self.daily, self.bars, sessions, self.sessions[0])
        with patch.object(f.paper, "now") as now:
            now.return_value = dt.datetime(2026, 12, 30, 10, 0, tzinfo=dt.timezone.utc)
            self.assertFalse(check())
            self.daily[self.day] = 100
            self.bars[self.day] = dict(self.bars[self.d])
            self.assertTrue(check())
            now.return_value -= dt.timedelta(seconds=1)
            self.assertFalse(check())
            now.return_value += dt.timedelta(days=1)
            self.bars[self.day][74] = [100, 99, 101, 100, 1]
            self.assertFalse(check())

    def test_older_seed_hole_is_disclosed(self):
        del self.daily[self.sessions[2]]
        evidence = {}
        self.assertTrue(self.run_case(None, evidence=evidence)[0])
        self.assertEqual(evidence['older_daily_gaps'], [str(self.sessions[2])])

    def test_interior_day_and_partial(self):
        del self.daily[self.d], self.bars[self.d]
        short = dt.date(2026,11,8)
        del self.bars[short][62]
        calls = []
        def read(path, **params):
            calls.append(params)
            d = dt.date.fromisoformat(params['from'][:10])
            self.assertEqual(str(d),params['to'][:10])
            times = ['00:00:00'] if path.endswith('/day') else [
                str((dt.datetime.combine(d,dt.time(9,15))+dt.timedelta(minutes=5*i)).time())
                for i in expected_bars(self.token,d)]
            return {'candles': [[f'{d}T{t}+0530',100,101,99,100,1] for t in times]}
        result = self.run_case(read)
        self.assertTrue(result[3])
        self.assertEqual(len(calls),3)
        self.assertEqual(len(result[2][1][short]),14)

    def test_errors_redacted_and_empty_distinct(self):
        del self.bars[self.d][20]
        for error, reason in [(RuntimeError('Kite data HTTP 403'), 'authentication'),
                              (RuntimeError('Kite data HTTP 429'), 'rate_limit'),
                              (RuntimeError('Kite data HTTP 503'), 'upstream_5xx'),
                              (TimeoutError('PRIVATE'), 'network'),
                              (RuntimeError('PRIVATE'), 'provider_error'),
                              ({'candles': []}, 'missing_data'),
                              ({'candles': None}, 'malformed_payload'),
                              ({'candles': [['PRIVATE']]}, 'malformed_payload')]:
            with self.subTest(reason=reason):
                evidence = {}
                def read(*args, **kwargs):
                    if isinstance(error, Exception):
                        raise error
                    return error
                self.assertEqual(self.run_case(read, evidence=evidence), (False,'missing_data',None,False))
                self.assertEqual(evidence['reason'], reason)
                self.assertNotIn('PRIVATE', str(evidence))

    def test_retry_via_shared_reader_and_no_leakage(self):
        from unittest.mock import Mock
        del self.bars[self.d][20]
        self.daily[self.day] = 900
        self.bars[self.day] = {0:[900,900,900,900,1]}
        row = [f'{self.d}T10:55:00+0530',100,101,99,100,1]
        read = Mock(side_effect=[TimeoutError(), {'candles':[row]}])
        evidence = {}
        self.assertFalse(self.run_case(read,evidence=evidence)[0])
        self.assertEqual(read.call_count,1)
        ok, _, (daily, bars), repaired = f.validate_and_recover_symbol(
            read,'TEST',self.token,self.day,self.sessions[0],self.sessions,evidence=evidence)
        self.assertTrue(ok and repaired)
        self.assertNotIn(self.day, daily)
        self.assertNotIn(self.day, bars)
        self.assertEqual(evidence['merged_slots'],{str(self.d):[20]})
        self.assertIn(self.day,f._load_symbol_cache(self.token)[0])

    def test_bad_rows_do_not_partially_commit(self):
        del self.bars[self.d][20]
        row = [f'{self.d}T10:55:00+0530',100,101,99,100,1]
        for bad in (row,[row[0],100,90,99,100,1],
                    [f'{self.d}T09:15:00+0530',*row[1:]],
                    [f'{self.day}T11:00:00+0530',*row[1:]]):
            evidence = {}
            self.run_case(lambda *a,**kw:{'candles':[row,bad]},evidence=evidence)
            self.assertEqual(evidence['reason'],'malformed_payload')
            self.assertNotIn(20,f._load_symbol_cache(self.token)[1][self.d])

    def test_no_cold_scan_or_ineligible_fetch(self):
        from unittest.mock import Mock
        read = Mock()
        self.bars.clear()
        evidence = {}
        self.run_case(read,evidence=evidence)
        self.assertEqual(evidence['reason'],'prewarm_required')
        self.assertEqual(f.validate_and_recover_symbol(read,'TEST',123,self.day,
                         self.sessions[-199],self.sessions)[1],'ineligible')
        read.assert_not_called()

    def test_prewarm_stops_on_auth_and_rechecks_incomplete(self):
        from unittest.mock import Mock
        for read in (Mock(side_effect=RuntimeError('Kite data HTTP 403')),Mock(return_value={'candles':[]})):
            report = f.prewarm_universe(read,{'A':123,'B':456},self.day,
                                        listing_dates=dict.fromkeys('AB',self.sessions[0]))
            self.assertEqual(report['warmed'],0)
            self.assertEqual(read.call_count,1 if read.side_effect else 8)
            self.assertEqual(report['not_attempted'],1 if read.side_effect else 0)

    def test_empty_daily_response_is_not_a_repair(self):
        self.daily[self.d] = 0
        evidence = {}
        result = self.run_case(lambda *a, **kw: {'candles': []}, evidence=evidence)
        self.assertFalse(result[0])
        self.assertEqual(evidence['merged_daily'], [])
