"""Offline regression coverage for native login POST rate limiting."""
from unittest.mock import patch

from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import resolve

from common.portal_login_throttle import PortalLoginThrottleMiddleware, _increment


@override_settings(
    PORTAL_LOGIN_ATTEMPTS=3,
    PORTAL_LOGIN_WINDOW_SECONDS=60,
    PORTAL_LOGIN_DIRECT_PEER_ATTEMPTS=0,
)
class PortalLoginThrottleTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.factory = RequestFactory()
        self.middleware = PortalLoginThrottleMiddleware(lambda request: None)

    def attempt(self, path="/superadmin/login/", identity="fixture@example.test",
                method="post", forwarded="", peer="192.0.2.1"):
        field = "username" if path.startswith("/django-admin/") else "email"
        request = getattr(self.factory, method)(
            path, {field: identity, "password": "synthetic-invalid"},
            REMOTE_ADDR=peer, HTTP_X_FORWARDED_FOR=forwarded,
        )
        match = resolve(path)
        request.resolver_match = match
        return self.middleware.process_view(request, match.func, match.args, match.kwargs)

    def test_all_three_native_login_routes_allow_normal_attempts_then_limit(self):
        for path in ("/superadmin/login/", "/o/alpha/login/", "/django-admin/login/"):
            with self.subTest(path=path):
                for _ in range(3):
                    self.assertIsNone(self.attempt(path))
                response = self.attempt(path)
                self.assertEqual(response.status_code, 429)
                self.assertEqual(response["Retry-After"], "60")
                self.assertEqual(response["Cache-Control"], "no-store")

    def test_identity_case_trim_and_spoofed_forwarding_do_not_bypass(self):
        for identity, forwarded in (
            ("fixture@example.test", "198.51.100.1"),
            ("FIXTURE@example.test", "198.51.100.2"),
            (" fixture@example.test ", "198.51.100.3"),
        ):
            self.assertIsNone(self.attempt(identity=identity, forwarded=forwarded))
        self.assertEqual(
            self.attempt(forwarded="198.51.100.250").status_code, 429
        )

    def test_distinct_direct_peer_cannot_consume_another_peer_identity_quota(self):
        for _ in range(3):
            self.assertIsNone(self.attempt(peer="192.0.2.10"))
        self.assertEqual(self.attempt(peer="192.0.2.10").status_code, 429)
        self.assertIsNone(self.attempt(peer="192.0.2.11"))

    def test_tenant_and_other_identity_remain_independent(self):
        for _ in range(3):
            self.assertIsNone(self.attempt("/o/alpha/login/"))
        self.assertEqual(self.attempt("/o/alpha/login/").status_code, 429)
        self.assertIsNone(self.attempt("/o/beta/login/"))
        self.assertIsNone(self.attempt("/o/alpha/login/", "another@example.test"))

    def test_get_and_unrelated_post_never_touch_cache(self):
        with patch("common.portal_login_throttle.cache") as mocked:
            self.assertIsNone(self.attempt(method="get"))
            request = self.factory.post("/api/v1/auth/login/")
            match = resolve(request.path)
            request.resolver_match = match
            self.assertIsNone(self.middleware.process_view(request, match.func, match.args, match.kwargs))
            mocked.add.assert_not_called()

    def test_counter_expiration_race_retries(self):
        with patch("common.portal_login_throttle.cache") as mocked:
            mocked.add.side_effect = [False, True]
            mocked.incr.side_effect = ValueError("expired")
            self.assertEqual(_increment("synthetic", 60), 1)

    def test_cache_outage_fails_closed_without_credential_content(self):
        with patch("common.portal_login_throttle.cache.add", side_effect=OSError("unavailable")):
            response = self.attempt()
        self.assertEqual(response.status_code, 503)
        self.assertNotContains(response, "synthetic-invalid", status_code=503)

    @override_settings(PORTAL_LOGIN_DIRECT_PEER_ATTEMPTS=3)
    def test_direct_peer_spraying_limit_is_opt_in_and_ignores_forwarded(self):
        for i in range(3):
            self.assertIsNone(self.attempt(identity=f"user{i}@example.test", forwarded=f"198.51.100.{i+1}"))
        self.assertEqual(
            self.attempt(identity="user99@example.test", forwarded="198.51.100.99").status_code, 429
        )
        self.assertIsNone(self.attempt(identity="user99@example.test", peer="192.0.2.2"))

from django.test import Client, TestCase
from apps.accounts.models import User
from apps.organizations.models import Organization


@override_settings(PORTAL_LOGIN_ATTEMPTS=3, PORTAL_LOGIN_WINDOW_SECONDS=60, PORTAL_LOGIN_DIRECT_PEER_ATTEMPTS=0)
class PortalLoginThrottleIntegrationTests(TestCase):
    def test_correct_password_still_authenticates_below_limit_on_all_routes(self):
        cache.clear()
        self.addCleanup(cache.clear)
        Organization.objects.create(name="Alpha", slug="alpha", code="ALPHA")
        user = User.objects.create_superuser("synthetic@example.test", "SyntheticPassword!321")
        for path, field in (
            ("/superadmin/login/", "email"),
            ("/o/alpha/login/", "email"),
            ("/django-admin/login/", "username"),
        ):
            with self.subTest(path=path):
                client = Client()
                response = client.post(path, {field: user.email, "password": "not-correct"})
                self.assertNotIn(response.status_code, (429, 503))
                response = client.post(path, {field: user.email, "password": "SyntheticPassword!321"})
                self.assertEqual(response.status_code, 302)
                self.assertEqual(int(client.session["_auth_user_id"]), user.pk)


    def test_csrf_denied_posts_do_not_consume_login_quota(self):
        cache.clear()
        self.addCleanup(cache.clear)
        client = Client(enforce_csrf_checks=True)
        path = "/superadmin/login/"
        response = client.get(path)
        self.assertEqual(response.status_code, 200)
        token = client.cookies["csrftoken"].value
        user = User.objects.create_superuser("synthetic@example.test", "SyntheticPassword!321")
        valid_details = {"email": user.email, "password": "SyntheticPassword!321"}
        # Application intentionally converts CSRF failure on login POST into
        # a redirect to the same login URL, to recover from stale tab tokens.
        # Prove the password handler was never entered and no login happened.
        with patch("apps.organizations.superadmin_views.authenticate") as authenticate:
            for _ in range(4):
                response = client.post(path, valid_details)
                self.assertRedirects(response, path, fetch_redirect_response=False)
                self.assertNotIn("_auth_user_id", client.session)
            authenticate.assert_not_called()
        details = {"email": user.email, "password": "not-correct"}
        for _ in range(3):
            response = client.post(path, details, HTTP_X_CSRFTOKEN=token)
            self.assertEqual(response.status_code, 200)
        self.assertEqual(client.post(path, details, HTTP_X_CSRFTOKEN=token).status_code, 429)