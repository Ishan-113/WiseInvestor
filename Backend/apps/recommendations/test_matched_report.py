"""Fixture-only local archive/version and per-strategy presentation checks."""
import hashlib
import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate
from apps.organizations import test_researcher_workflow as fixtures

from .performance import matched_report as report, v55
from .performance.api import StrategyPerformance
from .performance.pdf import performance_pdf
from .performance.summary import summarize
from .v55.ledger import V55Ledger


def fixture(root):
    rows = []
    for index, (day, exit, fee, net) in enumerate((
        ("2022-01-03",110,.124,9.876),("2022-01-04",98,.345,-2.345))):
        row=v55.normalized(trade_id=f"fixture-{index}",day=day,symbol="FIXTURE",
            entry_time="09:30",entry=100,stop=95,target=110,exit_time="10:00",
            exit_price=exit,qty=1,gross=exit-100,charges=fee,net=net,
            source="historical_simulation")
        row.update(gross_pnl=exit-100,charges=fee,net_pnl=net)
        rows.append(row)
    stats=summarize(rows,100000)
    original=dict(capital=100000,trades=stats["total_trades"],days=stats["trading_days"],
        net=stats["net_pnl"],dd=-stats["max_drawdown"],wins=stats["wins"],losses=stats["losses"],
        fees=stats["charges"],win_rate=50,years={"2022":stats["net_pnl"]},
        equity_points=[[0,10000000],[2,10000753]])
    matched=dict(version=report.VERSION,schema_version=1,source_sha256="a"*64,
        archive_sessions=2,start="2022-01-03",end="2022-01-04",
        scenarios={"archive":{"100000":{"original":original,
                    "hybrid":dict(original,net=987.65),"hybrid_ledger":[]},
                    "50000":{"original":dict(original,capital=50000,net=4.20),
                              "hybrid":dict(original,capital=50000,net=8.40),"hybrid_ledger":[]}}},
        original_rows=rows,archive_trades=[{"date":r["entry_time"][:10],"net":r["net_pnl"]} for r in rows])
    path=report.report_path(root)
    path.parent.mkdir(parents=True)
    raw=json.dumps(matched,sort_keys=True).encode()
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


@override_settings(DEBUG=True,V55_MATCHED_REPORT_LOCAL=True)
class MatchedReportTests(SimpleTestCase):
    def test_summary_detail_filters_exact_and_mutation_isolated(self):
        with TemporaryDirectory() as tmp,patch.object(report,"REPORT_SHA256",fixture(tmp)):
            card=report.original_archive(tmp)
            full=report.backtest_section(tmp)
            self.assertEqual(card["report_version"],report.VERSION)
            self.assertEqual((card["net_inr"],card["trade_count"]),(7.53,2))
            self.assertEqual(full["summary"]["net_pnl"],7.53)
            self.assertEqual(full["days"][-1]["running_total"],7.53)
            self.assertEqual(full["summary"]["max_drawdown"],-2.35)
            self.assertEqual(full["days"][0]["trades"][0]["net_pnl"],9.876)
            selected=report.backtest_section(tmp,"2022-01-04","2022-01-04")
            self.assertEqual(selected["summary"]["net_pnl"],-2.35)
            self.assertEqual(selected["days"][0]["running_total"],-2.35)
            self.assertEqual(report.backtest_section(tmp,"2023-01-01")["summary"]["total_trades"],0)
            full["days"][0]["trades"][0]["net_pnl"]=0
            self.assertEqual(report.backtest_section(tmp)["days"][0]["trades"][0]["net_pnl"],9.876)

    def test_private_file_disabled_and_invalid_fingerprint_fails_closed(self):
        with TemporaryDirectory() as tmp,patch.object(report,"REPORT_SHA256",fixture(tmp)):
            with override_settings(V55_MATCHED_REPORT_LOCAL=False):
                self.assertIsNone(report.original_archive(tmp))
            with override_settings(DEBUG=False):
                self.assertIsNone(report.original_archive(tmp))
            with patch.object(report,"REPORT_SHA256","x"*64),self.assertRaises(ValueError):
                report.original_archive(tmp)

    def test_pdf_labels_archive_reference_capital_not_forward_wallet(self):
        with TemporaryDirectory() as tmp,patch.object(report,"REPORT_SHA256",fixture(tmp)):
            data={"wallet":20000,"from_date":None,"to_date":None,
                  "backtest":report.backtest_section(tmp)}
            pdf=performance_pdf(data,"backtest")
            self.assertIn(b"Reference capital: 100000",pdf)
            self.assertIn(report.VERSION.encode(),pdf)

    def test_per_strategy_ra_template_has_only_own_model_and_years(self):
        original=dict(net=123.45,days=1,years={"2022":123.45},trades=1,wins=1,losses=0,dd=0,fees=1,win_rate=100)
        hybrid=dict(original,net=987.65,years={"2022":987.65})
        run=SimpleNamespace(start=date(2022,1,3),end=date(2026,11,13),summary=hybrid,version=report.VERSION)
        base=dict(run=run,comparison=dict(original=original,hybrid=hybrid),matched_current=True,
                  scope="archive",wallet="100000",scope_label="Broad")
        a=render_to_string("organization/recommendations/v55_comparison.html",dict(base,current_model="original"))
        b=render_to_string("organization/recommendations/v55_comparison.html",dict(base,current_model="hybrid"))
        self.assertIn("123.45",a);self.assertNotIn("987.65",a)
        self.assertIn("987.65",b);self.assertNotIn("123.45",b)
        self.assertIn("V55 Long",a);self.assertNotIn("V55 Hybrid",a)
        self.assertIn("V55 Hybrid",b);self.assertNotIn("V55 Long",b)
        self.assertIn("no customer allocation or daily-turnover cap",a)
        self.assertIn("no customer allocation or daily-turnover cap",b)
        self.assertNotIn("1 lakh daily entry cap",a)


