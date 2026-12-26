"""Keep native login rate counters test-local without disabling enforcement."""
import unittest
from unittest.mock import patch
from uuid import uuid4

from django.core.cache.backends.locmem import LocMemCache
from django.test.runner import DiscoverRunner, ParallelTestSuite, RemoteTestResult, RemoteTestRunner


_portal_scope = uuid4().hex
_original_make_key = LocMemCache.make_key


def begin_portal_login_test_scope():
    global _portal_scope
    _portal_scope = uuid4().hex


def _isolated_make_key(self, key, version=None):
    # Scope only raw native portal counters. Keep the cache's own key prefix,
    # version and configured key function for all keys (including overrides).
    if isinstance(key, str) and key.startswith("portal-login:v1:"):
        key = f"{_portal_scope}:{key}"
    return _original_make_key(self, key, version=version)


class _PortalScopeResultMixin:
    def startTest(self, test):
        # unittest invokes this before each individual test's setUp.
        # Patch the test-only LocMem backend, not settings KEY_FUNCTION:
        # override_settings(CACHES=...) can replace cache instances mid-test.
        self._previous_portal_scope = _portal_scope
        begin_portal_login_test_scope()
        self._portal_cache_patch = patch.object(LocMemCache, "make_key", _isolated_make_key)
        self._portal_cache_patch.start()
        try:
            return super().startTest(test)
        except BaseException:
            self._restore_portal_cache()
            raise

    def _restore_portal_cache(self):
        global _portal_scope
        self._portal_cache_patch.stop()
        _portal_scope = self._previous_portal_scope

    def stopTest(self, test):
        try:
            return super().stopTest(test)
        finally:
            self._restore_portal_cache()


class _ScopedRemoteResult(_PortalScopeResultMixin, RemoteTestResult):
    pass


class _ScopedRemoteRunner(RemoteTestRunner):
    resultclass = _ScopedRemoteResult


class _ScopedParallelSuite(ParallelTestSuite):
    runner_class = _ScopedRemoteRunner


class PortalCacheIsolatedRunner(DiscoverRunner):
    parallel_test_suite = _ScopedParallelSuite

    def get_resultclass(self):
        # Preserve Django's debug-SQL/PDB result classes when enabled.
        result_class = super().get_resultclass() or unittest.TextTestResult
        return type("PortalScopeResult", (_PortalScopeResultMixin, result_class), {})
