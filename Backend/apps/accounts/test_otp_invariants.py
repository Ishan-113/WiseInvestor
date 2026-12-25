"""Offline OTP policy invariants with controlled time and mocked Redis only."""
import json
import time
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from apps.accounts.constants import OTPPurpose
from apps.accounts.otp import _otp_key, create_otp, invalidate_otp, verify_otp
from common.exceptions import RateLimitExceededError, ValidationError
from common.utilities import hash_otp


@override_settings(OTP_USE_DJANGO_CACHE=True, OTP_EXPIRY_SECONDS=300,
                   OTP_RESEND_COOLDOWN_SECONDS=60, OTP_MAX_ATTEMPTS=5)
class OTPPolicyInvariantTests(SimpleTestCase):
    PURPOSES = (OTPPurpose.REGISTER_VERIFY, OTPPurpose.LOGIN_OTP, OTPPurpose.PASSWORD_RESET)
    identities = ("same@example.test|tenant:11|user:101", "same@example.test|tenant:22|user:202")

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_identity_purpose_binding_cooldown_and_replay_matrix(self):
        first, second = self.identities
        for purpose in self.PURPOSES:
            for binding in (None, "synthetic-original-challenge"):
                with self.subTest(purpose=purpose, binding=binding):
                    for identity in self.identities:
                        for purpose_to_clear in self.PURPOSES:
                            invalidate_otp(identity, purpose_to_clear)
                    with patch("apps.accounts.otp.generate_numeric_otp", side_effect=["321987", "987321"]):
                        first_code, seconds = create_otp(first, purpose, binding=binding)
                        second_code, _ = create_otp(second, purpose, binding=binding)
                    self.assertEqual(seconds, 300)
                    with self.assertRaises(RateLimitExceededError) as blocked:
                        create_otp(first, purpose, binding=binding)
                    self.assertEqual(blocked.exception.code, "OTP_COOLDOWN")
                    for other_purpose in (p for p in self.PURPOSES if p != purpose):
                        with self.assertRaises(ValidationError) as wrong_purpose:
                            verify_otp(first, other_purpose, first_code, binding=binding)
                        self.assertEqual(wrong_purpose.exception.code, "OTP_EXPIRED")
                    with self.assertRaises(ValidationError) as wrong_identity:
                        verify_otp(second, purpose, first_code, binding=binding)
                    self.assertEqual(wrong_identity.exception.code, "INVALID_OTP")
                    with self.assertRaises(ValidationError) as wrong_binding:
                        verify_otp(first, purpose, first_code, binding="synthetic-unrelated-challenge")
                    self.assertEqual(wrong_binding.exception.code, "LOGIN_CHALLENGE_EXPIRED")
                    self.assertTrue(verify_otp(first, purpose, first_code, binding=binding))
                    self.assertTrue(verify_otp(second, purpose, second_code, binding=binding))
                    with self.assertRaises(ValidationError) as replay:
                        verify_otp(first, purpose, first_code, binding=binding)
                    self.assertEqual(replay.exception.code, "OTP_EXPIRED")

    def test_failed_guesses_never_extend_original_expiration(self):
        identity = self.identities[0]
        start = time.time()
        for purpose in self.PURPOSES:
            with self.subTest(purpose=purpose):
                with patch("time.time", return_value=start):
                    code, expires = create_otp(identity, purpose)
                wrong = "000000" if code != "000000" else "999999"
                with patch("time.time", return_value=start + expires - 1):
                    with self.assertRaises(ValidationError) as rejected:
                        verify_otp(identity, purpose, wrong)
                    self.assertEqual(rejected.exception.code, "INVALID_OTP")
                for current_time in (start + expires, start + expires + 1):
                    with patch("time.time", return_value=current_time):
                        with self.assertRaises(ValidationError) as expired:
                            verify_otp(identity, purpose, code)
                        self.assertEqual(expired.exception.code, "OTP_EXPIRED")

    def test_legacy_cached_payload_preserves_original_deadline(self):
        identity = self.identities[0]
        purpose = OTPPurpose.LOGIN_OTP
        start = time.time()
        payload = {
            "otp_hash": hash_otp("321987", purpose, identity), "binding": "legacy-challenge",
            "attempts": 0, "max_attempts": 5,
            "created_at": datetime.fromtimestamp(start, timezone.utc).isoformat(),
        }
        with patch("time.time", return_value=start):
            cache.set(_otp_key(purpose, identity), json.dumps(payload), timeout=300)
        with patch("time.time", return_value=start + 299):
            with self.assertRaises(ValidationError) as wrong:
                verify_otp(identity, purpose, "000000", binding="legacy-challenge")
            self.assertEqual(wrong.exception.code, "INVALID_OTP")
        with patch("time.time", return_value=start + 301):
            with self.assertRaises(ValidationError) as expired:
                verify_otp(identity, purpose, "321987", binding="legacy-challenge")
            self.assertEqual(expired.exception.code, "OTP_EXPIRED")

    @override_settings(OTP_USE_DJANGO_CACHE=False)
    def test_redis_subsecond_remaining_ttl_is_not_reset_after_failed_guess(self):
        identity = self.identities[0]
        purpose = OTPPurpose.LOGIN_OTP
        pipe = MagicMock()
        pipe.__enter__.return_value = pipe
        pipe.get.return_value = json.dumps({
            "otp_hash": hash_otp("321987", purpose, identity), "binding": None,
            "attempts": 1, "max_attempts": 5,
        })
        # An OTP has 100ms remaining: Redis rounds TTL in whole seconds down
        # to zero, but PTTL preserves the true remaining expiration.
        pipe.ttl.return_value = 0
        pipe.pttl.return_value = 100
        fake_redis = MagicMock()
        fake_redis.pipeline.return_value = pipe
        with patch("apps.accounts.otp.get_otp_redis_client", return_value=fake_redis):
            with self.assertRaises(ValidationError) as exc:
                verify_otp(identity, purpose, "000000")
        self.assertEqual(exc.exception.code, "INVALID_OTP")
        pipe.pttl.assert_called_once()
        self.assertTrue(pipe.set.call_args.kwargs.get("keepttl"))
        self.assertNotIn("ex", pipe.set.call_args.kwargs)
        self.assertNotIn("px", pipe.set.call_args.kwargs)

    @override_settings(OTP_USE_DJANGO_CACHE=False)
    def test_redis_expired_persistent_and_binding_matrix(self):
        identity = self.identities[0]
        purpose = OTPPurpose.LOGIN_OTP
        for remaining_ms, binding, expected in (
            (0, "challenge", "OTP_EXPIRED"),
            (-1, "challenge", "OTP_EXPIRED"),
            (-2, "challenge", "OTP_EXPIRED"),
            (100, "wrong-challenge", "LOGIN_CHALLENGE_EXPIRED"),
            (100, "challenge", "accepted"),
        ):
            with self.subTest(remaining_ms=remaining_ms, binding=binding):
                pipe = MagicMock()
                pipe.__enter__.return_value = pipe
                pipe.get.return_value = json.dumps({
                    "otp_hash": hash_otp("321987", purpose, identity), "binding": "challenge",
                    "attempts": 0, "max_attempts": 5,
                })
                pipe.pttl.return_value = remaining_ms
                fake_redis = MagicMock()
                fake_redis.pipeline.return_value = pipe
                with patch("apps.accounts.otp.get_otp_redis_client", return_value=fake_redis):
                    if expected == "accepted":
                        self.assertTrue(verify_otp(identity, purpose, "321987", binding=binding))
                        self.assertEqual(len(pipe.delete.call_args.args), 2)
                    else:
                        with self.assertRaises(ValidationError) as exc:
                            verify_otp(identity, purpose, "321987", binding=binding)
                        self.assertEqual(exc.exception.code, expected)
                        if remaining_ms <= 0:
                            self.assertEqual(len(pipe.delete.call_args.args), 1)
                        else:
                            pipe.delete.assert_not_called()
                pipe.set.assert_not_called()
