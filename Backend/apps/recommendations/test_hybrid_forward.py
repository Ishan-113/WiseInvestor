"""No provider calls: synthetic route/worker/atomic journal and fake Kite input."""
import datetime as dt
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch,Mock
from threading import Thread as RealThread, Event

from django.test import TestCase,Client,SimpleTestCase,override_settings
from django.urls import reverse
from apps.accounts.models import User,Role
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization,OrganizationMembership
from .strategy_models import StrategyScan,StrategyDefinition
from .hybrid_v55 import forward
from .v55 import paper
from .test_weighted_risky import fixture

DAY=dt.date(2026,12,28)
INITIAL=dt.datetime(2026,12,28,9,20,tzinfo=paper.IST)
OPEN=INITIAL.replace(minute=15)

class InlineThread:
    def __init__(self,target,args,**kwargs):self.target=target;self.args=args
    def start(self):self.target(*self.args)

@override_settings(DEBUG=True,ALLOWED_HOSTS=["localhost","testserver"])
class ForwardWorkflowTests(TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.org=Organization.objects.create(name="Hybrid Alpha",slug="hy-alpha",code="HF-A")
        self.other=Organization.objects.create(name="Hybrid Beta",slug="hy-beta",code="HF-B")
        for key,org,role in (("analyst",self.org,Role.RoleName.RESEARCH_ANALYST),("foreign",self.other,Role.RoleName.RESEARCH_ANALYST),("member",self.org,Role.RoleName.ORG_MEMBER),("admin",self.org,Role.RoleName.ORG_ADMIN)):
            user=User.objects.create_user(email=f"{key}@hybrid.test",password="fixture-password",is_verified=True)
            OrganizationMembership.objects.create(organization=org,user=user,role=ensure_default_role(role))
            setattr(self,key,user)
        self.client=Client(HTTP_HOST="localhost");self.client.force_login(self.analyst)
        self.url=reverse("org_portal:hybrid_v55",kwargs={"organization_slug":self.org.slug})
        self.clock=INITIAL
        for target,value in (("root",Path(self.temp.name)),("active_local_kite_session",("fixture-key","fixture-token",self.org.pk))):
            a=patch.object(forward,target,return_value=value);a.start();self.addCleanup(a.stop)
        a=patch.object(paper,"now",side_effect=lambda:self.clock);a.start();self.addCleanup(a.stop)
        a=patch.object(forward.threading,"Thread",InlineThread);a.start();self.addCleanup(a.stop)

    def observation(self,last,symbol="SYNTHETIC"):
        row=fixture(symbol);row["d"]=str(DAY);row["vol"]=10000000
        self.clock=OPEN+dt.timedelta(minutes=last+1,seconds=5)
        return dict(day=str(DAY),last=last,symbols=[symbol],original={symbol:None},fallback={symbol:row})

    def test_start_worker_journal_and_render_entry_without_duplicates(self):
        def source(org,start,progress,guard):
            progress("Synthetic complete snapshot source",universe=1)
            yield self.observation(25)
            yield self.observation(26)
        with patch.object(forward,"kite_observations",source),patch.object(paper,"connect") as connect:
            result=self.client.post(self.url,{"action":"run_paper","capital":20000},follow=True)
            self.assertContains(result,"SYNTHETIC")
            self.assertContains(result,"Paper observation source completed")
            self.assertContains(result,"Theoretical entry projections only")
            connect.assert_not_called()
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"complete");self.assertEqual(len(state["entries"]),1)
        self.assertEqual(state["counts"]["observations"],2)
        self.assertEqual(state["counts"]["projected_entries"],1)
        self.assertLessEqual(state["entries"][0]["shares"]*state["entries"][0]["entry"],20000)
        self.assertNotIn("net",state["entries"][0]);self.assertNotIn("fixture-token",str(state))
        self.assertFalse(forward.path(self.org.pk,DAY).with_suffix(".lock").exists())
        self.assertEqual(forward.read_state(self.other.pk,DAY)["status"],"not_started")
        self.assertEqual(StrategyScan.objects.count(),0);self.assertEqual(StrategyDefinition.objects.filter(code="v55-hybrid").count(),0)
        self.clock=INITIAL
        self.assertContains(self.client.post(self.url,{"action":"run_paper","capital":20000},follow=True),"already been launched")

    def test_late_reconstruction_retains_prior_allocations_as_non_actionable(self):
        self.clock=OPEN+dt.timedelta(minutes=60)
        def source(org,start,progress,guard):
            yield dict(self.observation(60), verified_source="kite-hybrid-verified-prefix")
        with patch.object(forward,"kite_observations",source),patch("apps.recommendations.hybrid_v55.publication.auto_publish") as publish:
            self.client.post(self.url,{"action":"run_paper"})
            publish.assert_not_called()
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"complete")
        self.assertEqual(state["entries"][0]["kind"],"historical only")
        self.assertEqual(state["counts"]["missed_entries"],1)

    def test_first_observation_after_launch_cannot_revive_already_closed_minute(self):
        self.clock=OPEN+dt.timedelta(minutes=26,seconds=1)
        def source(org,start,progress,guard):
            yield dict(self.observation(25), verified_source="kite-hybrid-verified-prefix")
        with patch.object(forward,"kite_observations",source),patch("apps.recommendations.hybrid_v55.publication.auto_publish") as publish:
            self.client.post(self.url,{"action":"run_paper"})
            publish.assert_not_called()
        self.assertEqual(forward.read_state(self.org.pk,DAY)["entries"][0]["kind"],"historical only")

    def test_same_minute_stop_cannot_trigger_publication(self):
        def source(org,start,progress,guard):
            row=self.observation(25)
            row["fallback"]["SYNTHETIC"]["bars"][25]=[109.9,110.1,95,110,1000]
            yield dict(row, verified_source="kite-hybrid-verified-prefix")
        with patch.object(forward,"kite_observations",source),patch("apps.recommendations.hybrid_v55.publication.auto_publish") as publish:
            self.client.post(self.url,{"action":"run_paper"})
            publish.assert_not_called()
        self.assertEqual(forward.read_state(self.org.pk,DAY)["entries"][0]["kind"],"closed observation")

    def test_observation_expired_during_calculation_is_never_committed(self):
        original=forward.inspect_prefix
        def source(org,start,progress,guard):yield self.observation(25)
        def delayed(*a,**k):
            result=original(*a,**k)
            self.clock+=dt.timedelta(seconds=91)
            return result
        with patch.object(forward,"kite_observations",source),patch.object(forward,"inspect_prefix",side_effect=delayed):
            self.client.post(self.url,{"action":"run_paper","capital":20000})
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"blocked")
        self.assertEqual(state["entries"],[])
        self.assertIn("expired before commit",state["reason"])

    def test_operational_sections_absent_state_and_distinct_opening_outcomes(self):
        response=self.client.get(self.url)
        for title in ("Today's shortlisted stocks","Analyst review queue","Published today","Scanner Report","₹20k virtual budget replay"):
            self.assertContains(response,title)
        self.assertContains(response,"No opening shortlist recorded yet.")
        self.assertContains(response,"Scanner decisions appear after the first verified scan.")
        self.assertContains(response,"No verified complete Hybrid session ledger")
        self.assertContains(response,"No published signals yet.")
        rows=[dict(symbol=f"OPENING-{i:02d}",outcome="Opening momentum passed" if i%2 else "Opening momentum rejected") for i in range(12)]
        def source(org,start,progress,guard):
            progress("Frozen history unavailable",shortlist=rows,opening_checked=12,opening_eligible=6)
            raise forward.Blocked("Exact historical factors unverified")
            yield
        with patch.object(forward,"kite_observations",source):self.client.post(self.url,{"action":"run_paper"})
        response=self.client.get(self.url,{"forward_page":2})
        self.assertContains(response,"OPENING-10");self.assertContains(response,"OPENING-11")
        self.assertNotContains(response,"OPENING-00")
        self.assertContains(response,"Opening momentum rejected");self.assertContains(response,"Opening momentum passed")
        self.assertContains(response,"No qualifying observations recorded yet.")
        self.assertContains(response,"12 opening checks")
        self.assertContains(response,"Page 2 of 2")
        self.assertEqual(forward.read_state(self.other.pk,DAY).get("shortlist",[]),[])
        self.assertEqual(forward.read_state(self.org.pk,DAY)["entries"],[])

    def test_live_long_arm_is_inherited_as_private_observation_not_a_new_order(self):
        import json
        from .v55 import portal as long_portal
        self.clock=OPEN+dt.timedelta(minutes=17,seconds=10)
        folder=Path(self.temp.name)/"long"/str(self.org.pk)
        folder.mkdir(parents=True)
        (folder/f"{DAY}.started").touch()
        closed=OPEN+dt.timedelta(minutes=16)
        observed=closed+dt.timedelta(seconds=5)
        trade=dict(ticker="LIVE-ARM",entry_time="09:30",entry=105.0,stop=102.0,target=112.0,reason="pending",shares=4,
            evidence=dict(source="kite_historical_candles",signal_at=closed.isoformat(),observed_at=observed.isoformat(),pattern="baseline",entry=105.0,stop=102.0,target=112.0))
        state=dict(asof=(OPEN+dt.timedelta(minutes=17)).isoformat(),trades=[trade],day=str(DAY),organization=self.org.pk,market_source=paper.SCOPED_SOURCE,coverage_complete=True)
        journal=folder/f"{DAY}.json"
        journal.write_text(json.dumps(state))
        p=forward.path(self.org.pk,DAY);p.parent.mkdir(parents=True,exist_ok=True)
        forward._save(p,dict(day=str(DAY),organization=self.org.pk,status="blocked",reason="Fallback history unverified",entries=[],counts={}))
        with patch.object(long_portal,"journal_root",return_value=folder.parent),patch.object(forward,"active_local_kite_session",return_value=("key","token",self.org.pk)):
            answer=self.client.get(self.url)
            self.assertContains(answer,"LIVE-ARM")
            self.assertContains(answer,"Inherited V55 Long market observation")
            self.assertEqual(len(answer.context["long_arm_signals"]),1)
            self.assertEqual(StrategyScan.objects.count(),0)
            # Synthetic, duplicate, delayed or foreign-session data cannot qualify.
            for bad in [dict(state,organization=self.other.pk),dict(state,coverage_complete=False),dict(state,market_source="legacy"),dict(state,sample=True),dict(state,trades=[trade,trade]),dict(state,trades=[dict(trade,evidence=dict(trade["evidence"],observed_at=(closed+dt.timedelta(seconds=91)).isoformat()))])]:
                journal.write_text(json.dumps(bad))
                self.assertNotContains(self.client.get(self.url),"LIVE-ARM")
            journal.write_text(json.dumps(state))
            with patch.object(forward,"active_local_kite_session",return_value=("key","token",self.other.pk)):
                self.assertNotContains(self.client.get(self.url),"LIVE-ARM")

    def test_archived_twenty_k_replay_is_date_specific_and_not_today(self):
        from types import SimpleNamespace
        from .performance import matched_report
        ledger=[dict(date="2022-01-03",ticker="ARCHIVED-A",arm="baseline",minute=25,exit_minute=30,entry=100,stop=95,target=110,shares=1,net=9.5,reason="target"),dict(date="2022-01-04",ticker="ARCHIVED-B",arm="new compression",minute=35,exit_minute=40,entry=100,stop=95,target=110,shares=2,net=-10,reason="stop")]
        run=SimpleNamespace(ledger=ledger,summary={},start=dt.date(2022,1,3),end=dt.date(2022,1,4),version=matched_report.VERSION,created_at=INITIAL)
        context=dict(run=run,scope="archive",wallet="20000",scope_label="Fixture scope",comparison=None,report_error=False,matched_current=True)
        with patch("apps.recommendations.hybrid_v55.portal.comparison_context",return_value=context):
            response=self.client.get(self.url,{"wallet":"20000","replay_day":"2022-01-03"})
            replay=response.context["archived_replay"]
            self.assertEqual(replay["net"],9.5);self.assertEqual([t["ticker"] for t in replay["trades"]],["ARCHIVED-A"])
            self.assertContains(response,"Verified historical simulation")
            self.assertContains(response,"No verified complete Hybrid session ledger for today")
            response=self.client.get(self.url,{"wallet":"20000","replay_day":"2026-12-28"})
            self.assertIsNone(response.context["archived_replay"])
            self.assertContains(response,"no net inferred")
        context["matched_current"]=False
        with patch("apps.recommendations.hybrid_v55.portal.comparison_context",return_value=context):
            self.assertIsNone(self.client.get(self.url,{"wallet":"20000","replay_day":"2022-01-03"}).context["archived_replay"])

    def test_stop_retains_prior_observation_and_blocks_later(self):
        def source(org,start,progress,guard):
            yield self.observation(25)
            self.assertEqual(self.client.post(self.url,{"action":"stop_paper"}).status_code,302)
            yield self.observation(26,"LATER")
        with patch.object(forward,"kite_observations",source):
            result=self.client.post(self.url,{"action":"run_paper","capital":20000},follow=True)
        self.assertContains(result,"Paper scan stopped by analyst")
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"stopped");self.assertEqual(len(state["entries"]),1)
        self.assertEqual(state["entries"][0]["ticker"],"SYNTHETIC")

    def test_missing_stale_snapshot_no_entries(self):
        def source(org,start,progress,guard):
            self.clock=OPEN+dt.timedelta(minutes=28)
            row=self.observation(25);self.clock+=dt.timedelta(minutes=2)
            yield row
        with patch.object(forward,"kite_observations",source):
            result=self.client.post(self.url,{"action":"run_paper"},follow=True)
        self.assertContains(result,"stale, future-dated or wrong session")
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"blocked");self.assertEqual(state["entries"],[])

    def test_incomplete_original_universe_blocks(self):
        def source(org,start,progress,guard):
            row=self.observation(25);row["symbols"].append("MISSING")
            yield row
        with patch.object(forward,"kite_observations",source):
            result=self.client.post(self.url,{"action":"run_paper"},follow=True)
        self.assertContains(result,"Incomplete independently screened universe")
        self.assertEqual(forward.read_state(self.org.pk,DAY)["entries"],[])

    def test_foreign_member_cannot_start_stop_or_view(self):
        for user in (self.foreign,self.member):
            self.client.force_login(user)
            self.assertNotEqual(self.client.get(self.url).status_code,200)
            for action in ("run_paper","stop_paper"):
                self.assertNotEqual(self.client.post(self.url,{"action":action}).status_code,302)
        self.assertEqual(forward.read_state(self.org.pk,DAY)["status"],"not_started")

    def test_repeated_start_while_running_and_empty_source(self):
        def source(org,start,progress,guard):
            self.assertContains(self.client.post(self.url,{"action":"run_paper"},follow=True),"already been launched")
            if False:yield None
        with patch.object(forward,"kite_observations",source):
            result=self.client.post(self.url,{"action":"run_paper"},follow=True)
        self.assertContains(result,"source ended without a complete observation")
        self.assertEqual(forward.read_state(self.org.pk,DAY)["entries"],[])

    def test_stop_while_waiting_reaches_no_provider_observation(self):
        def source(org,start,progress,guard):
            progress("Waiting for completed opening candle")
            self.assertEqual(self.client.post(self.url,{"action":"stop_paper"}).status_code,302)
            guard()
            raise AssertionError("No provider request after stop")
            yield
        with patch.object(forward,"kite_observations",source):
            result=self.client.post(self.url,{"action":"run_paper"},follow=True)
        self.assertContains(result,"Paper scan stopped by analyst")
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"stopped");self.assertEqual(state["entries"],[])

    def test_retry_empty_blocked_attempt_preserves_previous_evidence(self):
        def blocked(org,start,progress,guard):
            progress("Opening quote gap",quote_gaps=7)
            raise forward.Blocked("Original V55 using reader")
            yield
        with patch.object(forward,"kite_observations",blocked):
            result=self.client.post(self.url,{"action":"run_paper"},follow=True)
        self.assertContains(result,">Start scan</button>")
        p=forward.path(self.org.pk,DAY);old=p.read_text(encoding="utf8")
        def ready(org,start,progress,guard):yield self.observation(25)
        with patch.object(forward,"kite_observations",ready):
            self.assertContains(self.client.post(self.url,{"action":"run_paper"},follow=True),"SYNTHETIC")
        self.assertEqual(p.with_suffix(".attempt-1.json").read_text(encoding="utf8"),old)
        self.assertEqual(forward.read_state(self.org.pk,DAY)["attempt"],2)

    def test_proven_dead_empty_worker_is_archived_and_resumes_later(self):
        p=forward.path(self.org.pk,DAY);p.parent.mkdir(parents=True)
        forward._save(p,dict(day=str(DAY),organization=self.org.pk,status="running",entries=[],counts={},worker_pid=123,attempt=1))
        p.with_suffix(".lock").touch()
        initial=p.read_bytes()
        self.clock=OPEN+dt.timedelta(minutes=50)
        def ready(org,start,progress,guard):yield self.observation(50)
        with patch.object(forward,"owner_gone",return_value=True),patch.object(forward,"kite_observations",ready):
            self.client.post(self.url,{"action":"run_paper"})
        self.assertEqual(p.with_suffix(".attempt-1.json").read_bytes(),initial)
        self.assertFalse(p.with_suffix(".lock").exists())
        self.assertEqual(forward.read_state(self.org.pk,DAY)["attempt"],2)

    def test_restart_lock_fails_closed_without_launching(self):
        p=forward.path(self.org.pk,DAY);p.parent.mkdir(parents=True)
        forward._save(p,dict(day=str(DAY),organization=self.org.pk,status="running",entries=[],counts={},worker_pid=-1))
        p.with_suffix(".lock").touch()
        result=self.client.get(self.url)
        self.assertContains(result,"Previous worker lock retained after server restart")
        self.assertNotContains(result,">Start scan</button>")
        with patch.object(paper,"connect") as connect:
            self.assertContains(self.client.post(self.url,{"action":"run_paper"},follow=True),"already been launched")
            connect.assert_not_called()

    def test_lock_without_journal_is_unconfirmed_not_running(self):
        p=forward.path(self.org.pk,DAY);p.parent.mkdir(parents=True);p.with_suffix(".lock").touch()
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"blocked")
        self.assertContains(self.client.get(self.url),"worker journal unconfirmed")
        self.assertNotContains(self.client.get(self.url),">Start scan</button>")

    def test_stop_commit_lock_linearizes_observation(self):
        initial_save=forward._save;attempted=Event();done=Event();threads=[];results=[]
        def request_stop():
            attempted.set();results.append(forward.stop_scan(self.org));done.set()
        def save(p,state):
            if state.get("last_completed")==25 and not threads:
                thread=RealThread(target=request_stop);threads.append(thread);thread.start()
                self.assertTrue(attempted.wait(1))
                self.assertFalse(done.wait(.05))  # observation commit owns transition
                initial_save(p,state)
            else:initial_save(p,state)
        def source(org,start,progress,guard):
            yield self.observation(25)
            self.assertTrue(done.wait(2))
            yield self.observation(26,"LATER")
        with patch.object(forward,"_save",side_effect=save),patch.object(forward,"kite_observations",source):
            self.client.post(self.url,{"action":"run_paper"})
        for thread in threads:thread.join(2)
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(results,[None]);self.assertEqual(state["status"],"stopped")
        self.assertEqual([e["ticker"] for e in state["entries"]],["SYNTHETIC"])

    def test_duplicate_observation_fails_closed_preserving_original_entry(self):
        def source(org,start,progress,guard):
            yield self.observation(25)
            yield self.observation(25)
        with patch.object(forward,"kite_observations",source):
            result=self.client.post(self.url,{"action":"run_paper"},follow=True)
        self.assertContains(result,"Duplicate or non-monotonic minute observation")
        self.assertEqual(len(forward.read_state(self.org.pk,DAY)["entries"]),1)

    def test_admin_control_denied_and_csrf_required(self):
        self.client.force_login(self.admin)
        for action in ("run_paper","stop_paper"):
            self.assertEqual(self.client.post(self.url,{"action":action}).status_code,403)
        c=Client(HTTP_HOST="localhost",enforce_csrf_checks=True);c.force_login(self.analyst)
        self.assertEqual(c.post(self.url,{"action":"run_paper"}).status_code,403)
        self.assertEqual(c.post(self.url,{"action":"stop_paper"}).status_code,403)
        self.assertEqual(forward.read_state(self.org.pk,DAY)["status"],"not_started")

    def test_day_boundary_blocks_before_observation(self):
        def source(org,start,progress,guard):
            self.clock+=dt.timedelta(days=1)
            guard()
            raise AssertionError("Provider request after day boundary")
            yield
        with patch.object(forward,"kite_observations",source):
            self.client.post(self.url,{"action":"run_paper"})
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"blocked")
        self.assertIn("market-time boundary",state["reason"])
        self.assertEqual(state["entries"],[])

    def test_local_scope_missing_session_and_pause(self):
        with patch.object(forward,"active_local_kite_session",return_value=("key","secret",self.other.pk)):
            self.assertContains(self.client.post(self.url,{"action":"run_paper"},follow=True),"Connect the same organization")
        with patch.object(forward,"blocked_scopes",return_value=["platform"]):
            self.assertContains(self.client.post(self.url,{"action":"run_paper"},follow=True),"trading pause active")
        self.assertEqual(self.client.post(self.url,{"action":"run_paper"},HTTP_X_FORWARDED_FOR="192.0.2.1").status_code,403)
        self.assertEqual(forward.read_state(self.org.pk,DAY)["status"],"not_started")

