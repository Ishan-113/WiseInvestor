"""Organization-scoped analyst navigation; synthetic local session only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.marketdata.local_kite_quotes import read_local_kite_session, save_local_kite_session
from apps.organizations import test_researcher_workflow as fixtures
from .v55 import portal


@override_settings(DEBUG=True, INSTRUMENT_API_KEY="fixture-key",
                   INSTRUMENT_API_SECRET="fixture-secret", OTP_USE_DJANGO_CACHE=True,
                   CELERY_TASK_ALWAYS_EAGER=True)
class AnalystKiteSessionTests(TestCase):
    def setUp(self):
        fixtures.ResearcherDirectoryAndWorkspaceTests.setUp(self)
        tmp = self.enterContext(TemporaryDirectory())
        self.folder = Path(tmp)
        self.enterContext(override_settings(KITE_LOCAL_QUOTE_SESSION_FILE=self.folder / "session"))
        self.enterContext(patch.object(portal, "journal_root", return_value=self.folder))
        self.net = self.enterContext(patch("requests.Session.request", side_effect=AssertionError("No network")))
        self.addCleanup(self.net.assert_not_called)
        from apps.executions.models import TradeExecution
        from apps.orders.models import BrokerOrder
        self.addCleanup(lambda: self.assertFalse(TradeExecution.objects.exists()))
        self.addCleanup(lambda: self.assertFalse(BrokerOrder.objects.exists()))
        self.exchange = self.enterContext(patch.object(
            portal.ZerodhaKiteClient, "exchange_request_token",
            return_value={"access_token": "fixture-local-access"},
        ))
        self.admin = reverse("superadmin:kite_sessions")
        self.enterContext(override_settings(KITE_MARKET_DATA_ORG_ID=self.org_alpha.pk))
        self.enterContext(patch("apps.recommendations.hybrid_v55.forward.root", return_value=self.folder / "hybrid"))
        self.enterContext(patch("apps.recommendations.options_radar.live_scan.root", return_value=self.folder / "radar"))
        self.alpha = self.page_for(self.org_alpha)
        self.beta = self.page_for(self.org_beta)
        self.relay = reverse("brokers:broker-callback-relay")

    def page_for(self, org):
        return reverse("org_portal:analyst_kite_sessions", kwargs={"organization_slug": org.slug})

    def client_for(self, user):
        client = Client()
        client.force_login(user)
        return client

    def start(self, client):
        response = client.post(self.admin, {"organization": self.org_alpha.slug})
        self.assertEqual(response.status_code, 302)
        params = parse_qs(urlsplit(response.url).query)
        self.assertIn("redirect_params", params)
        return parse_qs(params["redirect_params"][0])["state"][0]

    def callback(self, client, state, **kwargs):
        return client.get(self.relay, {
            "state": state, "request_token": "fixture-code", "status": "success",
        }, **kwargs)

    def test_same_org_analyst_daily_navigation_and_mock_completion(self):
        analyst = self.client_for(self.analyst_a)
        page = analyst.get(self.alpha)
        self.assertContains(page, "Kite Connect")
        self.assertContains(page, "Not connected")
        self.assertNotContains(page, "fixture-secret")
        self.assertNotContains(page, "fixture-key")
        self.assertEqual(page.context["active_nav"], "org_analyst_kite")
        self.assertIn(self.alpha, [item["url"] for item in page.context["org_nav_items"]])
        workspace = reverse("org_portal:researcher_workspace", kwargs={"organization_slug": self.org_alpha.slug})
        self.assertContains(analyst.get(workspace), self.alpha)
        self.assertNotContains(page, "Connect Kite")
        self.assertEqual(analyst.post(self.alpha).status_code, 403)
        self.assertNotIn("analyst_v55_login", analyst.session)
        admin = self.client_for(self.super_admin)
        state = self.start(admin)
        self.assertEqual(admin.get(self.relay, {"state": state, "status": "cancelled"}).url, self.admin)
        self.exchange.assert_not_called()
        self.assertFalse((self.folder / "session").exists())
        state = self.start(admin)
        self.assertEqual(self.callback(analyst, state).status_code, 403)
        self.assertRedirects(self.callback(admin, state), self.admin)
        self.exchange.assert_called_once_with(request_token="fixture-code")
        self.assertEqual(read_local_kite_session(org_id=self.org_alpha.pk), ("fixture-key", "fixture-local-access"))
        self.assertIsNone(read_local_kite_session(org_id=self.org_beta.pk))
        self.assertIsNone(read_local_kite_session())
        for user in (self.analyst_a, self.analyst_b):
            page = self.client_for(user).get(self.alpha)
            self.assertContains(page, "Company login saved")
            self.assertContains(page, "06:00 IST")
            for secret in ("fixture-local-access", "fixture-key", "fixture-secret", "Reconnect Kite"):
                self.assertNotContains(page, secret)
        self.assertEqual(self.callback(admin, state).status_code, 400)
        self.assertEqual(self.exchange.call_count, 1)
        self.assertContains(admin.get(self.admin), "Reconnect Kite")

    def test_denied_roles_foreign_organization_and_non_local_requests(self):
        for user in (self.alpha_admin, self.member_user, self.support_user,
                     self.inactive_analyst, self.beta_analyst, self.super_admin):
            with self.subTest(user=user.pk):
                client = self.client_for(user)
                self.assertEqual(client.get(self.alpha).status_code, 403)
                self.assertEqual(client.post(self.alpha).status_code, 403)
                self.assertNotIn("analyst_v55_login", client.session)
        anonymous = Client()
        self.assertEqual(anonymous.get(self.alpha).status_code, 302)
        analyst = self.client_for(self.analyst_a)
        self.assertEqual(analyst.get(self.beta).status_code, 403)
        self.assertEqual(analyst.post(self.beta).status_code, 403)
        self.assertEqual(analyst.post(self.alpha, {"organization": self.org_beta.slug}).status_code, 403)
        self.assertContains(analyst.get(self.alpha, HTTP_X_FORWARDED_FOR="127.0.0.1"), "Setup unavailable")
        admin = self.client_for(self.super_admin)
        for extra in ({"HTTP_FORWARDED":"for=127.0.0.1"}, {"REMOTE_ADDR":"192.0.2.10"}):
            self.assertRedirects(admin.post(self.admin, **extra), self.admin)
        with override_settings(DEBUG=False):
            self.assertContains(analyst.get(self.alpha), "Setup unavailable")
            self.assertRedirects(admin.post(self.admin), self.admin)
        self.assertNotIn("admin_v55_login", admin.session)
        self.exchange.assert_not_called()

    def test_configured_scope_is_rechecked_and_legacy_importer_cannot_replace(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        admin = self.client_for(self.super_admin)
        self.assertEqual(admin.post(self.admin, {"organization":self.org_beta.slug}).status_code, 404)
        state = self.start(admin)
        with override_settings(KITE_MARKET_DATA_ORG_ID=self.org_beta.pk):
            self.assertEqual(self.callback(admin, state).status_code, 400)
        with override_settings(KITE_MARKET_DATA_ORG_ID=0):
            self.assertNotContains(admin.get(self.admin), "Connect Kite")
            self.assertEqual(admin.post(self.admin, {"organization":self.org_alpha.slug}).status_code, 404)
            save_local_kite_session("legacy", org_id=self.org_alpha.pk)
        self.assertIsNone(read_local_kite_session(org_id=self.org_alpha.pk))
        save_local_kite_session("company", org_id=self.org_alpha.pk)
        with self.assertRaises(ValueError):
            save_local_kite_session("other", org_id=self.org_beta.pk)
        with self.assertRaises(CommandError):
            call_command("import_kite_instruments", local_quotes=True)
        with override_settings(KITE_MARKET_DATA_ORG_ID=0):
            self.assertIsNone(read_local_kite_session(org_id=self.org_alpha.pk))
        page = self.client_for(self.beta_analyst).get(self.beta)
        self.assertContains(page, "Unavailable for this organization")
        self.assertNotContains(page, self.org_alpha.name)
        self.assertNotContains(page, "Company login saved")
        self.exchange.assert_not_called()

    def test_hybrid_and_radar_lock_block_login_and_callback_even_when_owner_unknown(self):
        import os
        import json

        admin = self.client_for(self.super_admin)
        day = str(portal.paper.now().date())
        for folder, field in (("hybrid","worker_pid"), ("radar","pid")):
            state = self.start(admin)
            path = self.folder / folder / str(self.org_alpha.pk) / (day + ".lock")
            path.parent.mkdir(parents=True)
            path.touch()
            self.assertContains(admin.get(self.admin), "Reconnect is locked")
            self.assertRedirects(admin.post(self.admin, {"organization": self.org_alpha.slug}), self.admin)
            journal = path.with_suffix(".json")
            journal.write_text(json.dumps({"day":day, "organization":self.org_alpha.pk, field:os.getpid()}))
            self.assertRedirects(self.callback(admin, state), self.admin)
            self.exchange.assert_not_called()
            with patch.object(portal, "owner_gone", return_value=True):
                self.assertFalse(portal.paper_monitoring_active())
            path.unlink()

    def test_csrf_and_expired_authorization_rejected(self):
        admin = Client(enforce_csrf_checks=True)
        admin.force_login(self.super_admin)
        admin.get(self.admin)
        form = {"organization":self.org_alpha.slug}
        self.assertEqual(admin.post(self.admin, form).status_code, 403)
        self.assertNotIn("admin_v55_login", admin.session)
        valid = admin.post(self.admin, form, HTTP_X_CSRFTOKEN=admin.cookies["csrftoken"].value)
        self.assertEqual(valid.status_code, 302)
        self.assertIn("admin_v55_login", admin.session)
        normal = self.client_for(self.super_admin)
        with patch.object(portal.time, "time", return_value=1000):
            state = self.start(normal)
        with patch.object(portal.time, "time", return_value=1601):
            self.assertEqual(self.callback(normal, state).status_code, 400)
        self.exchange.assert_not_called()

    def test_read_health_has_no_secrets_or_cross_session_metadata(self):
        from apps.marketdata import local_kite_quotes as local
        from apps.marketdata.kite_read_limits import scope_id, record_read
        from django.utils import timezone

        key, token = "fixture-key", "fixture-status"
        org_id = self.org_alpha.pk
        save_local_kite_session(token, org_id=org_id)
        scope = scope_id(org_id, (key, token))
        record_read(scope, "quote", 200, {"NSE:ABC":{"timestamp":timezone.now().isoformat()}})
        record_read(scope, "historical", 429)
        admin = self.client_for(self.super_admin)
        page = admin.get(self.admin)
        self.assertContains(page, "HTTP 429")
        self.assertNotContains(page, "No read observed")
        self.assertNotContains(page, "Unknown")
        self.assertNotContains(page, key)
        self.assertNotContains(page, token)
        save_local_kite_session("rotated", org_id=org_id)
        self.assertNotContains(admin.get(self.admin), "HTTP 429")
        from datetime import timedelta
        with patch.object(local.timezone, "now", return_value=timezone.now()+timedelta(days=1)):
            self.assertIsNone(read_local_kite_session(org_id=org_id))
            self.assertEqual(local.session_status(org_id=org_id)["label"], "Expired")

    def test_nse_mapping_shared_by_authorized_scanners_only(self):
        from apps.marketdata import kite_read_limits as limits
        from apps.recommendations.options_radar.private_observer import Data
        from .v55 import paper
        from unittest.mock import Mock

        body = b"tradingsymbol,instrument_token,segment,instrument_type\nTEST,1,NSE,EQ\n"
        org_id = self.org_alpha.pk
        save_local_kite_session("first", org_id=org_id)
        with patch.dict(limits._INTERVALS, {"instruments":0}), patch.object(limits, "_masters", {}), patch.object(
            paper.requests, "get", return_value=Mock(status_code=200, content=body)
        ) as get:
            long = paper.connect(org_id)
            hybrid = paper.connect(org_id, require_scoped=True)
            radar = Data(scope=org_id)
            self.assertEqual(long("instruments/NSE"), hybrid("instruments/NSE"))
            self.assertEqual(radar.get("instruments/NSE"), body.decode())
            self.assertEqual(get.call_count, 1)
            save_local_kite_session("second", org_id=org_id)
            with self.assertRaisesRegex(ValueError, "session changed"):
                hybrid("instruments/NSE")
            self.assertEqual(paper.connect(org_id)("instruments/NSE"), body.decode())
            self.assertEqual(get.call_count, 2)
            with self.assertRaises(ValueError):
                paper.connect(self.org_beta.pk)
