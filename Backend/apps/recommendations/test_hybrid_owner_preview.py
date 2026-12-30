"""Tests for default-off, allowlisted Hybrid owner-test preview."""
import datetime as dt
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import ensure_default_role
from apps.executions.models import TradeExecution
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.hybrid_v55 import forward
from apps.recommendations.models import Recommendation, StrategyAssignment, StrategyDefinition
from apps.recommendations.v55 import paper


@override_settings(DEBUG=True)
class HybridOwnerPreviewTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="OrgAlpha", slug="org-alpha", code="ORGALPHA")
        self.other_org = Organization.objects.create(name="OrgBeta", slug="org-beta", code="ORGBETA")
        self.owner = User.objects.create_user(email="owner@alpha.test", password="Password@123", is_verified=True)
        self.peer = User.objects.create_user(email="peer@alpha.test", password="Password@123", is_verified=True)
        self.other_user = User.objects.create_user(email="other@beta.test", password="Password@123", is_verified=True)
        inv_role = ensure_default_role(Role.RoleName.ORG_MEMBER)
        m_owner = OrganizationMembership.objects.create(organization=self.org, user=self.owner, role=inv_role, is_active=True, signup_plan="GOLD")
        m_peer = OrganizationMembership.objects.create(organization=self.org, user=self.peer, role=inv_role, is_active=True, signup_plan="GOLD")
        m_other = OrganizationMembership.objects.create(organization=self.other_org, user=self.other_user, role=inv_role, is_active=True, signup_plan="GOLD")
        strat_alpha = StrategyDefinition.objects.create(organization=self.org, code="v55-hybrid", name="V55 Hybrid", version="1.0", enabled=True)
        strat_beta = StrategyDefinition.objects.create(organization=self.other_org, code="v55-hybrid", name="V55 Hybrid", version="1.0", enabled=True)
        StrategyAssignment.objects.create(membership=m_owner, strategy=strat_alpha, enabled=True)
        StrategyAssignment.objects.create(membership=m_peer, strategy=strat_alpha, enabled=True)
        StrategyAssignment.objects.create(membership=m_other, strategy=strat_beta, enabled=True)

        self.clock = dt.datetime(2026, 12, 30, 9, 41, 10, tzinfo=paper.IST)
        self.state = {
            "day": "2026-12-30",
            "organization": self.org.pk,
            "status": "running",
            "entries": [
                {
                    "ticker": "GENUINEHYB", "arm": "pivot recovery", "date": "2026-12-30", "minute": 25,
                    "kind": "theoretical paper entry", "entry": 210.0, "stop": 205.0,
                    "target": 225.0, "shares": 20, "observed_at": (self.clock - dt.timedelta(seconds=10)).isoformat(),
                },
                {
                    "ticker": "BASELONG", "arm": "baseline", "date": "2026-12-30", "minute": 25,
                    "kind": "theoretical paper entry", "entry": 110.0, "stop": 107.0,
                    "target": 118.0, "shares": 10, "observed_at": (self.clock - dt.timedelta(seconds=10)).isoformat(),
                },
            ],
        }

    def test_preview_disabled_by_default_even_for_allowlisted_owner(self):
        client = APIClient()
        client.force_authenticate(self.owner)
        with patch.object(forward, "read_state", return_value=self.state), \
             patch("django.utils.timezone.now", return_value=self.clock):
            resp = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="org-alpha")
        self.assertEqual(resp.status_code, 200)
        hyb = [s for s in resp.json()["data"]["signals"] if s["strategy"] == "v55-hybrid"]
        self.assertEqual(hyb, [])

    def test_allowlisted_owner_only_sees_timely_non_baseline_preview_without_public_drafts_or_orders(self):
        allow = [f"{self.org.pk}:{self.owner.email}"]
        with override_settings(HYBRID_OWNER_PREVIEW_ENABLED=True, HYBRID_OWNER_PREVIEW_ALLOWLIST=allow):
            client = APIClient()
            with patch.object(forward, "read_state", return_value=self.state), \
                 patch("django.utils.timezone.now", return_value=self.clock):
                client.force_authenticate(self.owner)
                r_owner = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="org-alpha")
                client.force_authenticate(self.peer)
                r_peer = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="org-alpha")
                client.force_authenticate(self.other_user)
                r_other = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="org-beta")

            owner_hyb = [s for s in r_owner.json()["data"]["signals"] if s["strategy"] == "v55-hybrid"]
            self.assertEqual(len(owner_hyb), 1)
            self.assertEqual(owner_hyb[0]["symbol"], "GENUINEHYB")
            self.assertTrue(owner_hyb[0]["is_private_preview"])
            self.assertFalse(owner_hyb[0]["execution_enabled"])
            self.assertEqual([s for s in r_peer.json()["data"]["signals"] if s["strategy"] == "v55-hybrid"], [])
            self.assertEqual([s for s in r_other.json()["data"]["signals"] if s["strategy"] == "v55-hybrid"], [])
            self.assertEqual(Recommendation.objects.count(), 0)
            self.assertEqual(TradeExecution.objects.count(), 0)

            # Stale (>90s) must be hidden
            with patch.object(forward, "read_state", return_value=self.state), \
                 patch("django.utils.timezone.now", return_value=self.clock + dt.timedelta(seconds=95)):
                client.force_authenticate(self.owner)
                r_stale = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="org-alpha")
            self.assertEqual([s for s in r_stale.json()["data"]["signals"] if s["strategy"] == "v55-hybrid"], [])

    def test_owner_preview_isolates_stale_symbols_and_labels_incomplete_coverage(self):
        from apps.recommendations.shared_market_data import MarketDataHub, SharedRateLimiter, session_fingerprint
        from apps.recommendations.hybrid_v55 import features

        open_dt = dt.datetime(2026, 12, 30, 9, 15, tzinfo=paper.IST)
        stamp = open_dt + dt.timedelta(minutes=15, seconds=5)
        hub = MarketDataHub(SharedRateLimiter())
        fp = session_fingerprint("key", "token")
        universe_syms = ["FRESH1", "STALE1"] + [f"S{i}" for i in range(998)]
        quotes = {
            s: {"last_price": 100.0, "volume": 50000, "timestamp": stamp.isoformat(), "ohlc": {"close": 100.0, "high": 101.0}}
            for s in universe_syms if s != "STALE1"
        }
        quotes["FRESH1"] = {"last_price": 108.0, "volume": 200000, "timestamp": stamp.isoformat(), "ohlc": {"close": 100.0, "high": 108.0}}
        gaps = {"STALE1": "Quote older than 90 seconds"}
        hub.publish_opening_snapshot(
            org_id=self.org.pk, session_fp=fp, day=open_dt.date(),
            quotes=quotes, gaps=gaps, diagnostics={"recovered_count": 0}, attempted=len(universe_syms),
        )
        nse_rows = "tradingsymbol,instrument_token,segment,instrument_type\n" + "\n".join(
            f"{s},{idx + 1},NSE,EQ" for idx, s in enumerate(universe_syms)
        )
        listing_dates = {s: dt.date(2020, 1, 1) for s in universe_syms}
        universe = {"nse_eq_count": len(universe_syms), "mapped": {s: idx + 1 for idx, s in enumerate(universe_syms)},
                    "missing_from_kite": [], "listing_dates": listing_dates}

        def read(which, **params):
            if which == "instruments/NSE":
                return nse_rows
            if which == "instruments/historical/1/5minute":
                return {"candles": [[(open_dt + dt.timedelta(minutes=5 * k)).isoformat(), 100, 102, 99, 101, 50000] for k in range(3)]}
            if which == "instruments/historical/1/minute":
                return {"candles": [[(open_dt + dt.timedelta(minutes=k)).isoformat(), 100, 102, 99, 101, 5000] for k in range(16)]}
            raise AssertionError(f"Unexpected call: {which}")

        read._shared_hub = hub
        read._shared_session_fp = fp

        # 1) Production / default mode still blocks on any stale quote gap
        with override_settings(HYBRID_OWNER_PREVIEW_ENABLED=False, HYBRID_KITE_PIPELINE_ENABLED=False):
            with patch.object(paper, "now", return_value=stamp):
                with self.assertRaisesMessage(forward.Blocked, "Missing or stale quotes in original universe"):
                    list(forward._opening_observations(
                        self.org.pk, open_dt, lambda *a, **k: None, lambda: None, lambda: None,
                        read, read, universe["mapped"], sorted(universe["mapped"]), universe,
                        lambda: False, lambda: None, None,
                    ))

        # 2) Owner-preview mode evaluates fresh symbols independently and accounts for STALE1
        recorded = {}
        def progress(reason, **counts):
            recorded.update(counts)

        after_open = open_dt + dt.timedelta(minutes=16, seconds=5)
        now_calls = iter([stamp, stamp, stamp, stamp, after_open])
        def fake_now():
            return next(now_calls, after_open)

        with override_settings(
            HYBRID_OWNER_PREVIEW_ENABLED=True,
            HYBRID_KITE_PIPELINE_ENABLED=False,
            HYBRID_TRADE_REVIEW_ENABLED=False,
        ):
            with patch.object(paper, "now", side_effect=fake_now), \
                 patch.object(features, "cache_checker", return_value=lambda s: False), \
                 patch.object(features, "update_strict_eligible_manifest"), \
                 patch.object(features, "validate_and_recover_symbol", return_value=(False, "missing_data", None, False)):
                obs_gen = forward._opening_observations(
                    self.org.pk, open_dt, progress, lambda: None, lambda: None,
                    read, read, universe["mapped"], sorted(universe["mapped"]), universe,
                    lambda: False, lambda: None, None,
                )
                first_obs = next(obs_gen)
        self.assertEqual(first_obs["last"], 15)

        self.assertEqual(recorded.get("fresh_quotes"), 999)
        self.assertEqual(recorded.get("quote_gaps"), 1)
        self.assertTrue(recorded.get("incomplete_coverage"))
        self.assertGreaterEqual(recorded.get("missing_or_stale", 0), 1)
        self.assertIn("not a verified full-universe portfolio result", recorded.get("coverage_note", ""))
        self.assertEqual(Recommendation.objects.count(), 0)
        self.assertEqual(TradeExecution.objects.count(), 0)

        # 3) Owner preview API surfaces incomplete_coverage label to allowlisted owner only
        allow = [f"{self.org.pk}:{self.owner.email}"]
        incomplete_state = dict(
            self.state,
            incomplete_coverage=True,
            coverage_note="Incomplete universe coverage: 1 missing or stale symbol(s) excluded; not a verified full-universe portfolio result.",
        )
        with override_settings(HYBRID_OWNER_PREVIEW_ENABLED=True, HYBRID_OWNER_PREVIEW_ALLOWLIST=allow):
            client = APIClient()
            with patch.object(forward, "read_state", return_value=incomplete_state), \
                 patch("django.utils.timezone.now", return_value=self.clock):
                client.force_authenticate(self.owner)
                r_owner = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="org-alpha")
                client.force_authenticate(self.other_user)
                r_other = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_SLUG="org-beta")
            hyb = [s for s in r_owner.json()["data"]["signals"] if s["strategy"] == "v55-hybrid"]
            self.assertEqual(len(hyb), 1)
            self.assertTrue(hyb[0]["incomplete_coverage"])
            self.assertIn("Incomplete universe coverage", hyb[0]["coverage_note"])
            self.assertEqual([s for s in r_other.json()["data"]["signals"] if s["strategy"] == "v55-hybrid"], [])

    def test_preview_rejects_non_live_rows_parity_failures_and_malformed_terms(self):
        from apps.recommendations.hybrid_v55.owner_preview import get_owner_preview_signals
        allow = [f"{self.org.pk}:{self.owner.email}"]
        base = self.state["entries"][0]
        cases = [
            {"kind": "diagnostic replay"},
            {"kind": "missed late observation"},
            {"date": "2026-12-29"},
            {"minute": 15},
            {"minute": 27},
            {"entry": -1},
            {"stop": 230},
            {"target": float("nan")},
            {"entry": 10**400},
            {"arm": []},
            {"shares": True},
            {"shares": 0},
            {"ticker": ""},
        ]
        with override_settings(HYBRID_OWNER_PREVIEW_ENABLED=True, HYBRID_OWNER_PREVIEW_ALLOWLIST=allow):
            for change in cases:
                with self.subTest(change=change), patch.object(forward, "read_state", return_value=dict(self.state, entries=[dict(base, **change)])):
                    self.assertEqual(get_owner_preview_signals(self.owner,self.org,self.clock.date(),self.clock), [])
            for changes in ({"organization": self.other_org.pk}, {"status": "stopped"}, {"publication_errors": None}, {"publication_errors": [{"ticker": base["ticker"], "reason": "Official candle parity not verified", "at": base["observed_at"]}]}):
                with self.subTest(state_change=changes), patch.object(forward, "read_state", return_value=dict(self.state, **changes)):
                    self.assertEqual(get_owner_preview_signals(self.owner,self.org,self.clock.date(),self.clock), [])
            with patch.object(forward,"read_state",return_value=self.state), self.captureOnCommitCallbacks(execute=False) as callbacks:
                self.assertEqual(len(get_owner_preview_signals(self.owner,self.org,self.clock.date(),self.clock)),1)
            self.assertEqual(callbacks,[])
            self.assertFalse(Recommendation.objects.exists())
            self.assertFalse(TradeExecution.objects.exists())

    def test_preview_requires_local_enabled_strategy_and_verified_active_user(self):
        from apps.recommendations.hybrid_v55.owner_preview import is_owner_preview_allowed
        allow=[f"{self.org.pk}:{self.owner.email}"]
        with override_settings(HYBRID_OWNER_PREVIEW_ENABLED=True, HYBRID_OWNER_PREVIEW_ALLOWLIST=allow, DEBUG=False):
            self.assertFalse(is_owner_preview_allowed(self.owner,self.org))
        with override_settings(HYBRID_OWNER_PREVIEW_ENABLED=True, HYBRID_OWNER_PREVIEW_ALLOWLIST=allow):
            strategy=StrategyDefinition.objects.get(organization=self.org,code="v55-hybrid")
            strategy.enabled=False;strategy.save(update_fields=["enabled"])
            self.assertFalse(is_owner_preview_allowed(self.owner,self.org))
            strategy.enabled=True;strategy.save(update_fields=["enabled"])
            self.owner.is_verified=False
            self.assertFalse(is_owner_preview_allowed(self.owner,self.org))
            self.owner.is_verified=True;self.owner.is_active=False
            self.assertFalse(is_owner_preview_allowed(self.owner,self.org))
