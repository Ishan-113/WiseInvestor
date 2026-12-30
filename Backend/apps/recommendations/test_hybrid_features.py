"""Offline tests for Hybrid Kite historical feature pipeline, incremental cache and draft lifecycle."""
import datetime as dt
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Role
from apps.accounts.services import ensure_default_role
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.models import Recommendation
from apps.recommendations.hybrid_v55 import features, review
from apps.recommendations.v55 import paper


@override_settings(DEBUG=True)
class HybridFeatureAndDraftTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.org = Organization.objects.create(name="HyOrg", slug="hy-org", is_active=True)
        self.analyst = self.user_model.objects.create_user(
            email="hy-ra@example.com", password="pw", is_verified=True, is_active=True
        )
        self.investor = self.user_model.objects.create_user(
            email="hy-inv@example.com", password="pw", is_verified=True, is_active=True
        )
        OrganizationMembership.objects.create(
            organization=self.org, user=self.analyst, role=ensure_default_role(Role.RoleName.RESEARCH_ANALYST), is_active=True
        )
        OrganizationMembership.objects.create(
            organization=self.org, user=self.investor, role=ensure_default_role(Role.RoleName.ORG_MEMBER), is_active=True
        )
        self.nse, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"name": "NSE", "is_active": True})
        self.inst = Instrument.objects.create(
            exchange=self.nse,
            trading_symbol="HYTEST",
            instrument_type=Instrument.InstrumentType.EQ,
            tick_size=Decimal("0.05"),
            lot_size=1,
            is_active=True,
        )

    def assign_hybrid(self):
        from .strategy_models import StrategyAssignment, StrategyDefinition
        member = OrganizationMembership.objects.get(user=self.investor, organization=self.org)
        member.signup_plan = "GOLD"
        member.save(update_fields=["signup_plan"])
        strategy = StrategyDefinition.objects.create(organization=self.org, code="v55-hybrid", name="Hybrid", enabled=True)
        return StrategyAssignment.objects.create(membership=member, strategy=strategy)

    def test_daily_ema200_seed_and_before_day_cutoff(self):
        start = dt.date(2025, 1, 1)
        refs = {start + dt.timedelta(days=i): 100.0 for i in range(200)}
        refs[start + dt.timedelta(days=200)] = 200.0
        # Strictly before day 200 -> exact SMA200 = 100.0
        ema_before = features.daily_ema200(refs, before_day=start + dt.timedelta(days=200))
        self.assertAlmostEqual(ema_before, 100.0)
        # Including day 200 -> 100 + (200 - 100) * 2/201
        ema_after = features.daily_ema200(refs, before_day=start + dt.timedelta(days=201))
        self.assertAlmostEqual(ema_after, 100.0 + 100.0 * 2.0 / 201.0)

    def test_build_fallback_snapshot_fails_closed_on_missing_opening_bars(self):
        with self.assertRaises(ValueError):
            features.build_fallback_snapshot(
                "HYTEST", dt.date(2026, 12, 29), 100.0, {0: [100, 105, 100, 104, 1000]}, {}, {}, {}
            )

    def test_original_snapshot_rejects_missing_history_and_preserves_prefix(self):
        day = dt.date(2026, 12, 29)
        prior = day - dt.timedelta(days=1)
        bar = [100, 101, 99, 100, 1000]
        opening = {i: bar for i in range(15)}
        history = {prior: {i: bar for i in range(75)}}
        with self.assertRaises(ValueError):
            features.build_original_snapshot("TEST", day, 100, opening, {}, {prior: 100}, {})
        with patch.object(paper, "candidate", return_value={"s": "TEST"}):
            result = features.build_original_snapshot("TEST", day, 100, opening, history, {prior: 100}, {15: bar})
        self.assertEqual(result["bars"], {15: bar})

    def test_incremental_cache_avoids_full_redownload(self):
        calls = []
        day1 = dt.date(2026, 12, 28)
        day2 = dt.date(2026, 12, 29)

        def fake_read(path, **params):
            calls.append((path, params["from"], params["to"]))
            if not params["from"][:10] <= "2026-12-27" <= params["to"][:10] and not params["from"].startswith("2025-12-"):
                return {"candles": []}
            if path.endswith("/day"):
                return {"candles": [["2026-12-27T00:00:00+0530", 100, 102, 99, 101, 1000]]}
            if params["from"].startswith("2025-12-"):
                return {"candles": [["2025-12-30T09:15:00+0530", 100, 101, 99, 100.5, 500]]}
            return {"candles": [["2026-12-27T09:15:00+0530", 100, 101, 99, 100.5, 500]]}

        with tempfile.TemporaryDirectory() as tmp, override_settings(HYBRID_KITE_PIPELINE_ENABLED=True):
            with patch.object(features, "cache_root", return_value=Path(tmp)):
                daily1, _ = features.fetch_symbol_history(fake_read, 99999, day1, use_cache=True, daily_start=dt.date(2026, 12, 25))
                self.assertIn(dt.date(2026, 12, 27), daily1)
                first_call_count = len(calls)
                calls.clear()
                # Second call for day2 should only request from 2026-12-28..2026-12-28 (1 day call + 1 5m call)
                daily2, _ = features.fetch_symbol_history(fake_read, 99999, day2, use_cache=True, daily_start=dt.date(2026, 12, 25))
                self.assertEqual(len(calls), 2)
                self.assertTrue(all(c[1].startswith("2026-12-28") for c in calls))
                self.assertEqual(daily2[dt.date(2026, 12, 27)], 101.0)
                self.assertGreaterEqual(first_call_count, 2)

                # Out-of-order earlier day whose cutoff_5m precedes cached min date must backfill from cutoff_5m
                calls.clear()
                earlier = dt.date(2026, 12, 1)
                features.fetch_symbol_history(fake_read, 99999, earlier, use_cache=True, daily_start=dt.date(2026, 11, 25))
                self.assertTrue(any(c[0].endswith("/5minute") and c[1].startswith("2025-12-01") for c in calls))

    def test_frozen_fallback_inputs_use_full_history_and_opening_close(self):
        day = dt.date(2026, 12, 29)
        opening = {i: [100, 106, 99, 105, 10000] for i in range(15)}
        prior = {day-dt.timedelta(days=i): {k:[100,104,100,100,1] for k in range(75)} for i in range(1, 8)}
        with patch.object(features.rules, "piv", return_value=[110]):
            snap = features.build_fallback_snapshot("FIX", day, 100, opening, prior, {}, {})
        self.assertEqual((snap["base"], snap["repeat"]), (1, 1))
        self.assertEqual(snap["hist"], [100]*19+[105])
        self.assertEqual(snap["ema9"], 101)

    def test_ema200_alignment_boundary_reproduces_wockpharma_sensitivity(self):
        # Reproduce 1.25% EMA200 alignment boundary: zone at 1349.8 aligns with ema=1366.0 (rank 3)
        # but falls outside 1.25% when ema=1373.32 (rank 0 / falls back to ema4 rank 2).
        ds = []
        for i in range(40):
            # Create two swing peaks around 1349.8 followed by >2% pullback
            if i in (5, 20):
                ds.append((1349.8, 1349.8, 1320.0, 1349.8, 100000))
            elif i in (8, 23):
                ds.append((1310.0, 1315.0, 1300.0, 1305.0, 100000))
            else:
                ds.append((1310.0, 1320.0, 1305.0, 1312.0, 100000))
        z_aligned = features.rejection_zones(ds, [(3, 1366.0), (2, 1353.0)])
        z_outside = features.rejection_zones(ds, [(3, 1373.32), (2, 1353.0)])
        self.assertEqual(z_aligned[0][3], 3)
        self.assertEqual(z_outside[0][3], 2)

    def test_hybrid_retry_checks_terms_and_expiry(self):
        clock = dt.datetime(2026, 12, 29, 9, 52, tzinfo=paper.IST)
        row = dict(date=str(clock.date()), ticker="HYTEST", minute=35, arm="new compression",
                   entry=105.02, stop=102, target=117, shares=10, observed_at=clock.isoformat())
        draft, created = review.prepare_hybrid_draft(self.org, self.analyst, row, clock)
        self.assertTrue(created)
        self.assertEqual(review.prepare_hybrid_draft(self.org, self.analyst, row, clock), (draft, False))
        for field, value in (("entry", 106), ("shares", 11), ("stop", 101), ("target", 118)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                review.prepare_hybrid_draft(self.org, self.analyst, {**row, field: value}, clock)
        with self.assertRaises(ValueError):
            review.prepare_hybrid_draft(self.org, self.analyst, row, draft.entry_end)
        with self.assertRaises(ValueError):
            review.prepare_hybrid_draft(self.org, self.analyst,
                                        dict(row, observed_at=draft.entry_end.isoformat()), draft.entry_end)
        draft.refresh_from_db()
        self.assertEqual(draft.status, Recommendation.Status.DRAFT)
        self.assertEqual(draft.legs.get().recommended_quantity, 10)
        self.assertEqual(Recommendation.objects.filter(organization=self.org).count(), 1)

    def test_hybrid_draft_rejects_invalid_observation_time(self):
        clock = dt.datetime(2026, 12, 29, 9, 52, tzinfo=paper.IST)
        row = dict(date=str(clock.date()), ticker="HYTEST", minute=35, arm="new compression",
                   entry=105.02, stop=102, target=117, shares=10)
        for timestamp in (None, clock.replace(tzinfo=None).isoformat(),
                          (clock + dt.timedelta(seconds=1)).isoformat()):
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                review.prepare_hybrid_draft(self.org, self.analyst, dict(row, observed_at=timestamp), clock)
        self.assertFalse(Recommendation.objects.filter(organization=self.org).exists())

    def test_hybrid_independent_draft_idempotent_and_baseline_rejected(self):
        clock = dt.datetime(2026, 12, 29, 9, 45, 0, tzinfo=paper.IST)
        # Inherited baseline must be rejected to prevent duplicate Long + Hybrid drafts
        baseline_entry = {
            "date": "2026-12-29", "ticker": "HYTEST", "minute": 18,
            "entry": 105.0, "stop": 102.0, "target": 115.0, "shares": 10, "arm": "baseline",
        }
        with self.assertRaises(ValueError):
            review.prepare_hybrid_draft(self.org, self.analyst, baseline_entry, clock)

        # Independent Hybrid fallback creates 1 draft, hidden until published
        comp_entry = {
            "date": "2026-12-29", "ticker": "HYTEST", "minute": 35,
            "entry": 105.02, "stop": 102.0, "target": 117.0, "shares": 10,
            "arm": "new compression", "observed_at": clock.isoformat(),
        }
        rec, created = review.prepare_hybrid_draft(self.org, self.analyst, comp_entry, clock)
        self.assertTrue(created)
        self.assertEqual(rec.status, Recommendation.Status.DRAFT)
        self.assertEqual(rec.recommendation_code, review.hybrid_code_for(clock.date(), "HYTEST", self.org.pk))

        rec2, created2 = review.prepare_hybrid_draft(self.org, self.analyst, comp_entry, clock)
        self.assertFalse(created2)
        self.assertEqual(rec2.pk, rec.pk)

        client = APIClient()
        client.force_authenticate(user=self.investor)
        # Draft is hidden from investor
        r_draft = client.get("/api/v1/recommendations/", HTTP_X_ORGANIZATION_SLUG="hy-org")
        self.assertEqual(r_draft.status_code, 200)
        draft_payload = r_draft.json()
        draft_rows = draft_payload.get("results", draft_payload.get("data", {}).get("results", []))
        self.assertEqual(len(draft_rows), 0)

        assignment = self.assign_hybrid()
        def feed(at):
            with patch("apps.recommendations.options_radar.api.timezone.now", return_value=at):
                response = client.get("/api/v1/recommendations/strategy-signals/", HTTP_X_ORGANIZATION_ID=str(self.org.pk))
            self.assertEqual(response.status_code, 200)
            return response.json()["data"]["signals"]
        self.assertEqual(feed(clock), [])
        # After RA publishes, investor sees it in the existing Recommendations API
        rec.status = Recommendation.Status.PUBLISHED
        rec.published_at = clock
        rec.save(update_fields=["status", "published_at"])
        published = feed(clock)
        self.assertEqual([r["recommendation_id"] for r in published], [rec.pk])
        self.assertFalse(published[0]["execution_enabled"])
        self.assertEqual(feed(rec.entry_end), [])
        assignment.enabled = False
        assignment.save(update_fields=["enabled"])
        self.assertEqual(feed(clock), [])
        denied = client.get(f"/api/v1/recommendations/{rec.pk}/", HTTP_X_ORGANIZATION_SLUG="hy-org")
        self.assertIn(denied.status_code, (403, 404))
        assignment.enabled = True
        assignment.save(update_fields=["enabled"])
        r_pub = client.get("/api/v1/recommendations/", HTTP_X_ORGANIZATION_SLUG="hy-org")
        self.assertEqual(r_pub.status_code, 200)
        pub_payload = r_pub.json()
        rows = pub_payload.get("results", pub_payload.get("data", {}).get("results", []))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["recommendation_code"], rec.recommendation_code)

    def test_authorized_automatic_publication_for_hybrid_and_status_reporting(self):
        from apps.recommendations.v55.review import auto_publication_status

        clock = dt.datetime(2026, 12, 29, 9, 45, 0, tzinfo=paper.IST)
        comp_entry = {
            "date": "2026-12-29", "ticker": "HYTEST", "minute": 35,
            "entry": 105.02, "stop": 102.0, "target": 117.0, "shares": 10,
            "arm": "new compression", "observed_at": clock.isoformat(),
        }
        # Blocked when HYBRID_KITE_PIPELINE_ENABLED is False
        with override_settings(HYBRID_KITE_PIPELINE_ENABLED=False, HYBRID_AUTO_PUBLISH_ORGANIZATIONS=("hy-org",)):
            self.assertEqual(auto_publication_status(self.org, "hybrid"), "blocked")
            rec, created = review.prepare_hybrid_draft(self.org, self.analyst, comp_entry, clock)
            self.assertTrue(created)
            self.assertEqual(rec.status, Recommendation.Status.DRAFT)

        # Clean up draft and test authorized automatic publication when pipeline + org are approved
        Recommendation.objects.filter(pk=rec.pk).delete()
        with override_settings(HYBRID_KITE_PIPELINE_ENABLED=True, HYBRID_AUTO_PUBLISH_ORGANIZATIONS=("hy-org",)), patch.object(paper, "now", return_value=clock):
            self.assertEqual(auto_publication_status(self.org, "hybrid"), "active")
            rec_auto, created_auto = review.prepare_hybrid_draft(self.org, self.analyst, comp_entry, clock)
            self.assertTrue(created_auto)
            self.assertEqual(rec_auto.status, Recommendation.Status.PUBLISHED)
            self.assertIsNotNone(rec_auto.published_at)

            # Duplicate observation does not create a second recommendation
            rec_dup, created_dup = review.prepare_hybrid_draft(self.org, self.analyst, comp_entry, clock)
            self.assertFalse(created_dup)
            self.assertEqual(rec_dup.pk, rec_auto.pk)

            # Investor sees the auto-published recommendation immediately in existing Recommendations API
            self.assign_hybrid()
            client = APIClient()
            client.force_authenticate(user=self.investor)
            r_pub = client.get("/api/v1/recommendations/", HTTP_X_ORGANIZATION_SLUG="hy-org")
            self.assertEqual(r_pub.status_code, 200)
            pub_payload = r_pub.json()
            rows = pub_payload.get("results", pub_payload.get("data", {}).get("results", []))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["recommendation_code"], rec_auto.recommendation_code)

    def test_v55_long_auto_publication_respects_org_authorization(self):
        from apps.recommendations.v55.review import auto_publication_status

        with override_settings(V55_AUTO_REVIEW_ORGANIZATIONS=()):
            self.assertEqual(auto_publication_status(self.org, "v55"), "manual")
        with override_settings(V55_AUTO_REVIEW_ORGANIZATIONS=("hy-org",)):
            self.assertEqual(auto_publication_status(self.org, "v55"), "active")

    def test_interrupted_worker_recovery_preserves_journal_entries(self):
        from apps.recommendations.hybrid_v55 import forward
        import json

        day = dt.date(2026, 12, 29)
        entry_row = {"date": str(day), "ticker": "HYTEST", "minute": 35, "entry": 105.0, "stop": 102.0, "target": 115.0, "shares": 10, "arm": "new compression"}
        with tempfile.TemporaryDirectory() as tmp, override_settings(HYBRID_KITE_PIPELINE_ENABLED=True):
            with patch.object(forward, "root", return_value=Path(tmp)):
                p = forward.path(self.org.pk, day)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps({
                    "day": str(day), "organization": self.org.pk, "capital": 100000,
                    "status": "running", "reason": "Scanning", "counts": {"fresh_quotes": 2470},
                    "entries": [entry_row], "shortlist": [], "attempt": 1, "worker_pid": 999999,
                }), encoding="utf8")
                # Simulate server restart leaving stale running status without lock
                recovered = forward.read_state(self.org.pk, day)
                self.assertEqual(recovered["status"], "blocked")
                self.assertFalse(recovered["retryable"])
                self.assertEqual(len(recovered["entries"]), 1)
                self.assertEqual(recovered["entries"][0]["ticker"], "HYTEST")
                self.assertEqual(recovered["counts"]["fresh_quotes"], 2470)

    def test_build_original_snapshot_fails_closed_and_suppresses_fallback_in_inspect_prefix(self):
        from apps.recommendations.hybrid_v55.forward_decisions import inspect_prefix
        from apps.recommendations.test_weighted_risky import fixture

        day = dt.date(2026, 12, 29)
        opening = {i: [100.0, 106.0, 100.0, 105.5, 10000] for i in range(15)}
        # Missing 1 bar in a historical 5m session (74 instead of 75) must fail closed
        bad_hist = {day - dt.timedelta(days=1): {k: [95.0, 96.0, 94.0, 95.5, 1000] for k in range(74)}}
        daily = {day - dt.timedelta(days=1): 95.5}
        with self.assertRaises(ValueError):
            features.build_original_snapshot("HYTEST", day, 100.0, opening, bad_hist, daily, {})

        # When build_original_snapshot yields a qualifying Long candidate, inspect_prefix routes baseline and suppresses fallback
        base_row = fixture("HYTEST")
        base_row["d"] = str(day)
        base_row["vol"] = 10000000
        completed = {k: base_row["bars"][k] for k in range(15, 30)}
        orig_row = dict(
            s="HYTEST", d=paper.day_number(day) if hasattr(paper, "day_number") else (day - dt.date(1970, 1, 1)).days,
            base=1, repeat=1, h=106.0, m=103.0, t=112.0, hist=[100.0] * 10,
            gain=0.055, ma=1, body=0.8, wick=0.08, vol=150000,
        )
        with patch.object(paper, "candidate", return_value=orig_row):
            snap = features.build_original_snapshot(
                "HYTEST", day, 100.0, opening,
                {day - dt.timedelta(days=1): {k: [95.0, 96.0, 94.0, 95.5, 1000] for k in range(75)}},
                daily, completed,
            )
        self.assertIsNotNone(snap)
        res = inspect_prefix(str(day), 29, ["HYTEST"], {"HYTEST": snap}, {"HYTEST": base_row})
        self.assertEqual(res["status"], "theoretical_prefix")
        self.assertTrue(res["original_qualified"])
        self.assertTrue(all(e["arm"] == "baseline" for e in res["entries"]))

    def test_validate_symbol_cache_rejects_corrupt_or_empty_files(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(HYBRID_KITE_PIPELINE_ENABLED=True):
            with patch.object(features, "cache_root", return_value=Path(tmp)):
                bad_file = Path(tmp) / "12345.json"
                bad_file.write_text("{corrupt", encoding="utf8")
                self.assertFalse(features.validate_symbol_cache(12345))
                bad_file.write_text('{"token": 12345, "daily": {}, "hist5m": {}}', encoding="utf8")
                self.assertFalse(features.validate_symbol_cache(12345))

    def test_worker_surfaces_publication_failure_instead_of_swallowing(self):
        from apps.recommendations.hybrid_v55 import forward
        from apps.recommendations.test_weighted_risky import fixture
        from django.test import override_settings
        import json

        day = dt.date(2026, 12, 29)
        clock = dt.datetime(2026, 12, 29, 9, 41, 10, tzinfo=paper.IST)
        row = fixture("MISSING_INST")
        row["d"] = str(day)
        row["vol"] = 10000000

        def fake_source(org_id, start, progress, guard):
            yield {"day": str(day), "last": 25, "symbols": ["MISSING_INST"], "original": {"MISSING_INST": None}, "fallback": {"MISSING_INST": row}}

        with tempfile.TemporaryDirectory() as tmp, override_settings(HYBRID_KITE_PIPELINE_ENABLED=True):
            with patch.object(forward, "root", return_value=Path(tmp)), \
                 patch.object(forward, "active_local_kite_session", return_value=("k", "t", self.org.pk)), \
                 patch.object(paper, "now", return_value=clock):
                p = forward.path(self.org.pk, day)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps({
                    "day": str(day), "organization": self.org.pk, "capital": 100000,
                    "status": "running", "reason": "test", "counts": {}, "entries": [], "shortlist": [], "attempt": 1, "worker_pid": 1,
                }), encoding="utf8")
                forward.worker(self.org, self.analyst, p, 100000, source=fake_source)
                saved = json.loads(p.read_text(encoding="utf8"))
                self.assertTrue(saved.get("publication_errors"))
                self.assertEqual(saved["publication_errors"][0]["ticker"], "MISSING_INST")

    def test_reconcile_nse_eq_universe_excludes_non_equity_and_fails_closed(self):
        from unittest.mock import Mock

        kite_rows = ["instrument_token,tradingsymbol,segment,instrument_type"]
        nse_rows = ["SYMBOL, SERIES, DATE OF LISTING"]
        for i in range(1000):
            sym = f"EQ{i}"
            kite_rows.append(f"{1000+i},{sym},NSE,EQ")
            nse_rows.append(f"{sym},EQ,06-OCT-2008")
        kite_rows.append("99999,1015GS2033,NSE,EQ")  # non-equity bond in Kite EQ
        nse_rows.append("MISSING_SYM,EQ")
        kite_csv = "\n".join(kite_rows)
        nse_csv = ("\n".join(nse_rows)).encode("utf-8")

        resp = Mock(status_code=200, content=nse_csv)
        resp.raise_for_status = Mock()
        with patch.object(features.requests, "get", return_value=resp):
            out = features.reconcile_nse_eq_universe(lambda p: kite_csv)
        self.assertEqual(out["nse_eq_count"], 1001)
        self.assertEqual(out["kite_eq_count"], 1001)
        self.assertEqual(out["mapped_count"], 1000)
        self.assertEqual(out["listing_dates"]["EQ0"].isoformat(), "2008-10-06")
        self.assertEqual(out["excluded_non_equity_count"], 1)
        self.assertEqual(out["missing_from_kite"], ["MISSING_SYM"])
        self.assertNotIn("1015GS2033", out["mapped"])

        # Empty EQUITY_L.csv must fail closed
        bad_resp = Mock(status_code=200, content=b"SYMBOL,SERIES\nONLYONE,EQ\n")
        bad_resp.raise_for_status = Mock()
        with patch.object(features.requests, "get", return_value=bad_resp):
            with self.assertRaises(RuntimeError):
                features.reconcile_nse_eq_universe(lambda p: kite_csv)

