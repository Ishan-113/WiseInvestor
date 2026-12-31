import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase
from django.template.loader import get_template

from .v55 import paper, portal


class AnalystReviewQueueTests(SimpleTestCase):
    def setUp(self):
        self.clock = datetime(2026, 12, 21, 9, 32, 15, tzinfo=paper.IST)
        self.state = {
            "complete": False,
            "asof": self.clock.replace(second=0).isoformat(),
            "trades": [{
                "ticker": "DEMO",
                "entry_time": "09:31",
                "reason": "pending",
                "entry": 500,
                "stop": 490,
                "target": 540,
                "shares": 9,
                "evidence": {
                    "source": "kite_historical_candles",
                    "signal_at": self.clock.replace(second=0).isoformat(),
                    "observed_at": self.clock.replace(second=5).isoformat(),
                },
            }],
        }

    def queue(self, state=None, clock=None, running=True):
        return list(portal.review_queue(state or self.state, clock or self.clock, running))

    def test_current_broker_data_shows_read_only_estimate(self):
        row = self.queue()[0]
        self.assertTrue(row["previewable"])
        self.assertEqual(row["value"], Decimal("4500.00"))
        self.assertEqual(row["signal_time_ist"], "09:32")
        self.assertEqual(row["duplicate_count"], 0)

        html = get_template("organization/recommendations/v55_panel.html").render({"queue": [row]})
        self.assertIn("<dt>Signal time</dt><dd>09:32 IST</dd>", html)
        self.assertIn("<dt>Model entry limit</dt><dd>₹500.00</dd>", html)
        self.assertNotIn("<dt>Signal time</dt><dd>09:31", html)
        preview_html = get_template("organization/recommendations/v55_panel.html").render({
            "queue": [row], "preview_requested": True, "preview": row,
        })
        self.assertIn("HISTORICAL CANDLE · REVIEW ONLY", preview_html)
        self.assertNotIn("LIVE · REVIEW ONLY", preview_html)
        self.assertIn("not a confirmed fill", preview_html)

    def test_legacy_synthetic_and_invalid_observations_are_not_previewable(self):
        trade = self.state["trades"][0]
        evidence = trade["evidence"]
        for bad in (
            {},
            {**evidence, "source": "synthetic"},
            {**evidence, "observed_at": (self.clock + timedelta(seconds=1)).isoformat()},
            {**evidence, "observed_at": self.clock.replace(minute=31).isoformat()},
            {**evidence, "signal_at": self.clock.replace(day=20).isoformat()},
            {**evidence, "signal_at": self.clock.replace(minute=31).isoformat()},
        ):
            with self.subTest(evidence=bad):
                row = self.queue({**self.state, "trades": [{**trade, "evidence": bad}]})[0]
                self.assertFalse(row["previewable"])
                self.assertTrue(row["stale"])
        self.assertFalse(self.queue({**self.state, "sample": True})[0]["previewable"])
        self.assertFalse(self.queue(running=False)[0]["previewable"])

    def test_historical_signal_expires_at_ninety_seconds(self):
        signal_at = self.clock.replace(minute=31, second=0)
        observed = signal_at + timedelta(seconds=89)
        trade = {**self.state["trades"][0], "entry_time": "09:30", "evidence": {
            "source": "kite_historical_candles",
            "signal_at": signal_at.isoformat(),
            "observed_at": observed.isoformat(),
        }}
        state = {"asof": observed.isoformat(), "trades": [trade]}
        self.assertTrue(self.queue(state, clock=observed)[0]["previewable"])

        expired = signal_at + timedelta(seconds=90)
        state["asof"] = expired.isoformat()
        trade["evidence"] = {**trade["evidence"], "observed_at": expired.isoformat()}
        self.assertFalse(self.queue(state, clock=expired)[0]["previewable"])

    def test_terminal_interruption_keeps_only_sanitized_progress_without_lock(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "2026-12-21.progress").write_text(json.dumps({
                "message": "Checking opening candles: 7/19 (SYNTHETIC)",
            }), encoding="utf-8")
            (folder / "2026-12-21.error").write_text("TimeoutError", encoding="utf-8")
            failed, progress = portal.session_diagnostics(folder, self.clock.date(), {"complete": False}, False)
            self.assertTrue(failed)
            self.assertEqual(progress, {"stage": "Checking opening candles", "error_type": "TimeoutError"})
            html = get_template("organization/recommendations/v55_panel.html").render({
                "failed": failed, "scan_progress": progress, "queue": [],
            })
            self.assertIn("Last stage: Checking opening candles. Error type: TimeoutError.", html)
            self.assertNotIn("SYNTHETIC", html)

            completed, completed_progress = portal.session_diagnostics(
                folder, self.clock.date(), {"complete": True}, False,
            )
            self.assertFalse(completed)
            self.assertIsNone(completed_progress)
            completed_html = get_template("organization/recommendations/v55_panel.html").render({
                "failed": completed, "state": {"complete": True}, "queue": [],
            })
            self.assertIn("Session complete", completed_html)
            self.assertNotIn("Session interrupted", completed_html)

    def test_repeated_symbol_only_appears_once_and_blocks_preview(self):
        trade = self.state["trades"][0]
        rows = self.queue({**self.state, "trades": [trade, {**trade, "ticker": " demo "}, trade]})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["duplicate_count"], 2)
        self.assertFalse(rows[0]["previewable"])


    def test_replay_uses_latest_completed_journal_not_in_progress_or_future(self):
        today = date(2026, 12, 22)
        with TemporaryDirectory() as directory:
            journal = Path(directory)
            for day in ("2026-12-21", "2026-12-23"):
                (journal / (day + ".json")).write_text(
                    json.dumps({"complete": True, "trades": []}), encoding="utf-8"
                )
            replay, session_day = portal._completed_replay(journal, today, self.state)
            self.assertEqual(session_day, date(2026, 12, 21))
            self.assertFalse(replay["sample"])
            self.assertEqual(replay["ending_balance"], Decimal("20000.00"))
            (journal / "2026-12-21.json").write_text(
                json.dumps({"complete": False, "trades": []}), encoding="utf-8"
            )
            replay, session_day = portal._completed_replay(journal, today, self.state)
            self.assertIsNone(session_day)
            self.assertTrue(replay["sample"])
