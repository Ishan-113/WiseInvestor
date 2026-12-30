"""Offline checks for local V55 paper scheduling; real workers never start."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .v55 import paper, portal


@override_settings(DEBUG=True)
class LocalPaperSchedulerTests(SimpleTestCase):
    def test_manual_and_auto_share_a_durable_daily_start_claim(self):
        org, analyst = SimpleNamespace(pk=31), object()
        clock = datetime(2026, 12, 22, 9, 15, tzinfo=paper.IST)
        with TemporaryDirectory() as tmp, patch.object(portal, "journal", return_value=Path(tmp)), patch.object(
            paper, "now", return_value=clock,
        ), patch.object(portal, "read_local_kite_session", return_value=("key", "token")), patch.object(
            portal, "active_local_kite_session", return_value=("key", "token", org.pk),
        ), patch.object(portal.threading, "Thread") as thread:
            self.assertIsNone(portal.start_scan(org, analyst, automatic=True))
            (Path(tmp) / "2026-12-22.lock").unlink()  # The worker released its transient lock.
            self.assertIsNotNone(portal.start_scan(org, analyst))
            thread.assert_called_once()
            self.assertTrue((Path(tmp) / "2026-12-22.started").exists())

    def test_known_equity_holiday_never_starts_a_paper_worker(self):
        org, analyst = SimpleNamespace(pk=31), object()
        holiday = datetime(2026, 12, 25, 9, 15, tzinfo=paper.IST)
        with TemporaryDirectory() as tmp, patch.object(portal, "journal", return_value=Path(tmp)), patch.object(
            paper, "now", return_value=holiday,
        ), patch.object(portal, "read_local_kite_session", return_value=("key", "token")), patch.object(
            portal, "active_local_kite_session", return_value=("key", "token", org.pk),
        ), patch.object(portal.threading, "Thread") as thread:
            self.assertIsNotNone(portal.start_scan(org, analyst, automatic=True))
            self.assertIsNotNone(portal.start_scan(org, analyst))
            thread.assert_not_called()

    def test_auto_scan_needs_window_and_exact_scope(self):
        with patch.object(portal.OrganizationMembership.objects, "select_related") as members, patch.object(
            portal, "active_local_kite_session", return_value=("key", "token", 31),
        ), patch.object(portal, "start_scan") as start, patch.object(portal, "journal_root") as root:
            root.return_value = Path("test-only-missing-v55-folder")
            result = members.return_value.filter.return_value.order_by
            result.return_value = [
                SimpleNamespace(user=object(), organization=object()),
            ]
            mid = datetime(2026, 12, 22, 9, 15, tzinfo=paper.IST)
            with patch.object(paper, "now", return_value=mid), patch.object(portal, "user_has_any_perm", return_value=True):
                portal.auto_scan()
            start.assert_called_once()
            members.reset_mock()
            for clock in (mid.replace(hour=8), mid.replace(minute=30), mid.replace(day=26)):
                with patch.object(paper, "now", return_value=clock):
                    portal.auto_scan()
            with patch.object(paper, "now", return_value=mid), patch.object(
                portal, "active_local_kite_session", return_value=("key", "token", None),
            ):
                portal.auto_scan()
            members.assert_not_called()

    @override_settings(V55_AUTO_SCAN_ENABLED=True, KITE_LOCAL_QUOTE_SESSION_FILE="test-only")
    def test_scheduler_only_launches_in_local_serving_process(self):
        from .v55.scheduler import scheduler_allowed

        for args in (["test"], ["shell"], ["migrate"], ["runserver", "0.0.0.0:8000", "--noreload"]):
            self.assertFalse(scheduler_allowed(["manage.py", *args], {"RUN_MAIN": "true"}))
        args = ["manage.py", "runserver", "127.0.0.1:8000"]
        self.assertFalse(scheduler_allowed(args, {}))
        self.assertTrue(scheduler_allowed(args, {"RUN_MAIN": "true"}))
        self.assertTrue(scheduler_allowed([*args, "--noreload"], {}))
        with override_settings(DEBUG=False):
            self.assertFalse(scheduler_allowed([*args, "--noreload"], {}))

    @override_settings(V55_NSE_EXTRA_HOLIDAYS=["2026-12-22"], V55_NSE_CALENDAR_YEARS=["2028"])
    def test_calendar_accepts_local_extra_closures_and_explicit_future_years(self):
        from .v55.scheduler import trading_day

        self.assertFalse(trading_day(datetime(2026, 12, 22).date(), automatic=True))
        self.assertTrue(trading_day(datetime(2027, 1, 4).date(), automatic=True))
        self.assertFalse(trading_day(datetime(2027, 1, 26).date(), automatic=True))
        self.assertFalse(trading_day(datetime(2027, 10, 29).date(), automatic=True))
        self.assertFalse(trading_day(datetime(2029, 1, 2).date(), automatic=True))
        self.assertTrue(trading_day(datetime(2027, 1, 4).date()))
        self.assertTrue(trading_day(datetime(2028, 1, 4).date(), automatic=True))

    def test_scoped_worker_market_data_cannot_fall_back_to_shared_session(self):
        from apps.marketdata import local_kite_quotes

        with patch.object(local_kite_quotes, "active_local_kite_session", return_value=("key", "token", None)), patch.object(
            local_kite_quotes, "read_local_kite_session",
        ) as fallback:
            with self.assertRaisesRegex(ValueError, "Kite session unavailable"):
                paper.connect(31, require_scoped=True)
            fallback.assert_not_called()
