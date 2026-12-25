"""Focused synthetic import integrity regressions; no live account or market data."""
from copy import deepcopy
from datetime import date, timedelta
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from apps.organizations.models import Organization
from .hybrid_v55.reports import read_baselines, read_report, validate_ledger, SCOPES, WALLETS, START, END
from .strategy_models import HybridResearchRun


def fixture_report():
    trade=dict(date=START,ticker="TEST",minute=25,exit_minute=40,shares=10,entry=100,stop=95,target=110,
               net=90,gross=100,fee=10,reason="target",arm="test")
    base=dict(trades=1,days=1,pending=0,net=90,fees=10,dd=0,win_rate=100,wins=1,losses=0,gross=100,
              years={"2022":90},ledger=[trade],traded_dates=[START])
    stress_trade=dict(trade,net=80,gross=90)
    stress=dict(base,net=80,gross=90,years={"2022":80},ledger=[stress_trade])
    config=dict(turn=75,width=.012,bars=3,atr_mult=0,opening_fraction=0,close_strength=.6,breakout_min=0,
                relative_vol=0,clearance=1.25,require_known=False,retest=False,target=4,cutoff=285,exitminute=359,
                maxhold=0,trail=0,riskmin=.003,riskmax=.025,gainmin=.04,opening_strength=False)
    result={scope:{str(cap):{"base":deepcopy(base),"stress":deepcopy(stress)} for cap in WALLETS} for scope in SCOPES}
    hybrid={"results":[{"config":dict(config,exitminute=360)},{"config":config,"results":result}]}
    dates=[(date.fromisoformat(START)+timedelta(days=i)).isoformat() for i in range(1198)]+[END]
    universe=["TEST"]+[f"FIX{i}" for i in range(495)]
    baseline={"dates":dates,"universe":universe,"results":{scope:{"v55":{str(cap):{"all":deepcopy(base)} for cap in WALLETS}} for scope in SCOPES}}
    return hybrid,baseline


def write_json(path,payload):
    path.write_text(json.dumps(payload),encoding="utf-8")
    return path


class HybridReportIntegrityTests(SimpleTestCase):
    def test_validate_ledger_rejects_nonfinite_summary_numbers(self):
        hybrid,_=fixture_report()
        base=hybrid["results"][1]["results"]["archive"]["100000"]["base"]
        for field in ("net","fees","dd","win_rate","gross"):
            for invalid in (float("nan"),float("inf"),-float("inf"),True):
                with self.subTest(field=field,invalid=invalid),self.assertRaises(ValueError):
                    validate_ledger(dict(base,**{field:invalid}),base["ledger"],100000)
        with self.assertRaises(ValueError):
            validate_ledger(dict(base,years={"2022":float("nan")}),base["ledger"],100000)

    def test_stress_ledger_validation_and_summary_only_label(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/"report.json"
            hybrid,_=fixture_report()
            rows=read_report(write_json(path,hybrid))
            self.assertEqual(rows[0][3]["stress_net"],80)
            self.assertTrue(rows[0][3]["stress_ledger_verified"])
            self.assertNotIn("archive_sessions",rows[0][3])
            self.assertNotIn("comparison_manifest_checked",rows[0][3])
            stress=hybrid["results"][1]["results"]["archive"]["20000"]["stress"]
            stress.update(net=81,gross=91,years={"2022":81})
            with self.assertRaises(ValueError):read_report(write_json(path,hybrid))
            stress.pop("ledger")
            # A coherent summary with no source ledger remains explicitly unverified.
            rows=read_report(write_json(path,hybrid))
            self.assertFalse(rows[0][3]["stress_ledger_verified"])
            self.assertEqual(rows[0][3]["stress_net"],81)
            stress["net"]=float("nan")
            with self.assertRaises(ValueError):read_report(write_json(path,hybrid))
            stress["net"]=82
            with self.assertRaises(ValueError):read_report(write_json(path,hybrid))

    def test_manifest_checks_dates_and_only_matched_symbols(self):
        with TemporaryDirectory() as directory:
            p=Path(directory)
            hybrid,baseline=fixture_report()
            _,manifest=read_baselines(write_json(p/"baseline.json",baseline),include_manifest=True)
            rows=read_report(write_json(p/"report.json",hybrid),manifest=manifest)
            self.assertEqual(rows[0][3]["baseline_manifest_sessions"],1199)
            self.assertTrue(rows[0][3]["comparison_manifest_checked"])
            broad=hybrid["results"][1]["results"]["archive"]["20000"]["base"]
            broad["ledger"][0]["ticker"]="OUTSIDE_COMMON"
            read_report(write_json(p/"report.json",hybrid),manifest=manifest)
            matched=hybrid["results"][1]["results"]["archive common"]["20000"]["stress"]
            matched["ledger"][0]["ticker"]="OUTSIDE_COMMON"
            with self.assertRaises(ValueError):read_report(write_json(p/"report.json",hybrid),manifest=manifest)
            matched["ledger"][0]["ticker"]="TEST"
            broad["ledger"][0]["date"]="2026-01-01"
            broad["traded_dates"]=["2026-01-01"]
            broad["years"]={"2026":90}
            with self.assertRaises(ValueError):read_report(write_json(p/"report.json",hybrid),manifest=manifest)
            baseline["universe"][0]="OUTSIDE_COMMON"
            with self.assertRaises(ValueError):read_baselines(write_json(p/"baseline.json",baseline))
            baseline["universe"][0]="TEST"
            baseline["dates"][0]=baseline["dates"][1]
            with self.assertRaises(ValueError):read_baselines(write_json(p/"baseline.json",baseline))


@override_settings(DEBUG=True)
class HybridReportReimportTests(TestCase):
    def test_reimport_same_fingerprint_without_baseline_keeps_verified_comparator(self):
        org=Organization.objects.create(name="Import fixture",slug="test-import",code="TEST-IMP")
        hybrid,baseline=fixture_report()
        with TemporaryDirectory() as directory:
            p=Path(directory)
            hp=write_json(p/"report.json",hybrid);bp=write_json(p/"baseline.json",baseline)
            call_command("publish_hybrid_research",str(hp),organization=org.slug,baseline_report=str(bp),publish=True,stdout=StringIO())
            first={r.fingerprint:r.summary for r in HybridResearchRun.objects.filter(organization=org)}
            self.assertEqual(len(first),6)
            self.assertTrue(all(s.get("comparison_manifest_checked") and "original_v55" in s for s in first.values()))
            call_command("publish_hybrid_research",str(hp),organization=org.slug,publish=True,stdout=StringIO())
            after={r.fingerprint:r.summary for r in HybridResearchRun.objects.filter(organization=org)}
            self.assertEqual(first,after)
            # A distinct fingerprint must not inherit a baseline from another report.
            hybrid["revision"]="different source"
            write_json(hp,hybrid)
            call_command("publish_hybrid_research",str(hp),organization=org.slug,publish=True,stdout=StringIO())
            new=HybridResearchRun.objects.filter(organization=org).exclude(fingerprint__in=first.keys())
            self.assertEqual(new.count(),6)
            self.assertTrue(all("original_v55" not in r.summary and not r.summary.get("comparison_manifest_checked") for r in new))
