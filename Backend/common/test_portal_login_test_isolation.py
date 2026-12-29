"""Verify targeted test-only cache-key isolation."""
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from common.test_runner import begin_portal_login_test_scope


class PortalCounterIsolationTests(SimpleTestCase):
    def assert_scoped_counters(self):
        self.addCleanup(cache.clear)
        key = "portal-login:v1:test-fixture"
        ordinary_key = "test-portal-isolation:ordinary"
        cache.set(key, 1, timeout=60)
        cache.set(ordinary_key, "retained", timeout=60, version=4)
        self.assertEqual(cache.incr(key), 2)
        self.assertEqual(cache.get(key), 2)
        begin_portal_login_test_scope()
        self.assertIsNone(cache.get(key))
        self.assertEqual(cache.get(ordinary_key, version=4), "retained")
        self.assertTrue(cache.add(key, 1, timeout=60))
        self.assertEqual(cache.incr(key), 2)

    def test_default_cache_scope_resets_only_portal_counter_namespace(self):
        self.assert_scoped_counters()

    @override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "KEY_PREFIX": "override-test"}})
    def test_overridden_cache_preserves_targeted_isolation(self):
        self.assert_scoped_counters()


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    PORTAL_LOGIN_ATTEMPTS=3, PORTAL_LOGIN_WINDOW_SECONDS=60,
    PORTAL_LOGIN_DIRECT_PEER_ATTEMPTS=0,
)
class PortalCounterIsolationIntegrationTests(TestCase):
    def test_real_login_throttle_remains_active_with_cache_override(self):
        self.addCleanup(cache.clear)
        path = "/superadmin/login/"
        details = {"email": "isolation-fixture@example.test", "password": "incorrect-password"}
        for _ in range(3):
            self.assertEqual(self.client.post(path, details).status_code, 200)
        self.assertEqual(self.client.post(path, details).status_code, 429)
        begin_portal_login_test_scope()
        self.assertEqual(self.client.post(path, details).status_code, 200)
