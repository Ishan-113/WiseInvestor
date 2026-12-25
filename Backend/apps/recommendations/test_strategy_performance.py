from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from django.test import SimpleTestCase, TestCase, override_settings
from apps.organizations import test_researcher_workflow as fixtures
from .performance.schema import parse_symbol,validate_trade,money
from .performance.storage import write_backtest,read_days,write_day,rebuild
from .performance.summary import summarize
from .performance import v55
from .models import PaperCall,PaperFill

# Times below are synthetic and only preserve the order supplied in the boss's
# acceptance fixture. These are not independently sourced historical executions.
SAMPLE="""27/11 NIFTY01DEC2625900CE 159.45 128.95 -1982.50
27/11 NIFTY01DEC2625800PE 181.75 241.75 3900.00
30/11 NIFTY01DEC2625800CE 132.50 157.85 1647.75
01/12 NIFTY01DEC2626000CE 61.25 133.65 4706.00
02/12 NIFTY08DEC2625700PE 209.35 252.45 2801.50
03/12 NIFTY08DEC2625800CE 171.05 139.00 -2083.25
03/12 NIFTY08DEC2625600PE 155.25 124.25 -2015.00
04/12 NIFTY08DEC2625700CE 173.80 144.95 -1875.25
08/12 NIFTY08DEC2625900CE 76.75 140.05 4114.50
08/12 NIFTY08DEC2626000PE 37.65 55.25 1144.00
09/12 NIFTY15DEC2626000PE 179.00 177.30 -110.50
10/12 NIFTY15DEC2626000CE 181.60 151.00 -1989.00
10/12 NIFTY15DEC2625800PE 119.40 172.20 3432.00
11/12 NIFTY15DEC2625600PE 131.05 100.45 -1989.00
11/12 NIFTY15DEC2625800CE 141.35 203.20 4020.25
14/12 NIFTY15DEC2625900CE 155.90 125.15 -1998.75
14/12 NIFTY15DEC2625800PE 93.80 64.20 -1924.00
16/12 NIFTY22DEC2625800PE 144.95 203.80 3825.25
17/12 NIFTY22DEC2625600CE 203.00 170.90 -2086.50
18/12 NIFTY22DEC2625600CE 144.90 206.50 4004.00
21/12 NIFTY22DEC2625600PE 80.60 85.80 338.00
22/12 NIFTY22DEC2625500PE 55.35 116.00 3942.25"""

def fixture_rows():
    rows=[]
    for i,line in enumerate(SAMPLE.splitlines()):
        d,s,e,x,p=line.split()
        day="2026-"+d[3:5]+"-"+d[:2]
        row=dict(trade_id=f"fixture-{i:02}",entry_time=f"{day}T09:{i:02}:00+05:30",
            tradingsymbol=s,**parse_symbol(s),side="BUY",group_service=None,client_id=None,
            qty=65,entry_price=float(e),exit_time=f"{day}T10:{i:02}:00+05:30",
            exit_qty=65,exit_price=float(x),gross_pnl=float(p),charges=None,net_pnl=None,
            broker="Dhan",strategy="dhan_trend",execution_source="test_fixture",
            holding_minutes=60,order_ids=[])
        rows.append(validate_trade(row))
    return rows


