import json
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate
from apps.organizations import test_researcher_workflow as fixtures
from apps.brokers.models import Broker, UserBrokerAccount
from apps.executions.models import TradeExecution, TradeExecutionLeg
from apps.instruments.models import Exchange, Instrument
from apps.orders.models import BrokerOrder, BrokerOrderFill
from .models import PaperCall, PaperFill, Recommendation, RecommendationLeg
from .v55 import operations, paper, portal, review

DAY = date(2026,12,23)
CLOCK = datetime(2026,12,23,16,0,tzinfo=paper.IST)


class ScannerOperationsTests(SimpleTestCase):
    @override_settings(DEBUG=True, V55_AUTO_SCAN_ENABLED=False, KITE_LOCAL_QUOTE_SESSION_FILE="fixture")
    def test_manual_session_status_is_independent_of_scheduler(self):
        org = SimpleNamespace(pk=8)
        with patch.object(operations, "OrganizationMembership") as members, patch.object(
            operations, "active_local_kite_session", return_value=("fixture", "fixture", org.pk)
        ) as session:
            members.objects.select_related.return_value.filter.return_value = []
            info = operations.readiness(org, CLOCK)
            self.assertTrue(info["scoped_session"])
            self.assertFalse(info["configured"])
            self.assertFalse(info["market_data_verified"])
            self.assertNotIn("fixture", json.dumps(info))
            self.assertFalse(operations.readiness(SimpleNamespace(pk=9), CLOCK)["scoped_session"])
            with override_settings(V55_AUTO_SCAN_ENABLED=True):
                self.assertTrue(operations.readiness(org, CLOCK)["configured"])
            session.return_value = None
            self.assertFalse(operations.readiness(org, CLOCK)["scoped_session"])
            session.reset_mock()
            with override_settings(DEBUG=False):
                self.assertFalse(operations.readiness(org, CLOCK)["scoped_session"])
                session.assert_not_called()

    def test_missing_is_not_zero_and_legacy_shortlist_matches(self):
        with TemporaryDirectory() as tmp, patch.object(portal,"journal",return_value=Path(tmp)):
            org=SimpleNamespace(pk=1)
            report=operations.scan_status(org,DAY,CLOCK)
            self.assertEqual(report["status"],"not_started")
            self.assertIsNone(report["shortlist"])
            path=Path(tmp)/"2026-12-23.json"
            path.write_text(json.dumps({"complete": True, "trades": [],
                "scanner":{"counts":{"Scanned":2459,"Shortlisted":3,"Entered":1},
                "groups":[["Breakout","No breakout by 09:40 IST",["IREDA","NATCOPHARM"]],
                          ["Entered","Paper entry at 09:30 IST",["SFCTECH"]],
                          ["Volume","Too low",["OTHER"]]]}}), encoding="utf-8")
            report=operations.scan_status(org,DAY,CLOCK)
            self.assertEqual(report["status"],"complete")
            self.assertEqual({r["symbol"] for r in report["shortlist"]},{"IREDA","NATCOPHARM","SFCTECH"})
            self.assertEqual(report["counts"]["Scanned"],2459)
            self.assertEqual(report["last_completed"],str(DAY))
            self.assertEqual(next(r for r in report["shortlist"] if r["symbol"]=="IREDA")["reason"],"No breakout by 09:40 IST")

    def test_partial_progress_without_snapshot(self):
        with TemporaryDirectory() as tmp, patch.object(portal,"journal",return_value=Path(tmp)):
            folder=Path(tmp)
            (folder/"2026-12-23.lock").touch()
            (folder/"2026-12-23.progress").write_text(json.dumps(dict(message="Opening scan",at="2026-12-23T09:31:00+05:30",checked=600,universe=2459)),encoding="utf-8")
            clock=CLOCK.replace(hour=9,minute=34)
            scan=operations.scan_status(SimpleNamespace(pk=1),DAY,clock)
            self.assertEqual(scan["status"],"delayed")
            self.assertEqual(scan["checked"],600)
            self.assertIsNone(scan["signal_count"])

    def test_scheduled_export_retries_and_updates_late_status(self):
        from .performance import tasks
        with patch.object(tasks,"_last_final_day",None),patch.object(tasks,"_last_report_slot",None),patch.object(tasks.v55,"export_all") as forward,patch.object(operations,"export_day") as export:
            tasks.final_export_if_due(CLOCK.replace(hour=14))
            export.assert_not_called()
            tasks.final_export_if_due(CLOCK)
            tasks.final_export_if_due(CLOCK.replace(minute=1))
            tasks.final_export_if_due(CLOCK.replace(minute=5))
            self.assertEqual(export.call_count,2)
            forward.assert_called_once_with(DAY)


