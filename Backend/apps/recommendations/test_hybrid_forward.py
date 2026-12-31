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

    def test_late_first_observation_is_blocked_without_drafting(self):
        def source(*args):
            yield self.observation(35)
        with patch.object(forward,"kite_observations",source), patch("apps.recommendations.hybrid_v55.review.prepare_hybrid_draft") as draft:
            self.client.post(self.url,{"action":"run_paper"})
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"blocked")
        self.assertIn("backdating",state["reason"])
        self.assertEqual(state["entries"],[])
        draft.assert_not_called()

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

    def test_operational_sections_absent_state_and_distinct_opening_outcomes(self):
        response=self.client.get(self.url)
        for title in ("Today's shortlisted stocks","Analyst review queue","Published today","Scanner Report","₹20k virtual budget replay"):
            self.assertContains(response,title)
        self.assertContains(response,"No completed opening screening outcomes recorded today")
        self.assertContains(response,"No recorded scan coverage or counters yet")
        self.assertContains(response,"No verified complete Hybrid session ledger")
        self.assertContains(response,"No Hybrid customer signals are published")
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
        self.assertContains(response,"No qualified paper entry observations recorded")
        self.assertContains(response,"12 opening checks")
        self.assertContains(response,"Page 2 of 2")
        self.assertEqual(forward.read_state(self.other.pk,DAY).get("shortlist",[]),[])
        self.assertEqual(forward.read_state(self.org.pk,DAY)["entries"],[])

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
        self.assertContains(result,"Start scan")
        p=forward.path(self.org.pk,DAY);old=p.read_text(encoding="utf8")
        def ready(org,start,progress,guard):yield self.observation(25)
        with patch.object(forward,"kite_observations",ready):
            self.assertContains(self.client.post(self.url,{"action":"run_paper"},follow=True),"SYNTHETIC")
        self.assertEqual(p.with_suffix(".attempt-1.json").read_text(encoding="utf8"),old)
        self.assertEqual(forward.read_state(self.org.pk,DAY)["attempt"],2)

    def test_restart_lock_fails_closed_without_launching(self):
        p=forward.path(self.org.pk,DAY);p.parent.mkdir(parents=True)
        forward._save(p,dict(day=str(DAY),organization=self.org.pk,status="running",entries=[],counts={},worker_pid=-1))
        p.with_suffix(".lock").touch()
        result=self.client.get(self.url)
        self.assertContains(result,"Previous worker lock retained after server restart")
        self.assertNotContains(result,"Start scan")
        with patch.object(paper,"connect") as connect:
            self.assertContains(self.client.post(self.url,{"action":"run_paper"},follow=True),"already been launched")
            connect.assert_not_called()

    def test_lock_without_journal_is_unconfirmed_not_running(self):
        p=forward.path(self.org.pk,DAY);p.parent.mkdir(parents=True);p.with_suffix(".lock").touch()
        state=forward.read_state(self.org.pk,DAY)
        self.assertEqual(state["status"],"blocked")
        self.assertContains(self.client.get(self.url),"worker journal unconfirmed")
        self.assertNotContains(self.client.get(self.url),"Start scan")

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

    def test_diagnostic_scanner_report_ui_search_and_tenant_isolation(self):
        import json
        p = forward.diagnostic_path(self.org.pk, DAY)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "organization": self.org.pk,
            "day": str(DAY),
            "is_retrospective": True,
            "incomplete_coverage": True,
            "notice": "Retrospective post-window diagnostic · Incomplete universe (177 stale/missing quotes excluded) · Not live execution.",
            "counts": {
                "mapped": 2473, "fresh": 2296, "stale": 177, "recovered": 12,
                "potential": 19, "opening_eligible": 7, "insufficient_history": 2,
                "strict_eligible": 5, "qualifying_entries": 0,
            },
            "records": [
                {
                    "symbol": "EMUDHRA", "group": "Strict-eligible opening candidates",
                    "original_arm": "Breakout: Midpoint reached before breakout",
                    "weighted_arm": "No frozen base signal",
                    "compression_arm": "Opening turnover below 75 crore",
                    "decision_at": "2026-12-30T09:41:00+05:30",
                },
                {
                    "symbol": "JNPR", "group": "Insufficient history (<200 sessions)",
                    "original_arm": "Insufficient history: listed 2026-08-06 (99/200 prior sessions)",
                    "weighted_arm": "Insufficient history: listed 2026-08-06 (99/200 prior sessions)",
                    "compression_arm": "Insufficient history: listed 2026-08-06 (99/200 prior sessions)",
                    "decision_at": "2026-12-30T09:37:45+05:30",
                },
            ],
        }
        p.write_text(json.dumps(payload), encoding="utf8")

        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode("utf8")
        self.assertLess(body.index('id="scanner"'), body.index('id="queue"'))
        self.assertContains(resp, "V55 Hybrid Scanner Report")
        self.assertContains(resp, "0 published")
        self.assertNotContains(resp, "RETROSPECTIVE DIAGNOSTIC")
        self.assertContains(resp, "Captured opening data")
        self.assertContains(resp, "2473")
        self.assertContains(resp, "2296")
        self.assertContains(resp, "189")
        self.assertContains(resp, "177")
        self.assertContains(resp, "Strict-eligible opening candidates (1)")
        self.assertContains(resp, "Insufficient history (&lt;200 sessions) (1)")

        search = self.client.get(self.url, {"stock": "EMUDHRA"})
        self.assertEqual(search.status_code, 200)
        self.assertContains(search, "Breakout: Midpoint reached before breakout")
        self.assertNotContains(search, "Insufficient history: listed 2026-08-06")

        # Tenant isolation: other org cannot read org's diagnostic report or access org's workspace
        self.assertIsNone(forward.read_diagnostic_report(self.other.pk, DAY))
        self.client.force_login(self.foreign)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        from .models import Recommendation
        self.assertEqual(Recommendation.objects.count(), 0)

    def test_non_stream_short_listing_preserves_long_priority_and_blocks_incomplete_history(self):
        from .hybrid_v55 import features
        from .hybrid_v55.sessions import historical_sessions

        day = OPEN.date()
        sessions = sorted(historical_sessions(day))
        short_listed = sessions[-10]
        seen = {}

        def prefixes(start, guard, read, stocks, symbols, bars, original, fallback, stream):
            seen.update(original=original, fallback=fallback, bars=bars)
            yield {"day": str(day), "last": 15, "symbols": symbols, "original": original, "fallback": fallback}

        minute = {i: [100, 101, 99, 100, 10] for i in range(15)}
        prior_days = {d: {0: [100, 101, 99, 100, 10]} for d in sessions if d >= short_listed}
        daily_days = {d: 100.0 for d in prior_days}
        check = lambda read, sym, *a, **k: ((False, "ineligible", None, False) if sym == "SHORT"
                                            else (True, "eligible", ({}, {}), False))
        quotes = {s: {"ohlc": {"close": 100}} for s in ("SHORT", "OLD")}
        listed = {"SHORT": short_listed, "OLD": dt.date(2020, 1, 1)}
        with override_settings(HYBRID_OWNER_PREVIEW_ENABLED=False), \
             patch.object(features, "validate_and_recover_symbol", side_effect=check), \
             patch.object(features, "update_strict_eligible_manifest"), \
             patch.object(features, "listed_history", return_value=(daily_days, prior_days)), \
             patch.object(features, "build_original_snapshot", return_value="LONG-INPUT") as build, \
             patch.object(features, "build_fallback_snapshot", return_value="FALLBACK"), \
             patch.object(paper, "scan_candles", return_value={day: minute}), \
             patch.object(forward, "_kite_prefixes", prefixes):
            list(forward._kite_feature_observations(
                1, OPEN, lambda *a, **k: None, lambda: None, None,
                {"SHORT": 1, "OLD": 2}, ["SHORT", "OLD"], quotes, {"SHORT", "OLD"}, None, listed,
            ))
        self.assertEqual(seen["original"]["SHORT"], "LONG-INPUT")
        self.assertIsNone(seen["fallback"]["SHORT"])
        self.assertEqual(seen["original"]["OLD"], "LONG-INPUT")
        self.assertEqual(seen["fallback"]["OLD"], "FALLBACK")
        self.assertIn("SHORT", [c.args[0] for c in build.call_args_list])

        # Incomplete Long history for watched short listing must block in production mode
        with override_settings(HYBRID_OWNER_PREVIEW_ENABLED=False), \
             patch.object(features, "validate_and_recover_symbol", side_effect=check), \
             patch.object(features, "update_strict_eligible_manifest"), \
             patch.object(features, "listed_history", return_value=({}, {})), \
             patch.object(paper, "scan_candles", return_value={day: minute}):
            with self.assertRaisesMessage(forward.Blocked, "Long history incomplete for watched short listing SHORT"):
                list(forward._kite_feature_observations(
                    1, OPEN, lambda *a, **k: None, lambda: None, None,
                    {"SHORT": 1, "OLD": 2}, ["SHORT", "OLD"], quotes, {"SHORT"}, None, listed,
                ))

    def test_late_entry_research_candidate_records_missed_and_preserves_ontime(self):
        row = dict(date=str(DAY), entry=110, stop=108, target=118, shares=10, arm="weighted")
        late_row = dict(row, ticker="LATE", minute=25)
        ontime_row = dict(row, ticker="ONTIME", minute=35)

        def source(*args):
            yield self.observation(35)

        with override_settings(HYBRID_LATE_ENTRY_RESEARCH_ENABLED=True, HYBRID_KITE_PIPELINE_ENABLED=False), \
             patch.object(forward, "kite_observations", source), \
             patch.object(forward, "inspect_prefix", return_value={"status": "theoretical_prefix", "entries": [late_row, ontime_row]}):
            self.client.post(self.url, {"action": "run_paper"})

        state = forward.read_state(self.org.pk, DAY)
        self.assertEqual(state["status"], "complete")
        self.assertEqual([e["ticker"] for e in state["entries"]], ["ONTIME"])
        self.assertEqual([e["ticker"] for e in state["missed_entries"]], ["LATE"])
        self.assertEqual(state["missed_entries"][0]["kind"], "missed late observation")
        self.assertEqual(state["counts"]["missed_late"], 1)
        self.assertEqual(state["counts"]["projected_entries"], 1)
        from .models import Recommendation
        self.assertEqual(Recommendation.objects.count(), 0)

    def test_late_missed_never_publishes_and_ontime_is_published_once(self):
        row = dict(date=str(DAY), entry=110, stop=108, target=118, shares=10, arm="weighted")
        late = dict(row, ticker="LATE", minute=25)
        timely = dict(row, ticker="ONTIME", minute=35)

        def source(*args):
            yield self.observation(35)
            yield self.observation(36)

        with override_settings(HYBRID_LATE_ENTRY_RESEARCH_ENABLED=True, HYBRID_KITE_PIPELINE_ENABLED=True), patch.object(forward, "kite_observations", source), patch.object(forward, "inspect_prefix", return_value={"status": "theoretical_prefix", "entries": [late, timely]}), patch("apps.recommendations.hybrid_v55.review.prepare_hybrid_draft") as draft:
            self.client.post(self.url, {"action": "run_paper"})

        state = forward.read_state(self.org.pk, DAY)
        self.assertEqual(state["status"], "complete")
        self.assertEqual([e["ticker"] for e in state["entries"]], ["ONTIME"])
        self.assertEqual([e["ticker"] for e in state["missed_entries"]], ["LATE"])
        self.assertEqual(state["counts"]["missed_late"], 1)
        self.assertEqual(state["counts"]["observations"], 2)
        draft.assert_called_once()
        self.assertEqual(draft.call_args.args[2]["ticker"], "ONTIME")


