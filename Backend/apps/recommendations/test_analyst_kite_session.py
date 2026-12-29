"""Organization-scoped analyst navigation; synthetic local session only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.marketdata.local_kite_quotes import read_local_kite_session, save_local_kite_session
from apps.organizations import test_researcher_workflow as fixtures
from apps.organizations.models import OrganizationMembership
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
        self.monitor = self.enterContext(patch.object(portal, "paper_monitoring_active", return_value=False))
        self.alpha = self.page_for(self.org_alpha)
        self.beta = self.page_for(self.org_beta)
        self.relay = reverse("brokers:broker-callback-relay")

    def page_for(self, org):
        return reverse("org_portal:analyst_kite_sessions", kwargs={"organization_slug": org.slug})

    def client_for(self, user):
        client = Client()
        client.force_login(user)
        return client

    def start(self, client, page):
        response = client.post(page)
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
        state = self.start(analyst, self.alpha)
        self.assertEqual(analyst.get(self.relay, {
            "state": state, "status": "cancelled",
        }).url, self.alpha)
        self.exchange.assert_not_called()
        self.assertFalse((self.folder / "session").exists())

        state = self.start(analyst, self.alpha)
        self.assertRedirects(self.callback(analyst, state), self.alpha)
        self.exchange.assert_called_once_with(request_token="fixture-code")
        self.assertEqual(read_local_kite_session(org_id=self.org_alpha.pk), ("fixture-key", "fixture-local-access"))
        self.assertIsNone(read_local_kite_session(org_id=self.org_beta.pk))
        self.assertContains(analyst.get(self.alpha), "Reconnect Kite")
        self.assertNotContains(analyst.get(self.alpha), "fixture-local-access")
        self.assertEqual(self.callback(analyst, state).status_code, 403)
        self.assertEqual(self.exchange.call_count, 1)
        self.start(analyst, self.alpha)   # Ordinary same-organization reconnect allowed.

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
        self.assertEqual(analyst.post(self.alpha, {"organization": self.org_beta.slug}).status_code, 400)
        self.assertContains(analyst.get(self.alpha, HTTP_X_FORWARDED_FOR="127.0.0.1"), "Setup unavailable")
        self.assertRedirects(analyst.post(self.alpha, HTTP_X_FORWARDED_FOR="127.0.0.1"), self.alpha)
        self.assertRedirects(analyst.post(self.alpha, REMOTE_ADDR="192.0.2.10"), self.alpha)
        with override_settings(DEBUG=False):
            self.assertContains(analyst.get(self.alpha), "Setup unavailable")
            self.assertRedirects(analyst.post(self.alpha), self.alpha)
        self.assertNotIn("analyst_v55_login", analyst.session)
        self.exchange.assert_not_called()

    def test_revoked_membership_and_different_analyst_cannot_complete(self):
        analyst = self.client_for(self.analyst_a)
        other = self.client_for(self.analyst_b)
        state = self.start(analyst, self.alpha)
        self.assertEqual(self.callback(other, state).status_code, 403)
        self.assertEqual(self.callback(analyst, "v55-fixture-wrong").status_code, 400)
        self.assertEqual(self.callback(analyst, state, HTTP_FORWARDED="for=127.0.0.1").status_code, 400)
        OrganizationMembership.objects.filter(pk=self.analyst_a_mem.pk).update(is_active=False)
        self.assertEqual(self.callback(analyst, state).status_code, 403)
        self.exchange.assert_not_called()
        self.assertFalse((self.folder / "session").exists())

    def test_monitoring_and_managed_session_cannot_be_replaced_by_analyst(self):
        analyst = self.client_for(self.analyst_a)
        state = self.start(analyst, self.alpha)
        save_local_kite_session("fictional-beta-login", org_id=self.org_beta.pk)
        page = analyst.get(self.alpha)
        self.assertContains(page, "Managed session active")
        self.assertNotContains(page, "fictional-beta-login")
        self.assertNotContains(page, "Beta Capital")
        self.assertRedirects(analyst.post(self.alpha), self.alpha)
        self.assertRedirects(self.callback(analyst, state), self.alpha)
        self.assertEqual(read_local_kite_session(org_id=self.org_beta.pk), ("fixture-key", "fictional-beta-login"))
        save_local_kite_session("fictional-shared", org_id=None)
        self.assertRedirects(analyst.post(self.alpha), self.alpha)
        self.assertEqual(read_local_kite_session(org_id=self.org_beta.pk), ("fixture-key", "fictional-shared"))
        save_local_kite_session("fictional-alpha", org_id=self.org_alpha.pk)
        state = self.start(analyst, self.alpha)
        self.monitor.return_value = True
        self.assertContains(analyst.get(self.alpha), "Wait for local paper monitoring")
        self.assertRedirects(analyst.post(self.alpha), self.alpha)
        self.assertRedirects(self.callback(analyst, state), self.alpha)
        self.assertEqual(read_local_kite_session(org_id=self.org_alpha.pk), ("fixture-key", "fictional-alpha"))
        self.exchange.assert_not_called()

    def test_csrf_and_expired_authorization_rejected(self):
        analyst = Client(enforce_csrf_checks=True)
        analyst.force_login(self.analyst_a)
        analyst.get(self.alpha)
        self.assertEqual(analyst.post(self.alpha).status_code, 403)
        self.assertNotIn("analyst_v55_login", analyst.session)
        valid = analyst.post(self.alpha, HTTP_X_CSRFTOKEN=analyst.cookies["csrftoken"].value)
        self.assertEqual(valid.status_code, 302)
        self.assertIn("analyst_v55_login", analyst.session)
        normal = self.client_for(self.analyst_a)
        with patch.object(portal.time, "time", return_value=1000):
            state = self.start(normal, self.alpha)
        with patch.object(portal.time, "time", return_value=1601):
            self.assertEqual(self.callback(normal, state).status_code, 400)
        self.exchange.assert_not_called()