@override_settings(OTP_USE_DJANGO_CACHE=True,CELERY_TASK_ALWAYS_EAGER=True)
class LifecycleTests(TestCase):
    def setUp(self):
        fixtures.ResearcherDirectoryAndWorkspaceTests.setUp(self)
        self.call=PaperCall.objects.create(organization=self.org_alpha,analyst=self.analyst_a,day=DAY,
            symbol="DEMO",entry_min=100,entry_max=101,stop=98,target=110,note="test")
        exchange,_=Exchange.objects.get_or_create(exchange_code="NSE",defaults={"exchange_name":"NSE"})
        inst=Instrument.objects.create(exchange=exchange,instrument_token="OPS-TEST",trading_symbol="OPSDEMO",instrument_type="EQ")
        rec=Recommendation.objects.create(organization=self.org_alpha,created_by=self.analyst_a,
            recommendation_code=review.code_for(self.call),title="Ops test",underlying_symbol="DEMO",exchange=exchange)
        rec_leg=RecommendationLeg.objects.create(recommendation=rec,instrument=inst,leg_number=1,transaction_type="BUY",recommended_quantity=3)
        broker=Broker.objects.get(broker_code="ZERODHA",organization=self.org_alpha)
        account=UserBrokerAccount.objects.create(user=self.member_user,organization=self.org_alpha,broker=broker,broker_client_id="OPS-TEST")
        execution=TradeExecution.objects.create(user=self.member_user,recommendation=rec,user_broker_account=account,
            execution_code="EXE-OPS-TEST",idempotency_key="OPS-TEST")
        self.leg=TradeExecutionLeg.objects.create(trade_execution=execution,recommendation_leg=rec_leg,instrument=inst,
            leg_number=1,transaction_type="BUY",order_type="LIMIT",requested_quantity=3,limit_price=100,
            leg_snapshot={"stop_loss_price":"98","target_price":"110"})
        self.order=BrokerOrder.objects.create(trade_execution_leg=self.leg,user_broker_account=account,
            broker_order_id="OPS-ORDER",trading_symbol="DEMO",transaction_type="BUY",quantity=3,order_status="OPEN")
        PaperFill.objects.create(call=self.call,user=self.member_user,wallet=100000,price=100,quantity=3,
            settlement=dict(remaining=0,exit_time="12:00",net="12.50"))

    def test_entry_is_not_closed_trade_and_synthetic_fill_is_not_confirmed(self):
        def state():return operations.executions(self.org_alpha,self.member_user,DAY)["executions"][0]
        self.assertEqual(state()["state"],"Order submitted")
        self.assertEqual(state()["planned_risk"],"6.00")
        BrokerOrderFill.objects.create(broker_order=self.order,broker_trade_id="FILL-FAKE",fill_quantity=3,fill_price=100,exchange_timestamp=timezone.now())
        self.assertEqual(state()["confirmed_fill_qty"],0)
        BrokerOrderFill.objects.create(broker_order=self.order,broker_trade_id="REAL-TEST",fill_quantity=3,fill_price=100,exchange_timestamp=timezone.now())
        row=state()
        self.assertEqual(row["state"],"Entry filled")
        self.assertIsNone(row["realized_pnl"])
        self.assertEqual(row["exit_status"],"Exit not reconciled")
        self.assertEqual(operations.executions(self.org_alpha,self.analyst_a,DAY)["executions"],[])
        self.assertEqual(operations.executions(self.org_beta,self.member_user,DAY)["executions"],[])

    def test_reports_idempotent_shared_private_and_api_scope(self):
        with TemporaryDirectory() as tmp, override_settings(STRATEGY_PERFORMANCE_ROOT=tmp), patch.object(portal,"journal",return_value=Path(tmp)/"empty"),patch.object(paper,"now",return_value=CLOCK):
            operations.export_day(DAY,CLOCK)
            operations.export_day(DAY,CLOCK)
            shared=json.loads(operations.shared_path(self.org_alpha,DAY).read_text())
            own=json.loads(operations.private_path(self.org_alpha,self.member_user,DAY).read_text())
            other=json.loads(operations.private_path(self.org_alpha,self.analyst_a,DAY).read_text())
            self.assertNotIn("executions",shared)
            self.assertEqual(len(shared["signals"]),1)
            self.assertEqual(len(own["executions"]),1)
            self.assertEqual(own["simulations"][0]["net"],"12.50")
            self.assertEqual(other["executions"],[])
            payload={"complete":True,"asof":CLOCK.isoformat(),"trades":[],
                "scanner":{"counts":{"Scanned":5,"Shortlisted":3,"Entered":1},
                    "shortlisted_symbols":["SFCTECH","IREDA","NATCOPHARM"],
                    "groups":[["Entered","Paper entry at 09:30 IST",["SFCTECH"]],
                              ["Breakout","No breakout by 09:40 IST",["IREDA","NATCOPHARM"]],
                              ["Data gap","Quote older than 90 seconds",["PRIVATESTOCK"]]],
                    "quote_diagnostics":{"initial_count":2,"remaining_count":1,"recovered_count":1,
                        "remaining_reasons":{"Quote older than 90 seconds":1}}}}
            with patch.object(portal,"snapshot",return_value=payload):
                from django.test import Client
                client=Client()
                client.force_login(self.analyst_a)
                # Force-login uses the same active membership resolver as the workspace.
                page=client.get("/o/alpha-advisory/workspace/v55/")
                self.assertEqual(page.status_code,200)
                self.assertContains(page,"Today's shortlisted stocks")
                for symbol in ["SFCTECH","IREDA","NATCOPHARM"]:
                    self.assertContains(page,symbol)
                self.assertContains(page,"No breakout by 09:40 IST")
                self.assertContains(page,"Quote recovery")
                req=APIRequestFactory().get("/api/v1/recommendations/v55-operations/",HTTP_X_ORGANIZATION_ID=str(self.org_alpha.pk))
                force_authenticate(req,self.member_user)
                response=operations.V55Operations.as_view()(req)
                self.assertEqual(response.status_code,200)
                scanner=response.data["data"]["scanner"]
                for key in ["shortlist","groups","progress","quote_diagnostics"]:
                    self.assertNotIn(key,scanner)
                self.assertNotIn("PRIVATESTOCK",str(response.data))
            for org,ok in ((self.org_alpha,True),(self.org_beta,False)):
                req=APIRequestFactory().get("/api/v1/recommendations/v55-operations/",HTTP_X_ORGANIZATION_ID=str(org.pk))
                force_authenticate(req,self.member_user)
                response=operations.V55Operations.as_view()(req)
                self.assertEqual(response.status_code==200,ok)

    @override_settings(DEBUG=True)
    def test_reader_contention_page_and_api_preserve_last_good_snapshot(self):
        from django.test import Client
        from .scanner_journal import write_json
        from .performance.storage import atomic_json
        with TemporaryDirectory() as tmp, patch.object(portal,"journal",return_value=Path(tmp)),patch.object(paper,"now",return_value=CLOCK):
            page=Client()
            page.force_login(self.analyst_a)
            path=Path(tmp)/f"{DAY}.json"
            progress=path.with_suffix(".progress")
            path.with_suffix(".lock").touch()
            write_json(path,{"trades":[],"complete":False,"asof":CLOCK.isoformat()})
            write_json(progress,{"message":"Checking candles","checked":300})
            def poll():
                self.assertEqual(page.get("/o/alpha-advisory/workspace/v55/").status_code,200)
                req=APIRequestFactory().get("/api/v1/recommendations/v55-operations/",HTTP_X_ORGANIZATION_ID=str(self.org_alpha.pk))
                force_authenticate(req,self.member_user)
                with override_settings(V55_AUTO_REVIEW_ORGANIZATIONS=[self.org_alpha.slug]):
                    response=operations.V55Operations.as_view()(req)
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.data["data"]["signals"],[])
                self.assertNotIn("checked",response.data["data"]["scanner"])
            import os
            with path.open("rb") as reader,progress.open("rb") as sidecar:
                poll()
                if os.name=="nt":
                    with self.assertRaises(PermissionError):write_json(path,{"trades":[],"complete":True})
                    self.assertFalse(write_json(progress,{"checked":600},best_effort=True))
                    self.assertFalse(portal.snapshot(Path(tmp),DAY)["complete"])
                    self.assertEqual(json.loads(progress.read_text())["checked"],300)
                    poll()
            write_json(path,{"trades":[],"complete":True})
            self.assertTrue(portal.snapshot(Path(tmp),DAY)["complete"])
            report=Path(tmp)/"report.json"
            atomic_json(report,{"version":1})
            with report.open("rb") as reader, patch("apps.recommendations.scanner_journal.time.sleep",side_effect=lambda _:reader.close()):
                atomic_json(report,{"version":2})
            self.assertEqual(json.loads(report.read_text()),{"version":2})
