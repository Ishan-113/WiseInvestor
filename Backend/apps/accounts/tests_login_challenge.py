from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.organizations.models import Organization


@override_settings(OTP_USE_DJANGO_CACHE=True, CELERY_TASK_ALWAYS_EAGER=True,
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class LoginChallengeTests(APITestCase):
    password = "SafePassphrase!9582"

    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(name="Signup", slug="signup", code="SIGNUP")
        self.email = "signup@example.com"

    def code(self):
        return next(line.strip() for line in mail.outbox[-1].body.splitlines()
                    if line.strip().isdigit() and len(line.strip()) == 6)

    def post_auth(self, name, data):
        return self.client.post(reverse("accounts:" + name), data, format="json")

    def test_password_then_email_code_and_no_passwordless_alternative(self):
        User.objects.create_user(email=self.email, password=self.password, is_verified=True)
        result = self.post_auth("login", {"email": self.email, "password": self.password})
        self.assertEqual(result.status_code, 200)
        challenge = result.data["data"]
        self.assertNotIn("tokens", challenge)
        self.assertEqual(len(mail.outbox), 1)
        code = self.code()
        self.assertGreaterEqual(self.post_auth("login-otp-request", {"email": self.email}).status_code, 400)
        self.assertGreaterEqual(self.post_auth("login-otp-verify",
            {"email": self.email, "otp": code}).status_code, 400)
        self.assertGreaterEqual(self.post_auth("resend-otp",
            {"email": self.email, "purpose": "LOGIN_OTP"}).status_code, 400)
        self.assertGreaterEqual(self.post_auth("verify-otp",
            {"email": self.email, "otp": code, "purpose": "LOGIN_OTP"}).status_code, 400)
        payload = {"email": self.email, "challenge": challenge["challenge"], "otp": code}
        done = self.post_auth("login-otp-verify", payload)
        self.assertEqual(done.status_code, 200, done.data)
        self.assertIn("access", done.data["data"]["tokens"])
        self.assertGreaterEqual(self.post_auth("login-otp-verify", payload).status_code, 400)

    @override_settings(OTP_RESEND_COOLDOWN_SECONDS=0)
    @patch("apps.accounts.otp.generate_numeric_otp", side_effect=["173839", "321964"])
    def test_retry_pending_signup_without_deleting_account(self, _generate):
        data = {"email": self.email, "first_name": "First", "password": self.password,
                "confirm_password": self.password, "organization_slug": self.org.slug}
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.post_auth("register", data).status_code, 201)
        pending = User.objects.get(email=self.email)
        old_code = self.code()
        with self.captureOnCommitCallbacks(execute=True):
            again = self.post_auth("register", {**data, "first_name": "Updated"})
        self.assertEqual(again.status_code, 201, again.data)
        pending.refresh_from_db()
        self.assertEqual(pending.first_name, "Updated")
        self.assertFalse(pending.is_verified)
        self.assertEqual(self.post_auth("verify-otp",
            {"email": self.email, "otp": old_code}).status_code, 400)
        self.assertEqual(self.post_auth("verify-otp",
            {"email": self.email, "otp": self.code()}).status_code, 200)
        self.assertEqual(self.post_auth("register", data).status_code, 409)

    def test_password_change_invalidates_outstanding_login_challenge(self):
        user = User.objects.create_user(email=self.email, password=self.password, is_verified=True)
        result = self.post_auth("login", {"email": self.email, "password": self.password})
        self.assertEqual(result.status_code, 200)
        user.set_password("NewPassword!19631")
        user.save(update_fields=["password"])
        result = self.post_auth("login-otp-verify",
            {"email": self.email, "challenge": result.data["data"]["challenge"], "otp": self.code()})
        self.assertEqual(result.status_code, 401)
