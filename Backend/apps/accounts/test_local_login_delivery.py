import threading
import time
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.accounts import local_login_delivery
from common.exceptions import WiseInvestorError


@override_settings(
    SETTINGS_MODULE="config.settings.dev", DEBUG=True,
    OTP_USE_DJANGO_CACHE=True, CELERY_TASK_ALWAYS_EAGER=True,
    EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class LocalLoginDeliveryTests(APITestCase):
    email = "otp-latency-fixture@example.test"
    password = "FixturePassphrase!123"

    def setUp(self):
        cache.clear()
        User.objects.create_user(email=self.email, password=self.password, is_verified=True)

    def login(self):
        return self.client.post(reverse("accounts:login"),
            {"email": self.email, "password": self.password}, format="json")

    def status(self, challenge, email=None):
        return self.client.post(reverse("accounts:login-otp-status"),
            {"email": email or self.email, "challenge": challenge}, format="json")

    def wait_status(self, challenge, wanted):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            status = local_login_delivery.status(challenge)
            if status == wanted:
                return
            time.sleep(0.01)
        self.fail(f"Expected {wanted}, got {local_login_delivery.status(challenge)}")

    @patch("apps.accounts.otp.generate_numeric_otp", return_value="654321")
    @patch("apps.accounts.local_login_delivery.send_otp_email_task.run")
    def test_password_step_returns_while_mocked_smtp_is_still_blocked(self, send, _otp):
        started, unblock = threading.Event(), threading.Event()

        def slow_mail(**_kwargs):
            started.set()
            if not unblock.wait(timeout=6):
                raise RuntimeError("fixture timed out")
            return {"delivered": True}

        send.side_effect = slow_mail
        try:
            before = time.monotonic()
            response = self.login()
            elapsed = time.monotonic() - before
            self.assertEqual(response.status_code, 200, response.data)
            data = response.data["data"]
            challenge = data["challenge"]
            self.assertEqual(data["delivery_status"], "queued")
            self.assertNotIn("tokens", data)
            self.assertTrue(started.wait(2))
            self.assertLess(elapsed, 4, "Password step must not wait for SMTP fixture")
            self.assertEqual(self.status(challenge).data["data"]["delivery_status"], "queued")
            self.assertEqual(self.status(challenge, "wrong@example.test").status_code, 401)
            print(f"Local fixture password HTTP response {elapsed:.3f}s with SMTP still blocked")
        finally:
            unblock.set()
        self.wait_status(challenge, "sent")
        self.assertEqual(self.status(challenge).data["data"]["delivery_status"], "sent")
        done = self.client.post(reverse("accounts:login-otp-verify"), {
            "email": self.email, "challenge": challenge, "otp": "654321",
        }, format="json")
        self.assertEqual(done.status_code, 200, done.data)

    @patch("apps.accounts.local_login_delivery.send_otp_email_task.run", side_effect=TimeoutError)
    def test_failed_delivery_reports_failure_and_preserves_resend_cooldown(self, _send):
        result = self.login()
        self.assertEqual(result.status_code, 200)
        challenge = result.data["data"]["challenge"]
        self.wait_status(challenge, "failed")
        self.assertEqual(self.status(challenge).data["data"]["delivery_status"], "failed")
        resend = self.client.post(reverse("accounts:login-otp-request"), {
            "email": self.email, "challenge": challenge,
        }, format="json")
        self.assertEqual(resend.status_code, 429)

    @patch("apps.accounts.local_login_delivery.reserve", side_effect=WiseInvestorError(
        message="busy", code="OTP_DELIVERY_BUSY", status_code=503))
    @patch("apps.accounts.services.create_otp")
    def test_full_queue_fails_before_creating_otp(self, create, _reserve):
        self.assertEqual(self.login().status_code, 503)
        create.assert_not_called()
