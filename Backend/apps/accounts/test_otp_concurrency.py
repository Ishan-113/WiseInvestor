from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import redis
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from apps.accounts.constants import OTPPurpose
from apps.accounts.otp import create_otp, invalidate_otp, verify_otp
from common.exceptions import RateLimitExceededError


class OTPConcurrencyTests(SimpleTestCase):
    @override_settings(OTP_USE_DJANGO_CACHE=True)
    def test_simultaneous_requests_can_issue_only_one_code(self):
        email = "otp-concurrency@example.test"
        purpose = OTPPurpose.LOGIN_OTP
        invalidate_otp(email, purpose)
        barrier = Barrier(2)

        def synchronize_old_read(*args, **kwargs):
            value = cache.get(*args, **kwargs)
            if "otp_cooldown" in args[0]:
                barrier.wait(timeout=5)
            return value

        def request_code(_):
            try:
                code, _ = create_otp(email, purpose)
                return ("issued", code)
            except RateLimitExceededError as exc:
                return (exc.code, None)

        # Force the old check-then-write implementation to see two empty reads.
        # The new atomic cache.add path shares the same synthetic LocMem cache.
        wrapped_cache = SimpleNamespace(get=synchronize_old_read, set=cache.set, add=cache.add)
        try:
            with patch("apps.accounts.otp.cache", wrapped_cache), ThreadPoolExecutor(max_workers=2) as executor:
                outcomes = list(executor.map(request_code, range(2)))
            self.assertEqual(sorted(result for result, _ in outcomes), ["OTP_COOLDOWN", "issued"])
            issued = next(code for result, code in outcomes if result == "issued")
            self.assertTrue(verify_otp(email, purpose, issued))
        finally:
            invalidate_otp(email, purpose)

    @override_settings(OTP_USE_DJANGO_CACHE=False)
    def test_redis_concurrent_reservation_returns_cooldown(self):
        pipe = MagicMock()
        pipe.__enter__.return_value = pipe
        pipe.ttl.side_effect = [-2, 59]
        pipe.execute.side_effect = redis.WatchError()
        client = MagicMock()
        client.pipeline.return_value = pipe
        client.ttl.return_value = -2
        with patch("apps.accounts.otp.get_otp_redis_client", return_value=client):
            with self.assertRaises(RateLimitExceededError) as raised:
                create_otp("redis-concurrency@example.test", OTPPurpose.LOGIN_OTP)
        self.assertEqual(raised.exception.code, "OTP_COOLDOWN")
        self.assertEqual(pipe.watch.call_count, 2)
        self.assertEqual(pipe.execute.call_count, 1)
        self.assertEqual(pipe.multi.call_count, 1)

    @override_settings(OTP_USE_DJANGO_CACHE=False)
    def test_redis_first_request_stores_otp_and_cooldown_together(self):
        pipe = MagicMock()
        pipe.__enter__.return_value = pipe
        pipe.ttl.return_value = -2
        client = MagicMock()
        client.pipeline.return_value = pipe
        with patch("apps.accounts.otp.get_otp_redis_client", return_value=client):
            code, expiry = create_otp("redis-first@example.test", OTPPurpose.LOGIN_OTP)
        self.assertTrue(code.isdigit())
        self.assertGreater(expiry, 0)
        pipe.watch.assert_called_once()
        pipe.multi.assert_called_once()
        pipe.execute.assert_called_once()
        self.assertEqual(pipe.set.call_count, 2)