@override_settings(HYBRID_OWNER_PREVIEW_ENABLED=False)
class KiteReadinessTests(SimpleTestCase):
    def test_missing_watched_inputs_block_before_routing(self):
        from .hybrid_v55 import features

        for eligible in (False, True):
            history = ({}, {}) if eligible else None
            outcome = (eligible, "eligible" if eligible else "missing_data", history, False)
            with (self.subTest(eligible=eligible),
                  patch.object(features, "validate_and_recover_symbol", return_value=outcome),
                  patch.object(features, "update_strict_eligible_manifest"),
                  patch.object(paper, "now", return_value=OPEN + dt.timedelta(minutes=26)),
                  patch.object(paper, "candles", return_value={DAY: {}})):
                source = forward._kite_feature_observations(
                    1, OPEN, Mock(), Mock(), Mock(), {"ABC": 123}, ["ABC"],
                    {"ABC": {"ohlc": {"close": 99}}}, {"ABC": 99}, Mock(), {"ABC": DAY},
                )
                with self.assertRaises(forward.Blocked):
                    next(source)

    def make_source(self,missing=False,unmapped=False):
        symbols=[f"STOCK{i}" for i in range(1000)]
        stamp=OPEN+dt.timedelta(minutes=15,seconds=5)
        master="tradingsymbol,instrument_token,segment,instrument_type\n"+"".join(f"{s},{i+1},NSE,EQ\n" for i,s in enumerate(symbols))
        expected="SYMBOL,SERIES\n"+"".join(f"{s},EQ\n" for s in symbols+( ["UNMAPPED"] if unmapped else []))
        response=Mock(status_code=200,content=expected.encode("utf8"))
        calls=[]
        def read(which,**params):
            calls.append(which)
            if which=="instruments/NSE":return master
            if which=="quote":return {key:{"timestamp":stamp.isoformat(),"ohlc":{"close":100,"high":108 if key=="NSE:STOCK0" else 101},"volume":200000} for key in params["i"] if not(missing and key=="NSE:STOCK0")}
            if which=="instruments/historical/1/5minute":
                return {"candles":[[(OPEN+dt.timedelta(minutes=5*i)).isoformat(),100+i*2,104+i*2,100+i*2,103+i*2,50000] for i in range(3)]}
            raise AssertionError(which)
        counts={}
        def progress(reason,**v):counts.update(v)
        with patch.object(paper,"now",return_value=stamp),patch.object(paper,"connect",return_value=read) as connect,patch("apps.recommendations.hybrid_v55.features.requests.get",return_value=response),patch.object(forward,"active_local_kite_session",return_value=("key","token",1)),patch("apps.recommendations.v55.portal.paper_monitoring_active",return_value=False):
            with self.assertRaises(forward.Blocked) as exc:
                list(forward.kite_observations(1,OPEN,progress,lambda:None))
            connect.assert_called_once_with(1,require_scoped=True)
        return counts,str(exc.exception),calls

    @override_settings(HYBRID_OWNER_PREVIEW_ENABLED=False)
    def test_scoped_readiness_real_parsers_with_verified_fixture(self):
        counts,reason,calls=self.make_source()
        self.assertEqual(counts["fresh_quotes"],1000)
        self.assertEqual(counts["opening_eligible"],1)
        self.assertEqual(counts["shortlist"],[dict(symbol="STOCK0",outcome="Opening momentum passed")])
        self.assertIn("Frozen snapshot source unverified",reason)
        self.assertIn("instruments/historical/1/5minute",calls)

    @override_settings(HYBRID_OWNER_PREVIEW_ENABLED=False)
    def test_hybrid_coordinates_with_active_long_via_shared_snapshot(self):
        from apps.recommendations.shared_market_data import MarketDataHub, SharedRateLimiter, session_fingerprint
        hub = MarketDataHub(SharedRateLimiter())
        fp = session_fingerprint("key", "token")
        hub.publish_opening_snapshot(
            org_id=1, session_fp=fp, day=OPEN.date(),
            quotes={"SYNTHETIC": {"last_price": 108.0, "volume": 200000, "timestamp": (OPEN + dt.timedelta(minutes=15, seconds=4)).isoformat(), "ohlc": {"close": 100.0, "high": 108.0}}},
            gaps={}, diagnostics={"recovered_count": 0}, attempted=1,
        )
        calls = []
        def read(which, **params):
            calls.append(which)
            if which == "instruments/NSE":
                return "tradingsymbol,instrument_token,segment,instrument_type\nSYNTHETIC,1,NSE,EQ\n"
            if which == "instruments/historical/1/5minute":
                return {"candles": [[(OPEN + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 50000] for k in range(3)]}
            raise AssertionError(f"Unexpected uncached call when shared snapshot exists: {which}")
        read._shared_hub = hub
        read._shared_session_fp = fp
        response = Mock(status_code=200, content=b"SYMBOL,SERIES,DATE OF LISTING\nSYNTHETIC,EQ,01-Jan-2020\n" + b"\n".join(f"S{i},EQ,01-Jan-2020".encode() for i in range(1000)))
        nse_rows = "tradingsymbol,instrument_token,segment,instrument_type\nSYNTHETIC,1,NSE,EQ\n" + "\n".join(f"S{i},{i+2},NSE,EQ" for i in range(1000))
        def read2(which, **params):
            calls.append(which)
            if which == "instruments/NSE":
                return nse_rows
            if which == "instruments/historical/1/5minute":
                return {"candles": [[(OPEN + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 50000] for k in range(3)]}
            raise AssertionError(f"Unexpected quote call when shared snapshot exists: {which}")
        read2._shared_hub = hub
        read2._shared_session_fp = fp
        # Also populate all 1001 symbols in shared_snap so reuse succeeds without quote calls
        hub.publish_opening_snapshot(
            org_id=1, session_fp=fp, day=OPEN.date(),
            quotes={s: {"last_price": 100.0, "volume": 50000, "timestamp": (OPEN + dt.timedelta(minutes=15, seconds=4)).isoformat(), "ohlc": {"close": 100.0, "high": 101.0}} for s in ["SYNTHETIC"] + [f"S{i}" for i in range(1000)]} | {"SYNTHETIC": {"last_price": 108.0, "volume": 200000, "timestamp": (OPEN + dt.timedelta(minutes=15, seconds=4)).isoformat(), "ohlc": {"close": 100.0, "high": 108.0}}},
            gaps={}, diagnostics={"recovered_count": 0}, attempted=1001,
        )
        stamp = OPEN + dt.timedelta(minutes=15, seconds=5)
        with patch("apps.recommendations.v55.portal.paper_monitoring_active", return_value=True), \
             patch.object(forward, "active_local_kite_session", return_value=("key", "token", 1)), \
             patch.object(paper, "now", return_value=stamp), \
             patch.object(paper, "connect", return_value=read2), \
             patch("apps.recommendations.hybrid_v55.features.requests.get", return_value=response):
            with self.assertRaisesMessage(forward.Blocked, "Frozen snapshot source unverified"):
                list(forward.kite_observations(1, OPEN, lambda *a, **k: None, lambda: None))
        self.assertNotIn("quote", calls)

    def test_stopped_empty_journal_is_retryable_with_audit_archive(self):
        import json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            day_str = str(OPEN.date())
            p = root / "1" / f"{day_str}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            stopped = {
                "day": day_str, "organization": 1, "capital": 100000,
                "status": "stopped", "reason": "Paper scan stopped by analyst.",
                "counts": {}, "entries": [], "shortlist": [], "attempt": 1,
            }
            p.write_text(json.dumps(stopped), encoding="utf8")
            with patch.object(forward, "root", return_value=root), patch.object(paper, "now", return_value=OPEN):
                st = forward.read_state(1, OPEN.date())
                self.assertTrue(st["retryable"])
            # Non-empty stopped journal must NOT be retryable
            p.write_text(json.dumps(dict(stopped, entries=[{"ticker": "AAA"}])), encoding="utf8")
            with patch.object(forward, "root", return_value=root), patch.object(paper, "now", return_value=OPEN):
                st_nonempty = forward.read_state(1, OPEN.date())
                self.assertFalse(st_nonempty["retryable"])

    def test_same_tenant_token_rotation_aborts_before_next_provider_request(self):
        auth=[("key","old",1)]
        def read(which,**params):
            self.assertEqual(which,"instruments/NSE")
            auth[0]=("key","new",1)
            return "tradingsymbol,instrument_token,segment,instrument_type\nSYNTHETIC,1,NSE,EQ\n"
        with patch.object(forward,"active_local_kite_session",side_effect=lambda:auth[0]),patch.object(paper,"connect",return_value=read),patch.object(paper,"now",return_value=OPEN),patch("apps.recommendations.hybrid_v55.features.requests.get") as nse,patch("apps.recommendations.v55.portal.paper_monitoring_active",return_value=False):
            with self.assertRaisesMessage(forward.Blocked,"Scoped Kite session changed"):
                list(forward.kite_observations(1,OPEN,lambda *a,**k:None,lambda:None))
            nse.assert_not_called()

    def test_gap_blocks_original_priority(self):
        counts,reason,calls=self.make_source(missing=True)
        self.assertEqual(counts["quote_gaps"],1);self.assertIn("Missing or stale quotes",reason)
        self.assertFalse(any("historical" in c for c in calls))

    def test_unmapped_universe_blocks_before_quotes(self):
        counts,reason,calls=self.make_source(unmapped=True)
        self.assertEqual(counts["unmapped"],1);self.assertIn("Incomplete NSE equity universe",reason)
        self.assertEqual(calls,["instruments/NSE"])
