import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate
from apps.organizations import test_researcher_workflow as fixtures
from .v55 import ledger, paper, portal


class ArchiveTests(SimpleTestCase):
    def test_original_archive_reconciles(self):
        data = json.loads(ledger.ARCHIVE.read_text(encoding="utf-8"))
        self.assertEqual(data["kind"], "historical_simulation")
        rows = data["trades"]
        self.assertEqual(len(rows), 690)
        self.assertEqual(sum(Decimal(str(r["net"])) for r in rows), Decimal("204875.13"))
        self.assertEqual(sum(r["net"] > 0 for r in rows), 285)

    def test_daily_update_and_missing_snapshot(self):
        from types import SimpleNamespace
        with TemporaryDirectory() as tmp, patch.object(portal, "journal", return_value=Path(tmp)), patch.object(paper, "now", return_value=paper.dt.datetime(2026, 12, 23, 12, tzinfo=paper.IST)):
            org = SimpleNamespace(pk=8)
            folder = Path(tmp)
            (folder / "2026-12-22.json").write_text(json.dumps(dict(complete=True, trades=[])))
            (folder / "2026-12-23.started").touch()
            result = ledger.daily_history(org)
            self.assertIsNone(result["sessions"][0]["trade_count"])
            self.assertEqual(result["sessions"][0]["status"], "no_snapshot")
            self.assertEqual(result["sessions"][1]["trade_count"], 0)
            row = dict(ticker="TEST", entry_time="09:32", entry=100, stop=98, target=110, reason="pending", exit=100, net=0)
            file = folder / "2026-12-23.json"
            file.write_text(json.dumps(dict(complete=False, trades=[row])))
            result = ledger.daily_history(org)
            self.assertIsNone(result["trades"][0]["net"])
            self.assertIsNone(result["trades"][0]["exit"])
            row.update(reason="target", exit_time="10:00", exit=110, net=98)
            file.write_text(json.dumps(dict(complete=True, trades=[row])))
            result = ledger.daily_history(org)
            self.assertEqual(len(result["trades"]), 1)
            self.assertEqual(result["trades"][0]["exit_time"], "10:00")
            self.assertEqual(result["sessions"][0]["status"], "complete")
            self.assertEqual(result["sessions"][1]["date"], "2026-12-22")


@override_settings(OTP_USE_DJANGO_CACHE=True, CELERY_TASK_ALWAYS_EAGER=True)
class LedgerAccessTests(TestCase):
    def setUp(self):
        fixtures.ResearcherDirectoryAndWorkspaceTests.setUp(self)

    def get(self, kind, org=None, user=None):
        kwargs = {"HTTP_X_ORGANIZATION_ID": str(org.pk)} if org else {}
        req = APIRequestFactory().get("/api/v1/recommendations/v55-ledger/", {"kind": kind}, **kwargs)
        if user:
            force_authenticate(req, user)
        return ledger.V55Ledger.as_view()(req)

    def test_scoped_reads(self):
        self.assertIn(self.get("archive").status_code, (401, 403))
        self.assertEqual(self.get("archive", user=self.member_user).status_code, 200)
        with patch.object(ledger, "daily_history", return_value={"trades": []}) as reader:
            self.assertEqual(self.get("daily", self.org_alpha, self.member_user).status_code, 200)
            reader.assert_called_once_with(self.org_alpha)
            self.assertIn(self.get("daily", self.org_beta, self.member_user).status_code, (401, 403))
            self.assertEqual(reader.call_count, 1)
        with patch.object(ledger, "broker_fills", return_value={"fills": []}) as reader:
            self.assertEqual(self.get("broker", self.org_alpha, self.member_user).status_code, 200)
            reader.assert_called_once_with(self.member_user, self.org_alpha)
            self.assertIn(self.get("broker", self.org_beta, self.member_user).status_code, (401, 403))
            self.assertEqual(reader.call_count, 1)

    def test_forward_fills_are_private_and_persisted(self):
        from .models import PaperCall, PaperFill
        call = PaperCall.objects.create(organization=self.org_alpha, analyst=self.analyst_a,
            day=paper.dt.date(2026, 12, 22), symbol="SCI", entry_min=220, entry_max=223,
            stop=214, target=235, note="fixture")
        own = PaperFill.objects.create(call=call, user=self.member_user, wallet=20000,
            price=220.9, quantity=14, settlement={"exit_time":"12:00", "exit_price":"224.20", "net":"40.01"})
        PaperFill.objects.create(call=call, user=self.analyst_a, wallet=20000,
            price=221, quantity=12)
        payload = ledger.forward_fills(self.member_user, self.org_alpha)
        self.assertEqual(len(payload["trades"]), 1)
        self.assertEqual(payload["trades"][0]["shares"], own.quantity)
        self.assertEqual(payload["trades"][0]["exit_time"], "12:00")
        self.assertEqual(payload["trades"][0]["net"], "40.01")
        self.assertEqual(ledger.forward_fills(self.member_user, self.org_beta)["trades"], [])