class KiteReadinessTests(SimpleTestCase):
    def make_source(self,missing=False,unmapped=False,long_active=False):
        symbols=[f"STOCK{i}" for i in range(1000)]
        stamp=OPEN+dt.timedelta(minutes=26,seconds=5)
        master="tradingsymbol,instrument_token,segment,instrument_type\n"+"".join(f"{s},{i+1},NSE,EQ\n" for i,s in enumerate(symbols))
        expected="SYMBOL,SERIES\n"+"".join(f"{s},EQ\n" for s in symbols+( ["UNMAPPED"] if unmapped else []))
        response=Mock(status_code=200,content=expected.encode("utf8"))
        calls=[]
        def read(which,**params):
            calls.append(which)
            if which=="instruments/NSE":return master
            if which=="quote":return {key:{"timestamp":stamp.isoformat(),"ohlc":{"close":100,"high":108 if key=="NSE:STOCK0" else 101},"volume":200000} for key in params["i"] if not(missing and key=="NSE:STOCK0")}
            if which=="instruments/historical/1/5minute":
                if params["from"][:10]!=str(DAY):
                    return {"candles":[]}
                return {"candles":[[(OPEN+dt.timedelta(minutes=5*i)).isoformat(),100+i*2,104+i*2,100+i*2,103+i*2,50000] for i in range(3)]}
            if which=="instruments/historical/1/minute":return {"candles":[]}
            raise AssertionError(which)
        counts={}
        def progress(reason,**v):counts.update(v)
        with patch.object(paper,"now",return_value=stamp),patch.object(paper,"connect",return_value=read) as connect,patch.object(forward.requests,"get",return_value=response),patch.object(forward,"active_local_kite_session",return_value=("key","token",1)),patch("apps.recommendations.v55.portal.paper_monitoring_active",return_value=long_active):
            with self.assertRaises(forward.Blocked) as exc:
                list(forward.kite_observations(1,OPEN,progress,lambda:None))
            connect.assert_called_once_with(1,require_scoped=True)
        return counts,str(exc.exception),calls

    def test_scoped_readiness_real_parsers_with_verified_fixture(self):
        counts,reason,calls=self.make_source()
        self.assertEqual(counts["fresh_quotes"],1000)
        self.assertEqual(counts["opening_eligible"],1)
        self.assertEqual(counts["shortlist"],[dict(symbol="STOCK0",outcome="Opening momentum passed")])
        self.assertIn("Incomplete original V55 candle history",reason)
        self.assertIn("instruments/historical/1/5minute",calls)

    def test_hybrid_can_read_with_original_worker_running(self):
        counts, reason, calls = self.make_source(long_active=True)
        self.assertEqual(counts["fresh_quotes"], 1000)
        self.assertEqual(counts["opening_eligible"], 1)
        self.assertIn("Incomplete original V55 candle history", reason)
        self.assertIn("instruments/historical/1/5minute", calls)

    def test_same_tenant_token_rotation_aborts_before_next_provider_request(self):
        auth=[("key","old",1)]
        def read(which,**params):
            self.assertEqual(which,"instruments/NSE")
            auth[0]=("key","new",1)
            return "tradingsymbol,instrument_token,segment,instrument_type\nSYNTHETIC,1,NSE,EQ\n"
        with patch.object(forward,"active_local_kite_session",side_effect=lambda:auth[0]),patch.object(paper,"connect",return_value=read),patch.object(paper,"now",return_value=OPEN),patch.object(forward.requests,"get") as nse,patch("apps.recommendations.v55.portal.paper_monitoring_active",return_value=False):
            with self.assertRaisesMessage(forward.Blocked,"Scoped Kite session changed"):
                list(forward.kite_observations(1,OPEN,lambda *a,**k:None,lambda:None))
            nse.assert_not_called()

    def test_gap_blocks_original_priority(self):
        counts,reason,calls=self.make_source(missing=True)
        self.assertEqual(counts["quote_gaps"],1);self.assertIn("Incomplete opening evidence",reason)
        self.assertIn("instruments/historical/1/5minute",calls)

    def test_unmapped_universe_blocks_before_quotes(self):
        counts,reason,calls=self.make_source(unmapped=True)
        self.assertEqual(counts["unmapped"],1);self.assertIn("Incomplete NSE equity universe",reason)
        self.assertEqual(calls,["instruments/NSE"])


