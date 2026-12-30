"""P0/P1 operational reliability regressions and end-to-end Long + Hybrid acceptance tests."""
import datetime as dt
import json
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import Role
from apps.accounts.services import ensure_default_role
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.hybrid_v55.review import prepare_hybrid_draft
from apps.recommendations.hybrid_v55.sessions import historical_sessions
from apps.recommendations.models import Recommendation
from apps.recommendations.services import transition_recommendation_status
from apps.recommendations.shared_market_data import MarketDataHub, SharedRateLimiter
from apps.recommendations.strategy_models import StrategyAssignment, StrategyDefinition
from apps.recommendations.v55 import paper

User = get_user_model()


class OperationalP0P1Tests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_p0_1_ntfs_atomic_replace_retries_permission_error(self):
        root = Path(self.tmp.name)
        tmp = root / "2026-12-29.tmp"
        target = root / "2026-12-29.json"
        tmp.write_text('{"ok": true}', encoding="utf8")
        calls = {"n": 0}
        real_replace = Path.replace

        def flaky_replace(self_path, dst):
            calls["n"] += 1
            if calls["n"] < 3:
                raise PermissionError(5, "Access is denied")
            return real_replace(self_path, dst)

        with patch.object(Path, "replace", flaky_replace), patch.object(paper.time, "sleep"):
            paper._atomic_replace(tmp, target)
        self.assertEqual(calls["n"], 3)
        self.assertEqual(json.loads(target.read_text(encoding="utf8")), {"ok": True})

    def test_p0_4_incomplete_prior_day_journal_preserves_file_and_recovers(self):
        folder = Path(self.tmp.name)
        (folder / "2026-12-26.json").write_text(json.dumps({"complete": True, "balance": 104500.5}))
        (folder / "2026-12-29.json").write_text(json.dumps({"complete": False, "balance": None}))
        bal = paper.prior_session_balance(folder, dt.date(2026, 12, 30))
        self.assertEqual(bal, 104500.5)
        self.assertTrue((folder / "2026-12-29.json").exists())

    def test_p1_1_http_429_and_timeout_bounded_retry_and_401_fail_fast(self):
        hub = MarketDataHub(SharedRateLimiter())
        t0 = dt.datetime(2026, 12, 30, 9, 30, 5, tzinfo=paper.IST)
        attempts = {"n": 0}

        class Resp:
            def __init__(self, code, content=b"", data=None):
                self.status_code = code
                self.content = content
                self._data = data or {}

            def json(self):
                return {"status": "success", "data": self._data}

        def fake_get(url, **kwargs):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise requests.Timeout("read timed out")
            if attempts["n"] == 2:
                return Resp(429)
            return Resp(200, content=b"tradingsymbol,instrument_token,segment,instrument_type\nAAA,1,NSE,EQ\n")

        with patch("apps.marketdata.local_kite_quotes.active_local_kite_session", return_value=("k", "t", 8)), \
             patch("apps.recommendations.v55.paper.requests.get", side_effect=fake_get), \
             patch("apps.recommendations.v55.paper.now", return_value=t0), \
             patch.object(paper.time, "sleep"):
            r = paper.connect(8, require_scoped=True, hub=hub)
            txt = r("instruments/NSE")
        self.assertIn("AAA,1", txt)
        self.assertEqual(attempts["n"], 3)

        # 401 must fail immediately without retry
        auth_attempts = {"n": 0}
        def fake_401(url, **kwargs):
            auth_attempts["n"] += 1
            return Resp(401)
        hub2 = MarketDataHub(SharedRateLimiter())
        with patch("apps.marketdata.local_kite_quotes.active_local_kite_session", return_value=("k", "t2", 8)), \
             patch("apps.recommendations.v55.paper.requests.get", side_effect=fake_401), \
             patch("apps.recommendations.v55.paper.now", return_value=t0):
            r2 = paper.connect(8, require_scoped=True, hub=hub2)
            with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
                r2("instruments/NSE")
        self.assertEqual(auth_attempts["n"], 1)

    def test_dec30_session_calendar_includes_dec29(self):
        sessions = historical_sessions(dt.date(2026, 12, 30))
        self.assertIn(dt.date(2026, 12, 29), sessions)

    def test_e2e_long_and_hybrid_signals_isolation_and_review(self):
        org = Organization.objects.create(name="E2E Org", slug="e2e-org", code="E2E_ORG", is_active=True)
        other = Organization.objects.create(name="Other E2E", slug="other-e2e", code="OTHER_E2E", is_active=True)
        analyst = User.objects.create_user(email="a@e2e.test", password="pw", is_verified=True)
        inv = User.objects.create_user(email="i@e2e.test", password="pw", is_verified=True)
        other_inv = User.objects.create_user(email="o@e2e.test", password="pw", is_verified=True)
        OrganizationMembership.objects.create(user=analyst, organization=org, role=ensure_default_role(Role.RoleName.RESEARCH_ANALYST), is_active=True)
        m_inv = OrganizationMembership.objects.create(user=inv, organization=org, role=ensure_default_role(Role.RoleName.ORG_MEMBER), is_active=True, signup_plan="GOLD")
        OrganizationMembership.objects.create(user=other_inv, organization=other, role=ensure_default_role(Role.RoleName.ORG_MEMBER), is_active=True, signup_plan="GOLD")
        exch, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"name": "NSE", "is_active": True})
        inst = Instrument.objects.create(exchange=exch, trading_symbol="E2ESYM", instrument_type=Instrument.InstrumentType.EQ, is_active=True, tick_size=Decimal("0.05"), lot_size=1)
        strat = StrategyDefinition.objects.create(organization=org, code="v55-hybrid", name="V55 Hybrid", enabled=True)
        StrategyAssignment.objects.create(membership=m_inv, strategy=strat, enabled=True)

        clock = dt.datetime(2026, 12, 30, 9, 45, 0, tzinfo=paper.IST)
        rec, created = prepare_hybrid_draft(org, analyst, {
            "date": "2026-12-30", "ticker": "E2ESYM", "arm": "weighted",
            "entry": 250.0, "stop": 244.0, "target": 268.0, "shares": 10, "observed_at": clock.isoformat(),
        }, clock)
        self.assertTrue(created)
        client = APIClient()
        client.force_authenticate(inv)
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=clock):
            r_draft = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="e2e-org")
        self.assertEqual(r_draft.json()["data"]["signals"], [])

        with self.settings(HYBRID_KITE_PIPELINE_ENABLED=True), patch.object(paper, "now", return_value=clock):
            transition_recommendation_status(recommendation=rec, target_status=Recommendation.Status.PUBLISHED, actor=analyst)
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=clock):
            r_pub = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="e2e-org")
        self.assertEqual(len(r_pub.json()["data"]["signals"]), 1)
        self.assertEqual(r_pub.json()["data"]["signals"][0]["strategy"], "v55-hybrid")

        client.force_authenticate(other_inv)
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=clock):
            r_other = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="other-e2e")
        self.assertEqual(r_other.json()["data"]["signals"], [])
