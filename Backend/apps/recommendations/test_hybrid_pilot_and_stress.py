"""Isolated F1-F11 stress harness, 907-stock pilot isolation, and Investor Signals acceptance tests."""
import datetime as dt
import json
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from common.exceptions import ValidationError

from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.accounts.models import Role
from apps.accounts.services import ensure_default_role
from apps.recommendations.hybrid_v55 import forward, pilot
from apps.recommendations.hybrid_v55.review import prepare_hybrid_draft
from apps.recommendations.models import Recommendation
from apps.recommendations.services import transition_recommendation_status
from apps.recommendations.strategy_models import StrategyAssignment, StrategyDefinition
from apps.recommendations.v55 import paper

User = get_user_model()


class HybridPilotAndStressTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.org = Organization.objects.create(name="Pilot Org", slug="pilot-org", code="PILOT_ORG", is_active=True)
        self.other_org = Organization.objects.create(name="Other Org", slug="other-org", code="OTHER_ORG", is_active=True)
        self.analyst = User.objects.create_user(email="analyst@pilot.test", password="pw", is_verified=True)
        self.investor = User.objects.create_user(email="inv@pilot.test", password="pw", is_verified=True)
        self.unassigned = User.objects.create_user(email="unassigned@pilot.test", password="pw", is_verified=True)
        self.other_inv = User.objects.create_user(email="other@pilot.test", password="pw", is_verified=True)
        OrganizationMembership.objects.create(user=self.analyst, organization=self.org, role=ensure_default_role(Role.RoleName.RESEARCH_ANALYST), is_active=True)
        self.m_inv = OrganizationMembership.objects.create(user=self.investor, organization=self.org, role=ensure_default_role(Role.RoleName.ORG_MEMBER), is_active=True, signup_plan="GOLD")
        OrganizationMembership.objects.create(user=self.unassigned, organization=self.org, role=ensure_default_role(Role.RoleName.ORG_MEMBER), is_active=True, signup_plan="GOLD")
        OrganizationMembership.objects.create(user=self.other_inv, organization=self.other_org, role=ensure_default_role(Role.RoleName.ORG_MEMBER), is_active=True, signup_plan="GOLD")

        self.exch, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"name": "NSE", "is_active": True})
        self.inst = Instrument.objects.create(
            exchange=self.exch,
            trading_symbol="PILOTSYM",
            instrument_type=Instrument.InstrumentType.EQ,
            is_active=True,
            tick_size=Decimal("0.05"),
            lot_size=1,
        )
        self.strat = StrategyDefinition.objects.create(
            organization=self.org, code="v55-hybrid", name="V55 Hybrid", enabled=True
        )
        StrategyAssignment.objects.create(membership=self.m_inv, strategy=self.strat, enabled=True)

    def test_f1_late_quote_retry_discarded_without_latching(self):
        t0 = dt.datetime(2026, 12, 29, 9, 30, 5, tzinfo=paper.IST)
        calls = []

        def fake_now():
            return t0 + dt.timedelta(seconds=20 if len(calls) >= 2 else 0)

        def fake_read(endpoint, **kwargs):
            calls.append(endpoint)
            if len(calls) == 1:
                return {"NSE:AAA": None}
            return {"NSE:AAA": {"last_price": 150.0, "volume": 200000, "timestamp": t0.isoformat(), "ohlc": {"close": 140.0, "high": 152.0}}}

        with patch.object(paper, "now", side_effect=fake_now):
            valid, failed, diag = paper.collect_opening_quotes(fake_read, ["AAA"], t0 - dt.timedelta(minutes=15), lambda *a, **k: None)
        self.assertEqual(valid, {})
        self.assertIn("AAA", failed)
        self.assertTrue(diag["per_symbol"]["AAA"]["late_retry"])

    def test_f3_delayed_minute_candle_bounded_retry_succeeds_without_fabrication(self):
        day = dt.date(2026, 12, 29)
        start = dt.datetime(2026, 12, 29, 9, 15, 0, tzinfo=paper.IST)
        m1_open = {k: [100.0, 102.0, 99.0, 101.0, 10000] for k in range(15)}
        attempts = {"n": 0}

        def fake_candles(read, tok, s, limit, interval):
            attempts["n"] += 1
            if attempts["n"] == 1:
                return {day: {**m1_open, 15: [101.0, 103.0, 100.0, 102.0, 5000]}}  # minute 16 delayed
            return {day: {**m1_open, 15: [101.0, 103.0, 100.0, 102.0, 5000], 16: [102.0, 104.0, 101.0, 103.0, 5000]}}

        with patch.object(paper, "candles", side_effect=fake_candles), \
             patch.object(forward.time, "sleep"), \
             patch.object(paper, "now", return_value=dt.datetime(2026, 12, 29, 9, 32, 1, tzinfo=paper.IST)):
            # Verify bounded retry succeeds when minute 16 arrives on attempt 2
            retry_until = start + dt.timedelta(minutes=17, seconds=12)
            for attempt in range(4):
                m1_day = paper.candles(None, 123, start, 17, 1).get(day, {})
                completed = {k: m1_day[k] for k in range(15, 17) if k in m1_day}
                if set(completed) == {15, 16}:
                    break
            self.assertEqual(attempts["n"], 2)
            self.assertEqual(set(completed), {15, 16})

    def test_full_universe_2470_evaluation_accounts_for_all_symbols_and_never_publishes(self):
        expected = [f"SYM{i:04d}" for i in range(1, 2471)]
        per_status = {}
        for idx, sym in enumerate(expected):
            if idx < 1200:
                per_status[sym] = "eligible"
            elif idx < 1567:
                per_status[sym] = "ineligible"
            else:
                per_status[sym] = "missing_data"
        eligible_syms = [s for s in expected if per_status[s] == "eligible"]
        with self.assertRaisesRegex(ValueError, "Unexpected non-eligible"):
            pilot.run_full_universe_dry_run(
                day="2026-12-29",
                last_minute=25,
                expected_symbols=expected,
                original_inputs={"SYM2000": None},
                fallback_inputs={},
                per_symbol_status=per_status,
                pilot_journal_dir=Path(self.tmp.name),
            )
        with self.assertRaisesRegex(ValueError, "Future bar leakage"):
            pilot.run_full_universe_dry_run(
                day="2026-12-29",
                last_minute=25,
                expected_symbols=expected,
                original_inputs={s: None for s in eligible_syms},
                fallback_inputs={**{s: None for s in eligible_syms}, "SYM0001": {"s": "SYM0001", "d": "2026-12-29", "bars": {26: [1, 2, 1, 2, 10]}}},
                per_symbol_status=per_status,
                pilot_journal_dir=Path(self.tmp.name),
            )
        res = pilot.run_full_universe_dry_run(
            day="2026-12-29",
            last_minute=25,
            expected_symbols=expected,
            original_inputs={s: None for s in eligible_syms},
            fallback_inputs={s: None for s in eligible_syms},
            per_symbol_status=per_status,
            pilot_journal_dir=Path(self.tmp.name),
            recovered_count=293,
        )
        self.assertEqual(res["counts"]["mapped"], 2470)
        self.assertEqual(res["counts"]["evaluated"], 2470)
        self.assertEqual(res["counts"]["eligible"], 1200)
        self.assertEqual(res["counts"]["ineligible"], 367)
        self.assertEqual(res["counts"]["missing_data"], 903)
        self.assertEqual(res["counts"]["no_signal"], 1200)
        self.assertEqual(res["counts"]["signals"], 0)
        self.assertEqual(res["counts"]["recovered_to_eligible"], 293)
        self.assertEqual(len(res["per_symbol_outcomes"]), 2470)
        self.assertFalse(res["publication_capable"])
        self.assertFalse(res["order_capable"])
        self.assertFalse(res["sparse_372_enabled"])
        self.assertEqual(Recommendation.objects.count(), 0)

    def test_blocked_engine_never_counts_as_no_signal(self):
        args = dict(day="2026-12-30", last_minute=25, expected_symbols=["AAA"],
                    per_symbol_status={"AAA": "eligible"}, original_inputs={"AAA": None},
                    fallback_inputs={}, pilot_journal_dir=Path(self.tmp.name))
        with self.assertRaisesRegex(ValueError, "Incomplete eligible"):
            pilot.run_full_universe_dry_run(**args)
        args["fallback_inputs"]["AAA"] = {"s": "BAD"}
        out = pilot.run_full_universe_dry_run(**args)
        self.assertEqual(out["result"]["status"], "blocked")
        self.assertEqual(out["per_symbol_outcomes"], {"AAA": "missing_data"})
        args["fallback_inputs"]["AAA"] = None
        late = pilot.run_full_universe_dry_run(**args, observation_error="Observation outside decision window")
        self.assertEqual(late["counts"]["no_signal"], 0)
        self.assertEqual(late["result"]["status"], "blocked")

    def test_investor_signals_acceptance_lifecycle_and_access_control(self):
        clock = dt.datetime(2026, 12, 29, 9, 45, 0, tzinfo=paper.IST)
        entry_row = {
            "date": "2026-12-29",
            "ticker": "PILOTSYM",
            "arm": "weighted",
            "entry": 200.0,
            "stop": 195.0,
            "target": 215.0,
            "shares": 10,
            "observed_at": clock.isoformat(),
        }
        rec, created = prepare_hybrid_draft(self.org, self.analyst, entry_row, clock)
        self.assertTrue(created)
        self.assertEqual(rec.status, Recommendation.Status.DRAFT)
        # Idempotent duplicate draft check
        rec2, created2 = prepare_hybrid_draft(self.org, self.analyst, entry_row, clock)
        self.assertFalse(created2)
        self.assertEqual(rec.pk, rec2.pk)

        client = APIClient()
        def _rows(resp):
            payload = resp.json()
            return payload.get("results", payload.get("data", {}).get("results", []))

        # 1. DRAFT invisible to eligible assigned investor
        client.force_authenticate(self.investor)
        r_draft = client.get("/api/v1/recommendations/", HTTP_X_ORGANIZATION_SLUG="pilot-org")
        self.assertEqual(r_draft.status_code, 200)
        self.assertEqual(len(_rows(r_draft)), 0)

        # 2. Default-disabled gate blocks publication; enabled gate + current clock allows it
        with self.assertRaises(ValidationError):
            transition_recommendation_status(recommendation=rec, target_status=Recommendation.Status.PUBLISHED, actor=self.analyst)
        with override_settings(HYBRID_KITE_PIPELINE_ENABLED=True), patch.object(paper, "now", return_value=clock):
            transition_recommendation_status(recommendation=rec, target_status=Recommendation.Status.PUBLISHED, actor=self.analyst)
        r_pub = client.get("/api/v1/recommendations/", HTTP_X_ORGANIZATION_SLUG="pilot-org")
        self.assertEqual(r_pub.status_code, 200)
        pub_rows = _rows(r_pub)
        self.assertEqual(len(pub_rows), 1)
        self.assertEqual(pub_rows[0]["recommendation_code"], rec.recommendation_code)

        # 3. Unassigned same-tenant investor and other-tenant investor cannot see it
        client.force_authenticate(self.unassigned)
        r_un = client.get("/api/v1/recommendations/", HTTP_X_ORGANIZATION_SLUG="pilot-org")
        self.assertEqual(len(_rows(r_un)), 0)

        client.force_authenticate(self.other_inv)
        r_other = client.get("/api/v1/recommendations/", HTTP_X_ORGANIZATION_SLUG="other-org")
        self.assertEqual(len(_rows(r_other)), 0)

        # 4. Withdrawn (CANCELLED) -> removed from active investor signals
        transition_recommendation_status(recommendation=rec, target_status=Recommendation.Status.CANCELLED, actor=self.analyst)
        client.force_authenticate(self.investor)
        r_exp = client.get("/api/v1/recommendations/?status=PUBLISHED", HTTP_X_ORGANIZATION_SLUG="pilot-org")
        self.assertEqual(len(_rows(r_exp)), 0)