class SharedKitePacingTests(SimpleTestCase):
    def test_two_scoped_readers_share_quote_and_historical_limits(self):
        from apps.marketdata import kite_read_limits, local_kite_quotes
        clock = [100.0]
        seen = []
        def sleep(seconds): clock[0] += seconds
        def get(url, **kwargs):
            seen.append((url.rsplit('/',1)[-1], clock[0]))
            return Mock(status_code=200, json=lambda: {"data": {}})
        with patch.object(kite_read_limits, "_LAST", {}), patch.object(kite_read_limits.time, "monotonic", side_effect=lambda:clock[0]), patch.object(kite_read_limits.time,"sleep",side_effect=sleep), patch.object(local_kite_quotes,"active_local_kite_session",return_value=("key","token",1)), patch.object(paper.requests,"get",side_effect=get):
            long=paper.connect(1,require_scoped=True)
            hybrid=paper.connect(1,require_scoped=True)
            long("quote"); hybrid("quote")
            long("instruments/historical/1/minute"); hybrid("instruments/historical/2/minute")
        self.assertAlmostEqual(seen[1][1]-seen[0][1],1.1)
        self.assertAlmostEqual(seen[3][1]-seen[2][1],.36)

    def test_session_change_during_shared_wait_never_dispatches(self):
        from apps.marketdata import kite_read_limits, local_kite_quotes
        auth=[("key","old",1)]
        clock=[100.0]
        def sleep(seconds):
            clock[0]+=seconds
            auth[0]=("key","new",1)
        with patch.object(kite_read_limits,"_LAST",{"quote":100.0}), patch.object(kite_read_limits.time,"monotonic",side_effect=lambda:clock[0]), patch.object(kite_read_limits.time,"sleep",side_effect=sleep), patch.object(local_kite_quotes,"active_local_kite_session",side_effect=lambda:auth[0]), patch.object(paper.requests,"get") as get:
            reader=paper.connect(1,require_scoped=True)
            with self.assertRaisesMessage(ValueError,"Kite session changed"):
                reader("quote")
            get.assert_not_called()

    def test_concurrent_readers_cannot_dispatch_together_and_deadline_is_bounded(self):
        from apps.marketdata import kite_read_limits
        first = Event(); release = Event(); second = Event(); attempting = Event()
        def hold():
            with kite_read_limits.paced_read("quote"):
                first.set()
                release.wait(2)
        def follow():
            attempting.set()
            with kite_read_limits.paced_read("quote"):
                second.set()
        with patch.object(kite_read_limits,"_LAST",{}), patch.dict(kite_read_limits._INTERVALS,{"quote":0}):
            a=RealThread(target=hold); b=RealThread(target=follow)
            a.start()
            try:
                self.assertTrue(first.wait(1))
                b.start(); self.assertTrue(attempting.wait(1)); self.assertFalse(second.wait(.05))
                with self.assertRaisesMessage(TimeoutError,"Quote retry budget exhausted"):
                    with kite_read_limits.paced_read("quote",remaining=lambda:1):
                        self.fail("Dispatch must not occur while lock held")
            finally:
                release.set(); a.join(2)
                if b.ident is not None: b.join(2)
            self.assertTrue(second.is_set())
