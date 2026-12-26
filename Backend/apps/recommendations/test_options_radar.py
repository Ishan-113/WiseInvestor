"""Offline deterministic Options Radar and tenant isolation tests."""
from datetime import datetime, timedelta
from copy import deepcopy
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User, Role
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization, OrganizationMembership
from .strategy_models import StrategyDefinition, StrategyAssignment, StrategyScan
from .options_radar import engine, service
from .options_radar.api import AssignedStrategySignals

CLOCK=datetime(2026,12,24,10,0,tzinfo=engine.IST)


def snapshot(clock=CLOCK):
    spot=10000
    last=clock.replace(minute=clock.minute//5*5,second=0,microsecond=0)
    prices=[]
    for k in range(9500,10501,50):
        # Positive bid/ask and verified timestamps; synthetic quotes only.
        row={"strike":k}
        for typ in ("CE","PE"):
            intrinsic=max(0,spot-k) if typ=="CE" else max(0,k-spot)
            price=max(10,120-abs(k-spot)*.4)+intrinsic
            row[typ]={"oi":10000 if (typ=="PE" and k==9800) or (typ=="CE" and k==10200) else 1000,
                      "oi_change":100,"iv":18,"bid":price-1,"ask":price+1,
                      "contract":f"NIFTY-FIXTURE-{k}-{typ}","observed_at":clock.isoformat()}
        prices.append(row)
    return {"symbol":"NIFTY","observed_at":clock.isoformat(),"expiry":"2026-12-31",
            "spot":spot,"lot_size":65,"daily_closes":[10000.]*70,
            "intraday_open":10000,"monthly_atm_iv":18,"monthly_expiry":"2027-01-28",
            "intraday_closes":[{"close":10000+(-1)**i*10,"completed_at":(last-timedelta(minutes=5*(5-i))).isoformat()} for i in range(6)],
            "chain":prices}


class RadarObserverPolicyTests(SimpleTestCase):
    def test_stale_non_atm_oi_cannot_drive_direction(self):
        for age in (91, -1):
            with self.subTest(age=age):
                s = snapshot()
                s['chain'][0]['CE']['observed_at'] = (CLOCK-timedelta(seconds=age)).isoformat()
                s['chain'][0]['CE']['oi'] = 10000000
                result = engine.analyze(s, CLOCK)
                self.assertFalse(result['eligible'])
                self.assertEqual(result['reason'], 'Option chain contains stale or future OI')
                self.assertNotIn('pcr', result)

    def _observer_snapshot_fixture(self, *, stale_age=None, monthly_retry=False, stale_strike=9900):
        from .options_radar import private_observer as observer
        data = object.__new__(observer.Data)
        data.index = {'instrument_token': 1}
        data.daily = [10000.] * 70
        data.oi0 = {}
        data.lot = 65
        data.near, data.monthly = '2026-12-29', '2027-01-25'
        data.near_rows = [{'strike': str(k), 'instrument_type': typ,
            'tradingsymbol': f'NEAR-{k}-{typ}', 'expiry': data.near}
            for k in range(9500, 10501, 50) for typ in ('CE', 'PE')]
        data.month_rows = [{'strike': '10000', 'instrument_type': typ,
            'tradingsymbol': f'MONTH-{typ}', 'expiry': data.monthly} for typ in ('CE', 'PE')]
        clock = CLOCK
        def quote(stamp):
            return {'timestamp': stamp.isoformat(), 'oi': 123,
                    'depth': {'buy':[{'price':100,'quantity':65}], 'sell':[{'price':101,'quantity':65}]}}
        def read(path, params):
            if path == 'quote':
                return {'NSE:NIFTY 50': {'last_price': 10000, 'timestamp': CLOCK.isoformat()}}
            return {'candles': [[(CLOCK-timedelta(minutes=5*(6-i))).isoformat(), 10000, 10000, 10000, 10000, 1] for i in range(6)]}
        def quoted(rows):
            nonlocal clock
            if len(rows) == 2 and monthly_retry:
                clock = CLOCK + timedelta(seconds=2)
            packets = {}
            for row in rows:
                key = row['tradingsymbol']
                if monthly_retry and len(rows) > 2 and key.startswith('MONTH'):
                    continue
                ts = CLOCK-timedelta(seconds=stale_age) if stale_age is not None and key == f'NEAR-{stale_strike}-CE' else clock
                packets['NFO:'+key] = quote(ts)
            return packets
        data.get, data.quoted = read, quoted
        with patch.object(observer, 'DATE', CLOCK.date()), patch.object(observer, 'now', side_effect=lambda:clock), patch.object(observer, 'implied', return_value=18), patch.object(observer, 'log'):
            return data.snapshot()

    def test_stale_or_future_near_atm_quote_is_missing_chain_data(self):
        for age in (91, -1):
            with self.subTest(age=age), self.assertRaisesRegex(RuntimeError, 'near-ATM gaps'):
                self._observer_snapshot_fixture(stale_age=age)

    def test_monthly_retry_revalidates_near_chain_at_final_observed_time(self):
        with self.assertRaisesRegex(RuntimeError, 'near-ATM gaps'):
            self._observer_snapshot_fixture(stale_age=89, monthly_retry=True)

    def test_fresh_chain_and_tolerated_far_missing_pair(self):
        s, diag = self._observer_snapshot_fixture()
        self.assertEqual(len(s['chain']), 21)
        self.assertFalse(diag['partial_chain'])
        self.assertEqual(s['monthly_atm_iv'], 18)
        s, diag = self._observer_snapshot_fixture(stale_age=91, stale_strike=9500)
        self.assertEqual(len(s['chain']), 20)
        self.assertTrue(diag['partial_chain'])
        self.assertNotIn(9500, {r['strike'] for r in s['chain']})

    def test_auth_failure_stops_observer_as_blocked_not_finished(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from .options_radar import private_observer as observer
        for status in (401, 403):
            with self.subTest(status=status), TemporaryDirectory() as tmp:
                folder = Path(tmp)
                with patch.multiple(observer, DATE=CLOCK.date(), LOCK=folder/'scan.lock', LOG=folder/'scan.jsonl', SUMMARY=folder/'summary.json'), patch.object(observer, 'now', return_value=CLOCK), patch.object(observer, 'Data') as data, patch.object(observer, 'save') as save:
                    data.return_value.snapshot.side_effect = RuntimeError(f'Kite market-data HTTP {status}')
                    observer.main()
                    result = save.call_args.args[0]
                    self.assertEqual(result['status'], 'blocked')
                    self.assertEqual(result['errors'], 1)
                    self.assertFalse(result['open'])
                    self.assertFalse((folder/'scan.lock').exists())

    def test_quote_response_crossing_market_close_cannot_fill_paper_exit(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from .options_radar import private_observer as observer
        prefetch = [CLOCK, CLOCK+timedelta(minutes=3), CLOCK+timedelta(minutes=4), CLOCK.replace(hour=15,minute=29,second=59)]
        clock = prefetch[0]
        index = 0
        def sleep(_):
            nonlocal clock
            if index < len(prefetch):
                clock = prefetch[index]
        def quote():
            nonlocal clock, index
            index += 1
            if index == len(prefetch):
                clock = CLOCK.replace(hour=15,minute=30)
            return {'observed_at':clock.isoformat(),'lot_size':65,'expiry':'2026-12-29','monthly_expiry':'2027-01-25'}, {'partial_chain':False}
        best = {'key':'bull_put_spread','name':'Bull Put Spread','legs':[
            {'side':'BUY','type':'PE','strike':9900}, {'side':'SELL','type':'PE','strike':10000}]}
        decision = {'eligible':True,'view':'bullish','confidence':100,'best':best,'expiry':'2026-12-29'}
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch.multiple(observer, DATE=CLOCK.date(), LOCK=folder/'scan.lock'), patch.object(observer,'now',side_effect=lambda:clock), patch.object(observer.time,'sleep',side_effect=sleep), patch.object(observer,'Data') as data, patch.object(observer,'log'), patch.object(observer,'save') as save, patch.object(observer,'analyze',return_value=decision), patch.object(observer,'execution_quotes',side_effect=[[5,10],[5,5],[5,5]]) as fills:
                data.return_value.snapshot.side_effect=quote
                observer.main()
                result=save.call_args.args[0]
                self.assertEqual(result['simulated_entries'],1)
                self.assertEqual(result['status'],'unresolved_paper_position')
                self.assertEqual(result['closed'],[])
                self.assertTrue(result['open'])
                self.assertEqual(fills.call_count,2)

    def test_distinct_monthly_selector(self):
        from datetime import date
        from .options_radar.observer_policy import select_expiries
        exp=["2026-12-29","2027-01-05","2027-01-12","2027-01-25"]
        rows = [dict(expiry=exp[-1], tradingsymbol="NIFTY27JAN25000"+side,
                     strike="25000", instrument_type=side) for side in ("CE","PE")]
        with self.assertRaisesRegex(RuntimeError, "Unverified monthly expiry"):
            select_expiries(exp[:-1], date(2026,12,24))
        self.assertEqual(select_expiries(exp,date(2026,12,24),contracts=rows),("2026-12-29","2027-01-25"))
        self.assertEqual(select_expiries(exp,date(2026,12,22),contracts=rows),("2026-12-29","2027-01-25"))
        with self.assertRaises(RuntimeError):select_expiries(["2026-12-29"],date(2026,12,22))

    def test_truncated_master_cannot_promote_a_weekly_to_monthly(self):
        from .options_radar import private_observer as observer
        nse = "tradingsymbol,exchange,instrument_token\nNIFTY 50,NSE,1\n"
        header = "name,instrument_type,expiry,tradingsymbol,strike,lot_size\n"
        def pair(expiry, code):
            return "".join(f"NIFTY,{side},{expiry},NIFTY{code}25000{side},25000,65\n"
                           for side in ("CE", "PE"))
        base = header + pair("2026-12-29", "26DEC") + pair("2027-01-05", "27105")
        monthly = pair("2027-01-25", "27JAN")
        duplicate = monthly.splitlines(keepends=True)[0].replace("25000", "24200")
        for tail in (monthly + duplicate * 2, "", pair("2027-01-12", "27112"), pair("2027-01-19", "27119"),
                     monthly.splitlines()[0], monthly.replace("27JAN", "27FEB"),
                     monthly.replace(",25000,65", ",25000.5,65")):
            with self.subTest(tail=tail), patch.object(observer, "DATE", CLOCK.date()), \
                    patch.object(observer.Data, "get", side_effect=[nse, base + tail]) as get:
                with self.assertRaisesRegex(RuntimeError, "Unverified monthly expiry"):
                    object.__new__(observer.Data).init()
                self.assertEqual(get.call_count, 2)
        monthly = monthly.replace(",25000,65", ",25000.00,65")
        history = {"candles": [["2026-12-23", 0, 0, 0, 10000]] * 50}
        with patch.object(observer, "DATE", CLOCK.date()), patch.object(observer, "log"), \
                patch.object(observer.Data, "get", side_effect=[nse, base + monthly, history]):
            data = object.__new__(observer.Data)
            data.init()
            self.assertEqual((data.near, data.monthly), ("2026-12-29", "2027-01-25"))

    def test_monthly_missing_data_diagnostics(self):
        from .options_radar.observer_policy import monthly_iv_issue
        q={"timestamp":CLOCK.isoformat()}
        v={"observed_at":CLOCK.isoformat(),"bid":10,"ask":11,"iv":14}
        self.assertIsNone(monthly_iv_issue(q,v,CLOCK))
        self.assertEqual(monthly_iv_issue(q,dict(v,iv=0),CLOCK),"implied volatility unavailable from price")
        self.assertEqual(monthly_iv_issue(q,dict(v,bid=0),CLOCK),"missing or crossed bid/ask")
        self.assertEqual(monthly_iv_issue(q,v,CLOCK+timedelta(seconds=100)),"stale or future quote")
        self.assertEqual(monthly_iv_issue({},None,CLOCK),"missing quote or timestamp")
    def test_analysis_runs_until_close_without_late_entries(self):
        from .options_radar.observer_policy import session_open, scan_window, entry_window
        for hour,minute in ((14,30),(15,11),(15,29)):
            clock=CLOCK.replace(hour=hour,minute=minute)
            self.assertTrue(session_open(clock))
            self.assertTrue(scan_window(clock))
            self.assertFalse(entry_window(clock))
        close=CLOCK.replace(hour=15,minute=30)
        self.assertFalse(session_open(close))
        self.assertFalse(scan_window(close))
        self.assertFalse(entry_window(close))
        self.assertTrue(entry_window(CLOCK.replace(hour=14,minute=29)))

    def test_bounded_kite_retry_and_error_label(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from .options_radar.observer_policy import retry_read
        from .options_radar.paper_report import reason_label
        import requests
        fetch=Mock(side_effect=[SimpleNamespace(status_code=504),SimpleNamespace(status_code=200)])
        sleep=Mock()
        response,retries=retry_read(fetch,sleep=sleep)
        self.assertEqual((response.status_code,retries,fetch.call_count),(200,1,2))
        fetch=Mock(return_value=SimpleNamespace(status_code=504))
        response,retries=retry_read(fetch,sleep=Mock())
        self.assertEqual((response.status_code,retries,fetch.call_count),(504,2,3))
        for status in (401,403,429):
            fetch=Mock(return_value=SimpleNamespace(status_code=status))
            self.assertEqual(retry_read(fetch,sleep=Mock())[1],0)
            self.assertEqual(fetch.call_count,1)
        fetch=Mock(side_effect=[requests.Timeout(),SimpleNamespace(status_code=200)])
        self.assertEqual(retry_read(fetch,sleep=Mock())[1],1)
        self.assertEqual(reason_label("Kite market-data HTTP 504",data_error=True),"Kite gateway timeout (504)")

class RadarMathTests(SimpleTestCase):
    def assert_rejected(self, data, reason, *, clock=CLOCK):
        result=engine.analyze(data,clock)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"],reason)
        self.assertNotIn("best",result)

    def test_expiry_provenance_required(self):
        for field, label in (("expiry","Contract expiry"), ("monthly_expiry","Monthly expiry")):
            for value in (None, "", "2026-12-32", "2027-1-2", 123):
                with self.subTest(field=field,value=value):
                    data=snapshot()
                    data[field]=value
                    self.assert_rejected(data,label+" required in YYYY-MM-DD format")
            with self.subTest(missing=field):
                data=snapshot()
                del data[field]
                self.assert_rejected(data,label+" required in YYYY-MM-DD format")
        data=snapshot()
        data["monthly_expiry"]="2026-12-28"
        self.assert_rejected(data,"Distinct later monthly expiry required")

    def test_only_completed_contiguous_session_bars(self):
        for delta, reason in (
            (-5, "Gap or duplicate in five-minute candles"),
            (5, "Gap or duplicate in five-minute candles"),
            (1, "Intraday close is not on a five-minute boundary"),
            (-20, "Intraday close outside the current trading session"),
        ):
            with self.subTest(delta=delta):
                data=snapshot()
                first=data["intraday_closes"][0]
                first["completed_at"]=(datetime.fromisoformat(first["completed_at"])+timedelta(minutes=delta)).isoformat()
                self.assert_rejected(data,reason)
        data=snapshot()
        data["intraday_closes"][-1]["completed_at"]=(CLOCK+timedelta(minutes=5)).isoformat()
        self.assert_rejected(data,"Intraday candle not yet completed")
        data=snapshot()
        for bar in data["intraday_closes"]:
            bar["completed_at"]=(datetime.fromisoformat(bar["completed_at"])-timedelta(minutes=5)).isoformat()
        self.assert_rejected(data,"Latest completed five-minute candle missing")

    def test_intraday_close_and_timestamp_required(self):
        for field,value,reason in (
            ("completed_at",None,"Missing or invalid intraday completion timestamp"),
            ("completed_at","2026-12-24T09:35:00","Missing or invalid intraday completion timestamp"),
            ("close",None,"Missing or invalid intraday closing price"),
            ("close",0,"Missing or invalid intraday closing price"),
        ):
            with self.subTest(field=field,value=value):
                data=snapshot()
                bar=data["intraday_closes"][0]
                if value is None:
                    del bar[field]
                else:
                    bar[field]=value
                self.assert_rejected(data,reason)
        data=snapshot()
        data["intraday_closes"].pop()
        self.assert_rejected(data,"Waiting for six completed five-minute candles")
        del data["intraday_closes"]
        self.assert_rejected(data,"Missing intraday candles")

    def test_earliest_six_closes_and_nonboundary_observation(self):
        for at in (CLOCK.replace(hour=9,minute=45), CLOCK.replace(minute=4,second=59)):
            data=snapshot(at)
            self.assertTrue(engine.analyze(data,at)["eligible"])
        early=CLOCK.replace(hour=9,minute=40)
        self.assert_rejected(snapshot(early),"Intraday close outside the current trading session",clock=early)

    def test_analysis_after_entry_cutoff_is_real_but_cannot_be_eligible(self):
        before=CLOCK.replace(hour=14,minute=29)
        after=CLOCK.replace(hour=14,minute=31)
        first=engine.analyze(snapshot(before),before)
        self.assertNotEqual(first.get("reason"),"Outside entry window")
        self.assertEqual(engine.analyze(snapshot(before),before+timedelta(seconds=61))["reason"],"Outside entry window")
        closed=engine.analyze(snapshot(after),after)
        self.assertEqual(closed["reason"],"Outside entry window")
        analysis=engine.analyze(snapshot(after),after,analysis_only=True)
        self.assertEqual(analysis["view"],"neutral")
        self.assertEqual(analysis["confidence"],100)
        self.assertTrue(analysis["analysis_only"])
        self.assertFalse(analysis["eligible"])
        end=CLOCK.replace(hour=15,minute=30)
        self.assertEqual(engine.analyze(snapshot(end),end,analysis_only=True)["reason"],"Outside analysis window")

    def test_expiry_term_structure_and_low_iv_are_distinct(self):
        s=snapshot()
        s["expiry"]="2026-12-29";s["monthly_expiry"]="2027-01-25"
        for row in s["chain"]:
            for typ in ("CE","PE"):row[typ]["iv"]=10
        r=engine.analyze(s,CLOCK)
        self.assertEqual(r["calendar_dte"],5)
        self.assertFalse(r["volatility_checks"]["expiry_near"])
        self.assertTrue(r["volatility_checks"]["low_iv"])
        self.assertIn("ATM IV below 13.5%",r["reason"])
        self.assertNotIn("Expiry within one",r["reason"])
        s["monthly_expiry"]=s["expiry"]
        self.assertEqual(engine.analyze(s,CLOCK)["reason"],"Distinct later monthly expiry required")
    def test_neutral_confidence_not_directional_bug(self):
        result=engine.analyze(snapshot(),CLOCK)
        self.assertEqual(result["view"],"neutral")
        self.assertEqual(result["confidence"],100)
        self.assertTrue(result["candidates"])
        self.assertTrue(all(c["key"] in engine.ALLOWED for c in result["candidates"]))
        for c in result["candidates"]:
            self.assertGreater(c["max_loss"],0)
            self.assertGreater(c["max_profit"],0)
            self.assertEqual(c["legs"][0]["side"],"BUY")
            self.assertEqual(len(c["legs"]),4)
            self.assertAlmostEqual(c["max_profit"],c["credit"]*65,places=1)

    def test_invalid_data_fails_closed(self):
        s=snapshot()
        s["chain"][10]["CE"]["bid"]=0
        self.assertFalse(engine.analyze(s,CLOCK)["eligible"])
        self.assertFalse(engine.analyze(snapshot(),CLOCK+timedelta(seconds=91))["eligible"])
        self.assertFalse(engine.analyze(snapshot(),CLOCK-timedelta(seconds=1))["eligible"])
        s=snapshot()
        s["expiry"]="2026-12-24"
        self.assertFalse(engine.analyze(s,CLOCK)["eligible"])
        s=snapshot()
        s["lot_size"]=0
        self.assertFalse(engine.analyze(s,CLOCK)["eligible"])

    def test_low_iv_not_selling(self):
        s=snapshot()
        for row in s["chain"]:
            for typ in ("CE","PE"):
                row[typ]["iv"]=10
        result=engine.analyze(s,CLOCK)
        self.assertEqual(result["view"],"volatile")
        self.assertEqual(result["confidence"],0)
        self.assertFalse(result["eligible"])

    def test_missing_hedge_never_naked(self):
        s=snapshot()
        for row in s["chain"]:
            if row["strike"]!=10000:
                row["PE"]["bid"]=0
                row["CE"]["bid"]=0
        result=engine.analyze(s,CLOCK)
        self.assertFalse(result["eligible"])
        self.assertNotIn("best",result)


class StrategyTenantTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name="Radar Alpha",slug="radar-alpha",code="RADAR-A")
        self.other=Organization.objects.create(name="Radar Beta",slug="radar-beta",code="RADAR-B")
        member_role=ensure_default_role(Role.RoleName.ORG_MEMBER)
        analyst_role=ensure_default_role(Role.RoleName.RESEARCH_ANALYST)
        self.user=User.objects.create_user(email="radar-member@example.test",password="fixture-password",is_verified=True)
        self.analyst=User.objects.create_user(email="radar-analyst@example.test",password="fixture-password",is_verified=True)
        self.foreign=User.objects.create_user(email="radar-other@example.test",password="fixture-password",is_verified=True)
        self.mem=OrganizationMembership.objects.create(organization=self.org,user=self.user,role=member_role)
        self.analyst_mem=OrganizationMembership.objects.create(organization=self.org,user=self.analyst,role=analyst_role)
        self.foreign_mem=OrganizationMembership.objects.create(organization=self.other,user=self.foreign,role=member_role)
        self.strategy=StrategyDefinition.objects.create(organization=self.org,code=engine.CODE,name="Radar",version=engine.VERSION,symbols=["NIFTY"])
        self.factory=APIRequestFactory()

    def feed(self,user,org):
        r=self.factory.get("/api/v1/recommendations/strategy-signals/",HTTP_X_ORGANIZATION_ID=str(org.id))
        force_authenticate(r,user)
        return AssignedStrategySignals.as_view()(r)

    def test_strategy_default_disabled_scope_and_multiple_assignments(self):
        self.assertFalse(self.strategy.enabled)
        with self.assertRaises(ValidationError):
            StrategyAssignment.objects.create(strategy=self.strategy,membership=self.foreign_mem)
        StrategyAssignment.objects.create(strategy=self.strategy,membership=self.mem)
        other=StrategyDefinition.objects.create(organization=self.org,code="another",name="Another")
        StrategyAssignment.objects.create(strategy=other,membership=self.mem)
        data=self.feed(self.user,self.org).data["data"]
        self.assertEqual(len(data["strategies"]),2)
        self.assertEqual(data["signals"],[])
        self.assertEqual(self.feed(self.foreign,self.other).data["data"]["strategies"],[])

    def test_investor_questionnaire_one_match_and_persist_original(self):
        from .preferences import StrategyPreferences, v55_selected
        from .strategy_models import StrategyPreference
        def request(method, payload=None, org=self.org, user=self.user):
            path="/api/v1/recommendations/strategy-preferences/"
            r = (self.factory.post(path, payload, format="json", HTTP_X_ORGANIZATION_ID=str(org.id))
                 if method == "POST" else self.factory.get(path, HTTP_X_ORGANIZATION_ID=str(org.id)))
            force_authenticate(r, user)
            return StrategyPreferences.as_view()(r)
        self.strategy.enabled=True
        self.strategy.save(update_fields=["enabled"])
        StrategyAssignment.objects.create(strategy=self.strategy,membership=self.mem)
        self.assertTrue(v55_selected(self.user,self.org.pk))
        self.assertFalse(request("GET").data["data"]["completed"])
        self.assertEqual(request("POST", {"selected":["v55-long",self.strategy.code]}).status_code,400)
        answers={"experience":"cash","capital":"allocated","loss":"risk","market":["equity","options"],"availability":"monitor"}
        payload={"action":"preview","questionnaire_version":3,"answers":answers}
        self.assertEqual(request("POST",{**payload,"answers":{**answers,"market":["equity","unsure"]}}).status_code,400)
        preview=request("POST",payload)
        self.assertEqual(preview.data["data"]["match"]["code"],"v55-long")
        self.assertFalse(StrategyPreference.objects.filter(membership=self.mem).exists())
        self.assertEqual(request("POST",{**payload,"action":"confirm","match_code":self.strategy.code}).status_code,400)
        response=request("POST",{**payload,"action":"confirm","match_code":"v55-long"})
        self.assertEqual(response.data["data"]["selected"],["v55-long"])
        self.assertTrue(request("GET").data["data"]["completed"])
        pref=StrategyPreference.objects.get(membership=self.mem)
        first=pref.initial_answers
        self.assertEqual(self.feed(self.user,self.org).data["data"]["strategies"],[])
        self.assertTrue(v55_selected(self.user,self.org.pk))
        self.assertTrue(v55_selected(self.foreign,self.other.pk))
        self.assertEqual(request("GET",org=self.other).status_code,403)
        changed={**answers,"loss":"avoid"}
        result=request("POST",{**payload,"answers":changed})
        self.assertIsNone(result.data["data"]["match"]["code"])
        self.assertEqual(request("POST",{**payload,"action":"confirm","answers":changed,"match_code":"v55-long"}).status_code,400)
        result=request("POST",{**payload,"action":"confirm","answers":changed,"match_code":None})
        self.assertTrue(result.data["data"]["completed"])
        self.assertEqual(result.data["data"]["selected"],[])
        self.assertFalse(v55_selected(self.user,self.org.pk))
        pref.refresh_from_db()
        self.assertEqual(pref.initial_answers,first)
        self.assertEqual(pref.answers["answers"],changed)
        self.assertEqual(self.feed(self.user,self.org).data["data"]["signals"],[])

    def test_two_ranked_matches_only_and_no_disabled_third(self):
        from .preferences import StrategyPreferences
        from .strategy_models import StrategyPreference
        for code in ("first","second","third"):
            strategy=StrategyDefinition.objects.create(organization=self.org,code=code,name=code,enabled=(code!="third"))
            StrategyAssignment.objects.create(strategy=strategy,membership=self.mem)
        def rule(code,score):
            return lambda member,answers: {"code":code,"name":code,"score":score,"reasons":["Fixture"]}
        answers={"experience":"cash","capital":"allocated","loss":"risk","market":["equity"],"availability":"monitor"}
        base={"questionnaire_version":3,"answers":answers}
        def request(body):
            r=self.factory.post("/api/v1/recommendations/strategy-preferences/",body,format="json",HTTP_X_ORGANIZATION_ID=str(self.org.pk))
            force_authenticate(r,self.user)
            return StrategyPreferences.as_view()(r)
        with patch("apps.recommendations.preferences.MATCH_RULES",(rule("third",99),rule("second",4),rule("first",5),rule("v55-long",3))):
            preview=request({**base,"action":"preview"})
            self.assertEqual([m["code"] for m in preview.data["data"]["match"]["matches"]],["first","second"])
            self.assertEqual(request({**base,"action":"confirm","selected_codes":["first","second","v55-long"]}).status_code,400)
            self.assertEqual(request({**base,"action":"confirm","selected_codes":["third"]}).status_code,400)
            self.assertEqual(request({**base,"action":"confirm","selected_codes":["first","first"]}).status_code,400)
            res=request({**base,"action":"confirm","selected_codes":["first","second"]})
            self.assertEqual(res.status_code,200)
            self.assertEqual(res.data["data"]["selected"],["first","second"])
            self.assertEqual(StrategyPreference.objects.get(membership=self.mem).codes,["first","second"])

    def test_private_paper_import_is_idempotent_and_never_published(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.test import Client, override_settings
        from django.urls import reverse
        from .options_radar.paper_report import ingest
        from .strategy_models import RadarPaperSession
        from django.utils import timezone
        with TemporaryDirectory() as directory, override_settings(DEBUG=True):
            path=Path(directory)
            summary=path/"paper.json"; ledger=path/"paper.jsonl"
            day=CLOCK.date()
            obs=CLOCK+timedelta(minutes=3)
            summary.write_text(json.dumps({"started_at":CLOCK.isoformat(),"last_observation":obs.isoformat(),
                "status":"monitoring","scans":1,"eligible":0,"confirmed":0,"simulated_entries":0,
                "errors":0,"net_pnl":0,"closed":[],"open":None,
                "last_scan":{"view":"bearish","confidence":44,"reason":"Volatility/expiry risk unsuitable for selling","best":{"raw_quote":"SECRET_QUOTE"}}}))
            ledger.write_text(json.dumps({"at":obs.isoformat(),"event":"scan",
                "decision":{"eligible":False,"view":"bearish","confidence":44,"volatility_checks":{"low_iv":True,"term_spike":False},"reason":"Volatility/expiry risk unsuitable for selling","quote":"SECRET_QUOTE"}})+"\n")
            row,changed=ingest(self.strategy,day,summary,ledger)
            self.assertTrue(changed)
            self.assertEqual(row.summary["scans"],1)
            self.assertEqual(row.summary["volatility_counts"],{"low_iv":1})
            self.assertNotIn("SECRET_QUOTE",json.dumps(row.summary)+json.dumps(row.history))
            self.assertFalse(ingest(self.strategy,day,summary,ledger)[1])
            self.assertEqual(RadarPaperSession.objects.count(),1)
            # A flat interrupted session is preserved across a new observation window.
            resumed=path/"resumed.json"; resumed_log=path/"resumed.jsonl"
            next_start=obs+timedelta(minutes=20)
            next_obs=next_start+timedelta(minutes=3)
            payload=json.loads(summary.read_text())
            payload.update(started_at=next_start.isoformat(),last_observation=next_obs.isoformat(),scans=1)
            resumed.write_text(json.dumps(payload))
            resumed_log.write_text(json.dumps({"at":next_obs.isoformat(),"event":"scan",
                "decision":{"eligible":False,"view":"volatile","confidence":0,"reason":"Volatility/expiry risk unsuitable for selling"}})+"\n")
            combined,changed=ingest(self.strategy,day,resumed,resumed_log,prior_files=(summary,ledger))
            self.assertTrue(changed)
            self.assertEqual(combined.summary["scans"],2)
            self.assertEqual(combined.summary["prior_scans"],1)
            self.assertEqual([x["event"] for x in combined.history],["Scan","Observer resumed","Scan"])
            self.assertFalse(ingest(self.strategy,day,resumed,resumed_log,prior_files=(summary,ledger))[1])
            self.assertEqual(StrategyScan.objects.count(),0)
            self.assertEqual(self.feed(self.user,self.org).data["data"]["signals"],[])
            c=Client(HTTP_HOST="localhost");c.force_login(self.analyst)
            url=reverse("org_portal:strategy_desk",kwargs={"organization_slug":self.org.slug})
            response=c.get(url,{"strategy":self.strategy.code})
            self.assertContains(response,"Options Radar paper session")
            self.assertContains(response,"Volatility filter (legacy; specific cause not recorded)")
            self.assertContains(response,"Auto refresh: 3 min")
            self.assertContains(response,"Private Kite data feed")
            self.assertContains(response,"Last successful strategy scan")
            self.assertContains(response,"Model confidence")
            self.assertContains(response,'>FNO</span>')
            self.assertNotContains(response,'>Research only</span>')
            self.assertEqual(response.context["paper_latest_decision"],{"view":"volatile","confidence":0})
            self.assertEqual([x.get("confidence") for x in response.context["paper_history"]],[0,None,44])
            self.assertContains(response,"Kite market data")
            self.assertContains(response,"Feed verified")
            self.assertNotContains(response,"Not configured")
            self.assertContains(response,"Customer publication disabled")
            self.assertNotContains(response,"SECRET_QUOTE")
            fragment=c.get(url,{"strategy":self.strategy.code,"paper_panel":"1"})
            self.assertContains(fragment,"Successful scans")
            self.assertIn("no-store",fragment["Cache-Control"])
            self.assertEqual(c.get(url,{"strategy":self.strategy.code,"paper_panel":"1"},REMOTE_ADDR="192.0.2.10").status_code,403)
            with override_settings(ALLOWED_HOSTS=["localhost","evil.example.test"]):
                for headers in ({"HTTP_HOST":"evil.example.test"},{"HTTP_X_FORWARDED_FOR":"192.0.2.10"},
                                {"HTTP_FORWARDED":"for=192.0.2.10"},{"HTTP_X_FORWARDED_HOST":"evil.example.test"},
                                {"HTTP_X_REAL_IP":"192.0.2.10"},{"HTTP_X_FORWARDED_PROTO":"https"}):
                    self.assertEqual(c.get(url,{"strategy":self.strategy.code,"paper_panel":"1"},**headers).status_code,403)
                    self.assertNotContains(c.get(url,{"strategy":self.strategy.code},**headers),"Options Radar paper session")
            c.force_login(self.foreign)
            self.assertNotEqual(c.get(url,{"strategy":self.strategy.code,"paper_panel":"1"}).status_code,200)
            c.force_login(self.user)
            self.assertNotEqual(c.get(url,{"strategy":self.strategy.code,"paper_panel":"1"}).status_code,200)
        with override_settings(DEBUG=False):
            c.force_login(self.analyst)
            self.assertEqual(c.get(url,{"strategy":self.strategy.code,"paper_panel":"1"}).status_code,403)

    def test_confidence_metadata_is_bounded_and_missing_is_not_zero(self):
        from .options_radar.paper_report import decision_metadata
        self.assertEqual(decision_metadata({"view":"bearish","confidence":44}),{"view":"bearish","confidence":44})
        self.assertEqual(decision_metadata({"view":"volatile","confidence":0}),{"view":"volatile","confidence":0})
        for value in (None,True,-1,101,float("nan"),"99"):
            self.assertIsNone(decision_metadata({"view":"bearish","confidence":value})["confidence"])
        self.assertIsNone(decision_metadata({"view":"unknown","confidence":0})["confidence"])

    def test_late_publication_rejected_even_if_candidate_is_fresh(self):
        self.strategy.enabled=True
        self.strategy.save(update_fields=["enabled"])
        close=CLOCK.replace(hour=14,minute=30)
        scan=StrategyScan.objects.create(strategy=self.strategy,version=engine.VERSION,symbol="NIFTY",
            observed_at=close-timedelta(seconds=30),expires_at=close+timedelta(seconds=60),source="Fixture",
            result={"confirmed":True},status="candidate")
        with self.assertRaisesMessage(ValidationError,"Entry window is closed"):
            service.publish_scan(scan,self.analyst,close)
        scan.refresh_from_db()
        self.assertEqual(scan.status,"candidate")
    def test_local_observer_command_is_scoped_and_never_runs_in_production(self):
        from django.core.management import call_command, CommandError
        from django.test import override_settings
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory, patch("apps.recommendations.management.commands.observe_radar_paper.run_observer") as run:
            with override_settings(DEBUG=False), self.assertRaises(CommandError):
                call_command("observe_radar_paper",organization=self.org.slug,output_directory=directory)
            run.assert_not_called()
            with override_settings(DEBUG=True):
                call_command("observe_radar_paper",organization=self.org.slug,output_directory=directory)
                self.assertEqual(run.call_args.args[0],self.org.pk)
                with self.assertRaises(CommandError):
                    call_command("observe_radar_paper",organization="unregistered-tenant",output_directory=directory)
            self.assertEqual(run.call_count,1)
    def test_private_activity_history_collapses_and_paginates(self):
        from django.test import Client, override_settings
        from django.urls import reverse
        from .strategy_models import RadarPaperSession
        history=[{"at":(CLOCK+timedelta(minutes=i)).isoformat(),"event":"Scan","result":f"Fixture event {i:02d}","eligible":False} for i in range(25)]
        RadarPaperSession.objects.create(strategy=self.strategy,day=CLOCK.date(),observed_at=CLOCK+timedelta(minutes=24),
            summary={"status":"finished","scans":25,"net_pnl":"0.00"},history=history)
        client=Client(HTTP_HOST="localhost"); client.force_login(self.analyst)
        url=reverse("org_portal:strategy_desk",kwargs={"organization_slug":self.org.slug})
        with override_settings(DEBUG=True):
            first=client.get(url,{"strategy":self.strategy.code})
            self.assertContains(first,'id="radar-activity-history" ')
            self.assertNotContains(first,'id="radar-activity-history" open')
            self.assertContains(first,"Page 1 of 3")
            self.assertContains(first,"Fixture event 24")
            self.assertNotContains(first,"Fixture event 14")
            self.assertEqual(len(first.context["paper_history"]),10)
            second=client.get(url,{"strategy":self.strategy.code,"paper_page":2})
            self.assertContains(second,'id="radar-activity-history" open')
            self.assertContains(second,"Page 2 of 3")
            self.assertContains(second,"Fixture event 14")
            self.assertNotContains(second,"Fixture event 24")
            third=client.get(url,{"strategy":self.strategy.code,"paper_page":3,"paper_panel":"1"})
            self.assertContains(third,"Page 3 of 3")
            self.assertContains(third,"Fixture event 00")
            self.assertEqual(len(third.context["paper_history"]),5)
            self.assertFalse(third.context["paper_page"].has_next())

    def test_portal_permissions_and_assignment(self):
        from django.test import Client
        from django.urls import reverse
        admin=User.objects.create_user(email="radar-admin@example.test",password="fixture-password",is_verified=True)
        OrganizationMembership.objects.create(organization=self.org,user=admin,role=ensure_default_role(Role.RoleName.ORG_ADMIN))
        path=reverse("org_portal:strategy_desk",kwargs={"organization_slug":self.org.slug})
        c=Client()
        c.force_login(admin)
        response=c.get(path)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,"Strategy desk")
        response=c.post(path,{"action":"assign","strategy":self.strategy.pk,"member":self.mem.pk,"enabled":"1"})
        self.assertEqual(response.status_code,302)
        self.assertTrue(StrategyAssignment.objects.filter(strategy=self.strategy,membership=self.mem,enabled=True).exists())
        from apps.executions.models import StrategyQuantityLimit
        response=c.post(path,{"action":"quantity_limit","strategy_code":"v55-long","max_quantity":"25"})
        self.assertEqual(response.status_code,302)
        self.assertEqual(StrategyQuantityLimit.objects.get(organization=self.org,strategy_code="v55-long").max_quantity,25)

        response=c.post(path,{"action":"assign","strategy":self.strategy.pk,"member":self.foreign_mem.pk,"enabled":"1"})
        self.assertEqual(response.status_code,404)
        c.force_login(self.analyst)
        directory=c.get(path)
        self.assertEqual(directory.status_code,200)
        self.assertEqual(directory.context["active_nav"], "org_strategies")
        nav=next(item for item in directory.context["org_nav_items"] if item["nav_key"]=="org_strategies")
        self.assertEqual(nav["url"],path)
        self.assertContains(directory, f' class="wi-nav-link is-active" href="{path}"')
        self.assertContains(directory,"Open V55 workspace")
        self.assertContains(directory,'>Equity</span>')
        self.assertContains(directory,'>FNO</span>')
        self.assertNotContains(directory,"Validation pending")
        self.assertContains(directory,reverse("org_portal:v55",kwargs={"organization_slug":self.org.slug}))
        self.assertContains(directory,"?strategy="+self.strategy.code)
        detail=c.get(path,{"strategy":self.strategy.code})
        self.assertContains(detail,"Backend signal review")
        self.assertEqual(detail.context["active_nav"],"org_strategies")
        self.assertContains(detail,f' class="wi-nav-link is-active" href="{path}"')
        self.assertContains(detail,"Back to all strategies")
        self.assertEqual(c.get(path,{"strategy":"not-a-strategy"}).status_code,404)
        self.assertEqual(c.post(path,{"action":"assign","strategy":self.strategy.pk,"member":self.mem.pk,"enabled":"0"}).status_code,403)
        self.assertEqual(c.post(path,{"action":"quantity_limit","strategy_code":"v55-long","max_quantity":"999"}).status_code,403)
        self.assertEqual(StrategyQuantityLimit.objects.get(organization=self.org,strategy_code="v55-long").max_quantity,25)
        c.force_login(self.foreign)
        self.assertNotEqual(c.get(path).status_code,200)

    @override_settings(RADAR_APPROVED_LIVE_ORGANIZATIONS=["radar-alpha"])
    def test_confirmation_expiry_and_publication_no_execution(self):
        self.strategy.enabled=True
        self.strategy.save(update_fields=["enabled"])
        StrategyAssignment.objects.create(strategy=self.strategy,membership=self.mem)
        d1=snapshot(CLOCK)
        d2=snapshot(CLOCK+timedelta(minutes=3))
        # Exercise admission using actual pure engine with mocked modeled EV only,
        # because synthetic chain premiums are not historical profitability evidence.
        with patch.object(engine,"expected_pnl",return_value=8.):
            # A same-symbol offline record cannot confirm the first trusted scan.
            offline=service.record_scan(self.strategy,snapshot(CLOCK-timedelta(minutes=3)),source="Synthetic fixture",now=CLOCK-timedelta(minutes=3))
            with self.assertRaises(ValidationError):
                service.record_scan(self.strategy,d1,source=service.LIVE_SOURCE,now=CLOCK)
            s1=service.record_live_scan(self.strategy,d1,now=CLOCK)
            s2=service.record_live_scan(self.strategy,d2,now=CLOCK+timedelta(minutes=3))
        self.assertEqual(s1.status,"rejected")
        self.assertEqual(s2.status,"candidate")
        self.assertEqual(service.record_live_scan(self.strategy,d2,now=CLOCK+timedelta(minutes=3)).pk,s2.pk)
        with self.assertRaises(ValidationError):
            service.publish_scan(s2,self.user,CLOCK+timedelta(minutes=3))
        with self.assertRaises(ValidationError):
            service.publish_scan(s2,self.analyst,CLOCK+timedelta(minutes=5))
        with override_settings(RADAR_APPROVED_LIVE_ORGANIZATIONS=[]), self.assertRaises(ValidationError):
            service.publish_scan(s2,self.analyst,CLOCK+timedelta(minutes=3))
        service.publish_scan(s2,self.analyst,CLOCK+timedelta(minutes=3))
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=CLOCK+timedelta(minutes=3)):
            data=self.feed(self.user,self.org).data["data"]
            self.assertEqual(len(data["signals"]),1)
            self.assertFalse(data["signals"][0]["execution_enabled"])
            with override_settings(RADAR_APPROVED_LIVE_ORGANIZATIONS=[]):
                self.assertEqual(self.feed(self.user,self.org).data["data"]["signals"],[])
            self.assertEqual(self.feed(self.foreign,self.other).data["data"]["signals"],[])
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=CLOCK+timedelta(minutes=5)):
            self.assertEqual(self.feed(self.user,self.org).data["data"]["signals"],[])
        self.strategy.enabled=False
        self.strategy.save(update_fields=["enabled"])
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=CLOCK+timedelta(minutes=3)):
            self.assertEqual(self.feed(self.user,self.org).data["data"]["signals"],[])

class RadarSizingTests(SimpleTestCase):
    def test_20k_fails_closed_on_margin_and_risk(self):
        from .options_radar.sizing import lots_for_review
        base=dict(available_funds=20000,risk_fraction=.005,max_loss_per_lot=1000,charges_per_lot=20,
                  verified_initial_margin_per_lot=10000,verified_final_margin_per_lot=8000)
        self.assertEqual(lots_for_review(**base),0)
        self.assertEqual(lots_for_review(**{**base,"max_loss_per_lot":60}),1)
        self.assertEqual(lots_for_review(**{**base,"max_loss_per_lot":60,"verified_initial_margin_per_lot":25000}),0)
        self.assertEqual(lots_for_review(**{**base,"max_loss_per_lot":60,"verified_initial_margin_per_lot":None}),0)