class HistoricalSessionTests(TestCase):
    def test_nse_calendar_coverage(self):
        from .hybrid_v55.sessions import historical_sessions

        days = historical_sessions(dt.date(2026, 12, 29))
        self.assertEqual((min(days), max(days), len(days)), (dt.date(2015, 1, 1), dt.date(2026, 12, 28), 2970))
        self.assertEqual(sum(d >= dt.date(2025, 12, 29) for d in days), 247)
        for stamp in ("2015-01-16", "2024-05-18", "2026-02-01", "2026-11-08"):
            self.assertIn(dt.date.fromisoformat(stamp), days)
        for stamp in ("2025-04-26", "2026-01-15", "2026-11-10", "2026-12-25"):
            self.assertNotIn(dt.date.fromisoformat(stamp), days)
        self.assertIn(dt.date(2026, 12, 29), historical_sessions(dt.date(2026, 12, 30)))
        for day, prior in (("2026-12-31", "2026-12-30"), ("2027-01-01", "2026-12-31"),
                           ("2027-01-04", "2027-01-01"), ("2027-01-27", "2027-01-25")):
            self.assertEqual(max(historical_sessions(dt.date.fromisoformat(day))), dt.date.fromisoformat(prior))
        from .hybrid_v55.sessions import expected_bars
        special = dt.date(2027, 10, 29)
        self.assertIn(special, historical_sessions(dt.date(2027, 11, 1)))
        with self.assertRaisesRegex(ValueError, "timings pending"):
            expected_bars(123, special)
        with self.assertRaises(ValueError):
            historical_sessions(dt.date(2028, 1, 3))

    def test_prewarm_requires_listing_and_uses_exact_sessions(self):
        from .hybrid_v55.sessions import historical_sessions

        day = dt.date(2026, 12, 29)
        universe = {"mapped": {"A": 123}, "listing_dates": {}}
        with self.assertRaises(ValueError):
            features.cache_checker(universe, day)
        listing = dt.date(2025, 10, 1)
        universe["listing_dates"]["A"] = listing
        valid = features.cache_checker(universe, day)
        with patch.object(features, "validate_symbol_cache", return_value=False) as check:
            self.assertFalse(valid("A"))
            check.assert_called_once_with(123, day, expected_sessions=historical_sessions(day), listing_date=listing)