@override_settings(DEBUG=True,V55_MATCHED_REPORT_LOCAL=True,
                   OTP_USE_DJANGO_CACHE=True,CELERY_TASK_ALWAYS_EAGER=True)
class MatchedReportAccessTests(TestCase):
    def setUp(self):
        fixtures.ResearcherDirectoryAndWorkspaceTests.setUp(self)

    def test_new_capital_selects_verified_scenario_not_original_record(self):
        from .hybrid_v55.portal import comparison_context
        from .strategy_models import HybridResearchRun
        HybridResearchRun.objects.create(organization=self.org_alpha,
            fingerprint="f"*64,version="legacy",scope="archive",capital=100000,
            start=date(2023,1,3),end=date(2024,11,13),
            summary={"net":999},ledger=[],published=True)
        with TemporaryDirectory() as tmp,override_settings(STRATEGY_PERFORMANCE_ROOT=tmp),patch.object(
                report,"REPORT_SHA256",fixture(tmp)):
            factory=APIRequestFactory()
            req=factory.get("/?scope=archive&wallet=50000",HTTP_HOST="localhost")
            context=comparison_context(req,self.org_alpha)
            self.assertEqual(context["wallet"],"50000")
            self.assertEqual(context["comparison"]["original"]["net"],4.20)
            self.assertEqual(context["comparison"]["hybrid"]["net"],8.40)
            self.assertTrue(context["matched_current"])
            self.assertEqual(context["run"].start,date(2022,1,3))
            self.assertEqual(context["run"].end,date(2022,1,4))
            # No tenant publication means no research replay.
            self.assertIsNone(comparison_context(req,self.org_beta)["run"])
            # Missing scenario remains unavailable; never reuse 1L results.
            missing=factory.get("/?scope=archive&wallet=300000",HTTP_HOST="localhost")
            self.assertIsNone(comparison_context(missing,self.org_alpha)["run"])

    def test_direct_local_card_and_modal_match_hosted_uses_legacy(self):
        with TemporaryDirectory() as tmp,override_settings(STRATEGY_PERFORMANCE_ROOT=tmp),patch.object(
                report,"REPORT_SHA256",fixture(tmp)):
            factory=APIRequestFactory()
            def get(view, path, params, **kw):
                req=factory.get(path,params,HTTP_HOST="localhost",
                    HTTP_X_ORGANIZATION_ID=str(self.org_alpha.pk),**kw)
                force_authenticate(req,self.member_user)
                response=view.as_view()(req)
                self.assertEqual(response.status_code,200)
                return response.data["data"]
            card=get(V55Ledger,"/api/v1/recommendations/v55-ledger/",{"kind":"archive"})
            modal=get(StrategyPerformance,"/api/v1/recommendations/strategy-performance/",{"page":1})
            self.assertEqual(card["net_inr"],modal["backtest"]["summary"]["net_pnl"])
            self.assertEqual(modal["backtest"]["report_version"],report.VERSION)
            self.assertEqual(modal["backtest"]["pagination"]["count"],2)
            hosted=get(V55Ledger,"/api/v1/recommendations/v55-ledger/",{"kind":"archive"},
                       HTTP_X_FORWARDED_PROTO="https")
            self.assertEqual(hosted["report_version"],report.LEGACY_VERSION)
            self.assertEqual(hosted["net_inr"],204875.13)