class PerformanceTests(SimpleTestCase):
    def test_boss_sample_and_atomic_rerun(self):
        rows=fixture_rows()
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            result=write_backtest(base,"dhan_trend",rows)
            again=write_backtest(base,"dhan_trend",rows)
            for s in (result,again):
                self.assertEqual(s["total_trades"],22)
                self.assertEqual((s["wins"],s["losses"]),(12,10))
                self.assertAlmostEqual(s["win_rate"],54.55)
                self.assertEqual(s["gross_pnl"],19821.75)
                self.assertIsNone(s["net_pnl"])
                self.assertEqual(s["profit_factor"],2.10)
                self.assertEqual((s["trading_days"],s["profitable_days"]),(16,11))
                self.assertEqual(s["best_day"],{"date":"2026-12-08","pnl":5258.5})
                self.assertEqual(s["worst_day"],{"date":"2026-12-03","pnl":-4098.25})
                self.assertEqual(s["max_drawdown"],-5973.5)
                self.assertEqual(s["longest_losing_streak"],3)
            self.assertEqual(len(list((base/"daily").glob("*.json"))),16)

    def test_rejected_backtest_rerun_leaves_entire_archive_unchanged(self):
        # Two synthetic dates. The first would be superseded and the second
        # replaced; a later invalid row must not mutate any existing file.
        first, second, third = fixture_rows()[0], fixture_rows()[2], fixture_rows()[3]
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            write_backtest(base,"dhan_trend",[first,second,third])
            def snapshot():
                return {p.relative_to(base):p.read_bytes() for p in base.rglob("*.json")}
            before=snapshot()
            # Gross P&L is invalid on a later date.
            with self.assertRaisesRegex(ValueError,"Gross P&L mismatch"):
                write_backtest(base,"dhan_trend",[dict(second,trade_id="replacement"),dict(third,gross_pnl=0)],
                    expected_days=[first["entry_time"][:10]])
            self.assertEqual(snapshot(),before)
            # Conflict with untouched date must be discovered before replacing
            # a daily file or moving the no-trade date to superseded/.
            with self.assertRaisesRegex(ValueError,"Conflicting duplicate trade ID"):
                write_backtest(base,"dhan_trend",[dict(third,trade_id=second["trade_id"])],
                    expected_days=[first["entry_time"][:10]])
            self.assertEqual(snapshot(),before)
            # A schema-valid extension may still be unserializable.
            with self.assertRaises(ValueError):
                write_backtest(base,"dhan_trend",[dict(third,extra=float("nan"))],
                    expected_days=[first["entry_time"][:10]])
            self.assertEqual(snapshot(),before)
            result=write_backtest(base,"dhan_trend",[dict(third,trade_id="corrected")],
                expected_days=[first["entry_time"][:10]])
            self.assertEqual(result["missing_days"],[])
            self.assertEqual(result["total_trades"],2)
            self.assertEqual(len(list((base/"superseded").glob("*.json"))),1)

    def test_compact_atomic_json_preserves_values_and_invalid_write(self):
        import json
        from .performance.storage import atomic_json
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"report.json"
            value={"trades":[{"symbol":"TEST", "net":1.25}],"label":"\u20b9"}
            atomic_json(path,value)
            raw=path.read_text(encoding="utf-8")
            self.assertEqual(json.loads(raw),value)
            self.assertLess(len(raw),len(json.dumps(value,ensure_ascii=False,indent=2)))
            with self.assertRaises(ValueError):atomic_json(path,{"bad":float("nan")})
            self.assertEqual(path.read_text(encoding="utf-8"),raw)

    def test_fast_daily_summary_matches_full_summary(self):
        from collections import defaultdict
        from .performance.summary import daily_summary
        grouped=defaultdict(list)
        for row in v55.archive_rows()+fixture_rows():
            grouped[row["entry_time"][:10]].append(row)
        for rows in [[],*grouped.values(),fixture_rows(),[fixture_rows()[0]]*2+fixture_rows()[1:]]:
            result=daily_summary(rows)
            reference=summarize(rows)
            reference["max_intraday_drawdown"]=reference["max_drawdown"]
            self.assertEqual(result,{k:reference[k] for k in result})

    def test_option_parser_and_validation(self):
        self.assertEqual(parse_symbol("NIFTY22DEC2625500PE"),
            dict(underlying="NIFTY",expiry="2026-12-22",strike=25500.0,option_type="PE"))
        with self.assertRaises(ValueError): parse_symbol("NIFTY31FEB2625500PE")
        with self.assertRaises(ValueError): parse_symbol("SCI")
        row=fixture_rows()[0]
        with self.assertRaises(ValueError): validate_trade(dict(row,entry_time="2026-11-27T09:00:00Z"))
        with self.assertRaises(ValueError): validate_trade(dict(row,net_pnl=1))
        with self.assertRaises(ValueError): validate_trade(dict(row,gross_pnl=0))

    def test_duplicate_and_trade_level_drawdown(self):
        row=fixture_rows()[0]
        s=summarize([row,row])
        self.assertEqual(s["total_trades"],1)
        self.assertEqual(s["duplicate_trade_ids"],[row["trade_id"]])
        with self.assertRaises(ValueError): summarize([row,dict(row,gross_pnl=123)])
        buy=dict(row,side="SELL",gross_pnl=-row["gross_pnl"])
        validate_trade(buy)
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            write_day(base,"dhan_trend","forward","2026-11-27",[row])
            summary=rebuild(base,"dhan_trend","forward",expected_days=["2026-11-27","2026-11-30","2026-12-01"],known_no_trade=["2026-11-30"])
            self.assertEqual(summary["missing_days"],["2026-12-01"])

    def test_real_v55_archive(self):
        rows=v55.archive_rows()
        self.assertEqual(len(rows),690)
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            result=v55.export_archive(base=base)
            self.assertEqual(result["total_trades"],690)
            self.assertEqual(result["net_pnl"],204875.13)
            self.assertEqual(result["daily_files"],520)
            # Same archive month rerun retains other dates without duplicating.
            result=v55.export_archive("2026-10-01","2026-10-31",base=base)
            self.assertEqual(result["total_trades"],690)


