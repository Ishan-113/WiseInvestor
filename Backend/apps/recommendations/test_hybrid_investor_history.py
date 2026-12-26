from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
import os

from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User, Role
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization, OrganizationMembership
from .strategy_models import HybridResearchRun, StrategyAssignment, StrategyDefinition, StrategyScan
from .hybrid_v55 import history_api, engine
from .options_radar.api import AssignedStrategySignals


@override_settings(DEBUG=True, ALLOWED_HOSTS=["localhost", "testserver"])
class HybridInvestorHistoryTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Hybrid Alpha", slug="history-alpha", code="HA")
        self.other = Organization.objects.create(name="Hybrid Beta", slug="history-beta", code="HB")
        for key, org, plan in (("member", self.org, "GOLD"), ("free", self.org, "FREE"),
                               ("foreign", self.other, "GOLD")):
            user = User.objects.create_user(email=f"{key}@history.test", password="fixture-password",
                                            is_verified=True)
            OrganizationMembership.objects.create(organization=org, user=user,
                role=ensure_default_role(Role.RoleName.ORG_MEMBER), signup_plan=plan)
            setattr(self, key, user)
        self.standalone = User.objects.create_user(email="standalone@history.test",
                                                   password="fixture", is_verified=True)
        self.run = HybridResearchRun.objects.create(
            organization=self.org, fingerprint="a"*64, version=engine.VERSION,
            scope="archive", capital=100000, start=date(2022,1,3), end=date(2026,11,13),
            summary={}, ledger=[], published=True)
        rows = [
            dict(date=str(date(2022,1,3)+timedelta(days=i)), ticker=f"FIX{i:02d}",
                 arm="compression", minute=20, exit_minute=40, shares=1, entry=100,
                 stop=95, target=110, net=9, gross=10, fee=1, reason="target")
            for i in range(21)
        ]
        self.scenario = dict(
            start=date(2022,1,3), end=date(2026,11,13), version="fixture",
            summary=dict(capital=100000,net=189,trades=21,days=21,wins=21,losses=0,
                         win_rate=100,dd=0,fees=21,pending=0,
                         baseline_manifest_sessions=1199,comparison_manifest_checked=True,
                         equity_points=[[0,10000000],[1,10018900]],
                         original_v55={"net":-999999}),
            ledger=rows,
        )

    def get(self, user=None, org=None, *, catalog=False, params=None, **headers):
        req = APIRequestFactory().get("/api/v1/recommendations/hybrid-history/",
             params or {}, HTTP_HOST="localhost",
             **({"HTTP_X_ORGANIZATION_ID": str(org.pk)} if org else {}), **headers)
        if user:
            force_authenticate(req,user)
        return (AssignedStrategySignals if catalog else history_api.HybridHistory).as_view()(req)

    def test_catalog_lazy_and_no_execution_grants(self):
        with patch.object(history_api.matched_report, "ra_scenario") as reader:
            response = self.get(self.member,self.org,catalog=True)
            self.assertEqual(response.status_code,200)
            data=response.data["data"]
            hybrid=next(r for r in data["catalog"] if r["code"]=="v55-hybrid")
            self.assertTrue(hybrid["details_available"])
            self.assertFalse(hybrid["available"])
            self.assertEqual(data["strategies"],[])
            self.assertEqual(data["signals"],[])
            reader.assert_not_called()
        self.assertEqual(StrategyDefinition.objects.count(),0)
        self.assertEqual(StrategyAssignment.objects.count(),0)
        self.assertEqual(StrategyScan.objects.count(),0)

    def test_summary_projection_and_pagination(self):
        with patch.object(history_api.matched_report,"ra_scenario",return_value=self.scenario) as reader:
            response=self.get(self.member,self.org)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response["Cache-Control"],"private, no-store")
            data=response.data["data"]
            self.assertEqual(data["strategy"],"v55-hybrid")
            self.assertEqual(data["summary"]["net"],189)
            self.assertNotIn("original_v55", data["summary"])
            self.assertNotIn("ledger",data)
            self.assertFalse(reader.call_args.kwargs["include_ledger"])
            first=self.get(self.member,self.org,params={"kind":"days","page":1}).data["data"]
            next_page=self.get(self.member,self.org,params={"kind":"days","page":2}).data["data"]
            self.assertEqual(first["pagination"]["pages"],2)
            self.assertEqual(len(first["rows"]),20)
            self.assertEqual(first["rows"][0]["running_net"],189)
            self.assertEqual(len(first["rows"][0]["trade_rows"]),first["rows"][0]["trades"])
            self.assertNotIn("exit_price",first["rows"][0]["trade_rows"][0])
            self.assertEqual(len(next_page["rows"]),1)
            self.assertEqual(next_page["rows"][0]["running_net"],9)
            trade=self.get(self.member,self.org,params={"kind":"trades","search":"FIX00"}).data["data"]
            self.assertEqual(trade["pagination"]["count"],1)
            self.assertEqual(trade["rows"][0]["entry_time"],"09:35")
            self.assertEqual(trade["rows"][0]["exit_time"],"09:55")
            self.assertNotIn("exit",trade["rows"][0])
            self.assertNotIn("exit_price",trade["rows"][0])
            self.assertNotIn("order_id",trade["rows"][0])
            self.assertEqual(self.get(self.member,self.org,params={"kind":"broker"}).status_code,400)
            self.assertEqual(self.get(self.member,self.org,params={"page":0}).status_code,400)

    def test_denied_scopes_and_unpublished(self):
        with patch.object(history_api.matched_report,"ra_scenario",return_value=self.scenario) as reader:
            for user,org in ((None,self.org),(self.free,self.org),(self.foreign,self.org),
                             (self.foreign,self.other),(self.standalone,None)):
                self.assertGreaterEqual(self.get(user,org).status_code,400)
            with override_settings(DEBUG=False):
                self.assertEqual(self.get(self.member,self.org).status_code,403)
            self.assertEqual(self.get(self.member,self.org,HTTP_X_FORWARDED_FOR="1.1.1.1").status_code,403)
            self.run.published=False
            self.run.save(update_fields=["published"])
            self.assertEqual(self.get(self.member,self.org).status_code,403)
            reader.assert_not_called()

    def test_explicit_paid_active_investor(self):
        member = OrganizationMembership.objects.get(user=self.member, organization=self.org)
        with patch.object(history_api.matched_report, "ra_scenario") as reader:
            for plan in ("", "PENDING"):
                member.signup_plan = plan
                member.save(update_fields=["signup_plan"])
                self.assertGreaterEqual(self.get(self.member,self.org).status_code,400)
            member.signup_plan = "GOLD"
            member.role = ensure_default_role(Role.RoleName.RESEARCH_ANALYST)
            member.save(update_fields=["signup_plan","role"])
            self.assertEqual(self.get(self.member,self.org).status_code,403)
            member.role = ensure_default_role(Role.RoleName.ORG_MEMBER)
            member.is_active = False
            member.save(update_fields=["role","is_active"])
            self.assertGreaterEqual(self.get(self.member,self.org).status_code,400)
            member.is_active = True
            member.save(update_fields=["is_active"])
            self.member.is_active = False
            self.member.save(update_fields=["is_active"])
            self.assertGreaterEqual(self.get(self.member,self.org).status_code,400)
            self.member.is_active = True
            self.member.save(update_fields=["is_active"])
            self.org.is_active = False
            self.org.save(update_fields=["is_active"])
            self.assertGreaterEqual(self.get(self.member,self.org).status_code,400)
            reader.assert_not_called()

    def test_published_scope_authorizes_distinct_pinned_overlay(self):
        self.run.version = "legacy-research"
        self.run.end = date(2026,11,12)
        self.run.save(update_fields=["version","end"])
        with patch.object(history_api.matched_report,"ra_scenario",return_value=self.scenario):
            result=self.get(self.member,self.org).data["data"]["summary"]
            self.assertEqual(result["report_version"],"fixture")
            self.assertEqual(result["end"],"2026-11-13")
            self.assertIn("separate from the stored legacy research run",result["limitations"])
            self.assertEqual(self.run.version,"legacy-research")

    def test_missing_and_invalid_artifact_never_fallback(self):
        for value,status in ((None,404),(ValueError("fixture fingerprint mismatch"),400)):
            with patch.object(history_api.matched_report,"ra_scenario",
                              return_value=value if value is None else None,
                              side_effect=value if isinstance(value,Exception) else None):
                response=self.get(self.member,self.org)
                self.assertEqual(response.status_code,status)
                self.assertNotIn("summary",response.data.get("data") or {})

    def test_optional_actual_pinned_artifact(self):
        path=os.environ.get("WI_HYBRID_TEST_REPORT_ROOT")
        if not path:
            self.skipTest("Private derived matched artifact not supplied.")
        with override_settings(V55_MATCHED_REPORT_LOCAL=True,
                               STRATEGY_PERFORMANCE_ROOT=Path(path)):
            result=self.get(self.member,self.org).data["data"]["summary"]
            self.assertEqual((result["net"],result["trades"],result["days"],result["wins"],result["losses"]),
                             (203770.18,739,578,305,434))
            self.assertEqual((result["drawdown"],result["fees"],result["archive_sessions"]),
                             (19779.55,33186.3,1199))
            days=self.get(self.member,self.org,params={"kind":"days"}).data["data"]
            self.assertEqual(days["pagination"]["count"],578)
            self.assertEqual(days["rows"][0]["running_net"],203770.18)
            trades=self.get(self.member,self.org,params={"kind":"trades"}).data["data"]
            self.assertEqual(trades["pagination"]["count"],739)
