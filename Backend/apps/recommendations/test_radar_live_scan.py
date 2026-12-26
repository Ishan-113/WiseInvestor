"""Live scan controls use scoped market observations, never paper or broker orders."""
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from django.test import SimpleTestCase, override_settings
from .options_radar import live_scan as scan
from .options_radar.engine import IST

CLOCK = datetime(2026, 12, 28, 10, 0, tzinfo=IST)
ORG = SimpleNamespace(pk=123, slug="fixture")
USER = SimpleNamespace(pk=456)
SCOPE = ("synthetic-key", "synthetic-token", ORG.pk)


@override_settings(DEBUG=True, RADAR_APPROVED_LIVE_ORGANIZATIONS=[])
class LiveScannerTests(SimpleTestCase):
    def test_closed_market_and_foreign_session_no_thread(self):
        with patch.object(scan, "_analyst_kite_membership", return_value=True), patch.object(scan.reader, "now", return_value=CLOCK), patch.object(scan, "trading_day", return_value=False), patch.object(scan.threading, "Thread") as thread:
            self.assertIn("closed", scan.start(ORG, USER))
            thread.assert_not_called()
        with patch.object(scan, "_analyst_kite_membership", return_value=True), patch.object(scan.reader, "now", return_value=CLOCK), patch.object(scan, "active_local_kite_session", return_value=("a", "b", 999)), patch.object(scan.threading, "Thread") as thread:
            self.assertIn("Connect", scan.start(ORG, USER))
            thread.assert_not_called()

    def test_real_observation_no_private_customer_publication(self):
        with TemporaryDirectory() as tmp, patch.object(scan, "root", return_value=Path(tmp)), patch.object(scan.reader, "now", return_value=CLOCK), patch.object(scan, "_analyst_kite_membership", return_value=True), patch.object(scan, "active_local_kite_session", return_value=SCOPE), patch.object(scan, "blocked_scopes", return_value=[]), patch.object(scan.threading, "Thread") as thread:
            self.assertIsNone(scan.start(ORG, USER))
            self.assertIn("retained", scan.start(ORG, USER))
            thread.assert_called_once()
            p = scan.path(ORG.pk, CLOCK.date())
            clock = CLOCK
            def wait(_):
                nonlocal clock
                clock = CLOCK.replace(hour=14, minute=30)
            with patch.object(scan.reader, "now", side_effect=lambda:clock), patch.object(scan.reader, "Data") as reader, patch.object(scan, "analyze", return_value={"reason":"Observed","view":"neutral"}), patch.object(scan.StrategyDefinition.objects, "filter") as definitions, patch.object(scan, "record_live_scan") as record, patch.object(scan.threading, "Event") as event:
                definitions.return_value.first.return_value = object()
                event.return_value.wait.side_effect = wait
                reader.return_value.snapshot.return_value = ({"observed_at": CLOCK.isoformat()}, {"partial_chain":False})
                scan.worker(ORG, USER, p, SCOPE)
                record.assert_not_called()
                result = scan.read_state(ORG.pk, CLOCK.date())
                self.assertEqual(result["scans"], 1)
                self.assertEqual(result["status"], "stopped")
                self.assertEqual(result["candidates"], 0)
                self.assertFalse(p.with_suffix(".lock").exists())
            # Restart on the same verified day retains counters without duplicating workers.
            self.assertIsNone(scan.start(ORG, USER))
            self.assertEqual(scan.read_state(ORG.pk, CLOCK.date())["scans"], 1)
            self.assertEqual(thread.call_count, 2)