@override_settings(OTP_USE_DJANGO_CACHE=True,CELERY_TASK_ALWAYS_EAGER=True)
class ForwardTests(TestCase):
    def setUp(self):
        fixtures.ResearcherDirectoryAndWorkspaceTests.setUp(self)

    def test_db_source_private_scope_and_corrections(self):
        from django.utils import timezone
        with TemporaryDirectory() as tmp,override_settings(STRATEGY_PERFORMANCE_ROOT=tmp):
            call=PaperCall.objects.create(organization=self.org_alpha,analyst=self.analyst_a,
                day=date(2026,12,22),symbol="SCI",entry_min=220,entry_max=223,stop=214,target=235,note="")
            f=PaperFill.objects.create(call=call,user=self.member_user,wallet=20000,
                quantity=14,price=Decimal("220.90"),settlement=dict(remaining=0,exit_time="12:00",
                exit_price="224.20",gross="46.20",costs="6.19",net="40.01"))
            PaperFill.objects.filter(pk=f.pk).update(placed_at=timezone.datetime.fromisoformat("2026-12-22T09:32:39+05:30"))
            from unittest.mock import patch
            with patch.object(v55,"db_rows",wraps=v55.db_rows) as db_read, patch.object(v55,"read_days",wraps=v55.read_days) as disk_read:
                s=v55.export_forward(self.org_alpha.pk,self.member_user.pk,20000,call.day)
                self.assertEqual(db_read.call_count,1)
                self.assertEqual(disk_read.call_count,1)
            self.assertEqual((s["total_trades"],s["net_pnl"]),(1,40.01))
            data=v55.comparison(self.org_alpha.pk,self.member_user.pk,20000)
            self.assertEqual(data["forward"]["checks"]["mismatched_days"],[])
            self.assertEqual(v55.db_rows(self.org_alpha.pk,self.analyst_a.pk,20000),[])
            self.assertEqual(v55.db_rows(self.org_alpha.pk,self.member_user.pk,100000),[])
            f.settlement=dict(f.settlement,exit_price="224.30",gross="47.60",net="41.41")
            f.save(update_fields=["settlement"])
            data=v55.comparison(self.org_alpha.pk,self.member_user.pk,20000)
            self.assertEqual(data["forward"]["checks"]["mismatched_days"],["2026-12-22"])
            self.assertEqual(v55.export_forward(self.org_alpha.pk,self.member_user.pk,20000,call.day)["net_pnl"],41.41)

    def test_api_scope(self):
        from rest_framework.test import APIRequestFactory,force_authenticate
        from .performance.api import StrategyPerformance
        with TemporaryDirectory() as tmp,override_settings(STRATEGY_PERFORMANCE_ROOT=tmp):
            factory=APIRequestFactory()
            for org,allowed in ((self.org_alpha,True),(self.org_beta,False)):
                req=factory.get("/api/v1/recommendations/strategy-performance/",{"wallet":"20000"},HTTP_X_ORGANIZATION_ID=str(org.pk))
                force_authenticate(req,self.member_user)
                response=StrategyPerformance.as_view()(req)
                self.assertEqual(response.status_code==200,allowed)

    def test_paginated_performance_and_admin_only_pdf(self):
        from base64 import b64decode
        from rest_framework.test import APIRequestFactory,force_authenticate
        from .performance.api import StrategyPerformance
        with TemporaryDirectory() as tmp,override_settings(STRATEGY_PERFORMANCE_ROOT=tmp):
            v55.export_archive()
            factory=APIRequestFactory()
            def get(user, **params):
                req=factory.get("/api/v1/recommendations/strategy-performance/",params,
                    HTTP_X_ORGANIZATION_ID=str(self.org_alpha.pk))
                force_authenticate(req,user)
                return StrategyPerformance.as_view()(req)
            first=get(self.member_user,page=1)
            self.assertEqual(first.status_code,200)
            data=first.data["data"]
            self.assertFalse(data["can_export_pdf"])
            back=data["backtest"]
            self.assertEqual(len(back["days"]),20)
            self.assertEqual(back["pagination"]["count"],520)
            self.assertEqual(back["summary"]["total_trades"],690)
            second=get(self.member_user,page=2).data["data"]["backtest"]
            self.assertEqual(second["summary"],back["summary"])
            self.assertFalse({d["date"] for d in back["days"]}&{d["date"] for d in second["days"]})
            self.assertEqual(get(self.member_user,export="pdf").status_code,403)
            self.assertEqual(get(self.analyst_a,export="pdf").status_code,403)
            admin=get(self.alpha_admin,page=1)
            self.assertTrue(admin.data["data"]["can_export_pdf"])
            out=get(self.alpha_admin,export="pdf",mode="backtest",**{"from":"2026-11-02","to":"2026-11-06"})
            self.assertEqual(out.status_code,200)
            pdf=b64decode(out.data["data"]["pdf_base64"])
            self.assertTrue(pdf.startswith(b"%PDF-"))
            self.assertIn(b"11/06/26",pdf)
            self.assertNotIn(b"10/30/26",pdf)
            self.assertIn(b"Simulated performance",pdf)
            self.assertIn(b"%%EOF",pdf)
