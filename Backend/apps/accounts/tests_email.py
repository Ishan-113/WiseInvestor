"""Tests for Gmail SMTP configuration loading, sender selection, error handling, and OTP email delivery."""
import importlib
import os
import smtplib
import tempfile
from pathlib import Path
from unittest.mock import patch

import environ
from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.constants import OTPPurpose
from apps.accounts.models import User
from apps.accounts.tasks import send_otp_email_task


class SMTPConfigLoadingTests(SimpleTestCase):
    """Verify `.env` parsing and Gmail SMTP configuration conventions in `config.settings.base`."""

    def test_gmail_smtp_env_conventions_load_tls_and_strip_app_password_spaces(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / ".env"
            env_path.write_text(
                "\n".join(
                    [
                        "EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend",
                        "EMAIL_HOST=smtp.gmail.com",
                        "EMAIL_PORT=587",
                        "EMAIL_USE_TLS=True",
                        "EMAIL_USE_SSL=False",
                        "EMAIL_HOST_USER=new-sender@example.com",
                        "EMAIL_HOST_PASSWORD=abcd efgh ijkl mnop",
                        "DEFAULT_FROM_EMAIL=WiseInvestor <new-sender@example.com>",
                        "EMAIL_TIMEOUT=15",
                    ]
                ),
                encoding="utf-8",
            )

            env_override = {
                "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
                "EMAIL_HOST": "smtp.gmail.com",
                "EMAIL_PORT": "587",
                "EMAIL_USE_TLS": "True",
                "EMAIL_USE_SSL": "False",
                "EMAIL_HOST_USER": "new-sender@example.com",
                "EMAIL_HOST_PASSWORD": "abcd efgh ijkl mnop",
                "DEFAULT_FROM_EMAIL": "WiseInvestor <new-sender@example.com>",
                "EMAIL_TIMEOUT": "15",
            }
            with patch.dict(os.environ, env_override, clear=False):
                import config.settings.base as base_settings

                reloaded = importlib.reload(base_settings)
                try:
                    self.assertEqual(
                        reloaded.EMAIL_BACKEND,
                        "django.core.mail.backends.smtp.EmailBackend",
                    )
                    self.assertEqual(reloaded.EMAIL_HOST, "smtp.gmail.com")
                    self.assertEqual(reloaded.EMAIL_PORT, 587)
                    self.assertTrue(reloaded.EMAIL_USE_TLS)
                    self.assertFalse(reloaded.EMAIL_USE_SSL)
                    self.assertEqual(reloaded.EMAIL_HOST_USER, "new-sender@example.com")
                    self.assertEqual(reloaded.EMAIL_HOST_PASSWORD, "abcdefghijklmnop")
                    self.assertEqual(
                        reloaded.DEFAULT_FROM_EMAIL,
                        "WiseInvestor <new-sender@example.com>",
                    )
                    self.assertEqual(reloaded.EMAIL_TIMEOUT, 15)
                finally:
                    importlib.reload(base_settings)

    def test_blank_default_from_email_falls_back_to_email_host_user(self):
        env_override = {
            "EMAIL_HOST": "smtp.gmail.com",
            "EMAIL_HOST_USER": "sender-fallback@example.com",
            "EMAIL_HOST_PASSWORD": "abcd efgh ijkl mnop",
            "DEFAULT_FROM_EMAIL": "",
        }
        with patch.dict(os.environ, env_override, clear=False):
            import config.settings.base as base_settings

            reloaded = importlib.reload(base_settings)
            try:
                self.assertEqual(
                    reloaded.DEFAULT_FROM_EMAIL, "sender-fallback@example.com"
                )
            finally:
                importlib.reload(base_settings)

    def test_environ_reads_ssl_disabled_boolean_from_env_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / ".env"
            env_path.write_text(
                "EMAIL_USE_TLS=True\nEMAIL_USE_SSL=False\n", encoding="utf-8"
            )
            test_env = environ.Env(
                EMAIL_USE_TLS=(bool, False),
                EMAIL_USE_SSL=(bool, True),
            )
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("EMAIL_USE_TLS", None)
                os.environ.pop("EMAIL_USE_SSL", None)
                test_env.read_env(str(env_path))
                self.assertTrue(test_env.bool("EMAIL_USE_TLS"))
                self.assertFalse(test_env.bool("EMAIL_USE_SSL"))


@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_HOST="smtp.gmail.com",
    EMAIL_PORT=587,
    EMAIL_USE_TLS=True,
    EMAIL_USE_SSL=False,
    EMAIL_HOST_USER="otp-sender@example.com",
    EMAIL_HOST_PASSWORD="testapppassword1",
    DEFAULT_FROM_EMAIL="WiseInvestor <otp-sender@example.com>",
)
class OTPEmailTaskTests(SimpleTestCase):
    """Verify OTP email rendering, sender selection, and SMTP failure propagation."""

    def setUp(self):
        mail.outbox = []

    def test_sender_address_selection_uses_default_from_and_host_user_fallback(self):
        result = send_otp_email_task.delay(
            email="recipient@example.com",
            otp="123456",
            purpose=OTPPurpose.LOGIN_OTP,
            user_name="Investor",
        ).get()
        self.assertEqual(result, {"delivered": True, "purpose": OTPPurpose.LOGIN_OTP})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].from_email, "WiseInvestor <otp-sender@example.com>"
        )

        with override_settings(
            DEFAULT_FROM_EMAIL="",
            EMAIL_HOST_USER="direct-sender@example.com",
        ):
            send_otp_email_task.delay(
                email="recipient@example.com",
                otp="654321",
                purpose=OTPPurpose.LOGIN_OTP,
                user_name="Investor",
            ).get()
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[1].from_email, "direct-sender@example.com")

    def test_otp_email_delivery_success_across_purposes_never_logs_otp_or_password(self):
        purposes = [
            (OTPPurpose.REGISTER_VERIFY, "Verify your WiseInvestor account"),
            (OTPPurpose.LOGIN_OTP, "Your WiseInvestor sign-in OTP"),
            (OTPPurpose.PASSWORD_RESET, "Reset your WiseInvestor password"),
        ]
        for idx, (purpose, expected_subject) in enumerate(purposes):
            otp_code = f"48291{idx}"
            with self.subTest(purpose=purpose):
                with self.assertLogs("apps.accounts.tasks", level="INFO") as logs:
                    result = send_otp_email_task.delay(
                        email="investor.user@example.com",
                        otp=otp_code,
                        purpose=purpose,
                        user_name="Aarav",
                    ).get()

                self.assertTrue(result["delivered"])
                msg = mail.outbox[-1]
                self.assertEqual(msg.subject, expected_subject)
                self.assertEqual(msg.to, ["investor.user@example.com"])
                self.assertEqual(msg.from_email, "WiseInvestor <otp-sender@example.com>")
                self.assertIn(otp_code, msg.body)
                self.assertTrue(msg.alternatives)
                self.assertEqual(msg.alternatives[0][1], "text/html")
                self.assertIn(otp_code, msg.alternatives[0][0])

                joined_logs = "\n".join(logs.output)
                self.assertNotIn(otp_code, joined_logs)
                self.assertNotIn("testapppassword1", joined_logs)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    @patch("apps.accounts.tasks.EmailMultiAlternatives.send")
    def test_smtp_authentication_failure_logs_safely_and_propagates(self, mock_send):
        mock_send.side_effect = smtplib.SMTPAuthenticationError(
            535, b"5.7.8 Username and Password not accepted."
        )

        with self.assertLogs("apps.accounts.tasks", level="ERROR") as logs:
            with self.assertRaises(smtplib.SMTPAuthenticationError):
                send_otp_email_task.delay(
                    email="investor.user@example.com",
                    otp="918273",
                    purpose=OTPPurpose.LOGIN_OTP,
                    user_name="Aarav",
                ).get()

        joined_logs = "\n".join(logs.output)
        self.assertIn("SMTPAuthenticationError", joined_logs)
        self.assertNotIn("testapppassword1", joined_logs)
        self.assertNotIn("918273", joined_logs)
        mock_send.assert_called_once_with(fail_silently=False)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    @patch("celery.app.task.Task.retry", side_effect=lambda exc=None, **kw: (_ for _ in ()).throw(exc))
    @patch("apps.accounts.tasks.EmailMultiAlternatives.send")
    def test_smtp_connection_failure_logs_safely_and_propagates(self, mock_send, _mock_retry):
        mock_send.side_effect = smtplib.SMTPConnectError(421, b"Service not available")

        with self.assertLogs("apps.accounts.tasks", level="ERROR") as logs:
            with self.assertRaises(smtplib.SMTPConnectError):
                send_otp_email_task.delay(
                    email="investor.user@example.com",
                    otp="374859",
                    purpose=OTPPurpose.REGISTER_VERIFY,
                    user_name="Aarav",
                ).get()

        joined_logs = "\n".join(logs.output)
        self.assertIn("SMTPConnectError", joined_logs)
        self.assertNotIn("testapppassword1", joined_logs)
        self.assertNotIn("374859", joined_logs)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    @patch("apps.accounts.tasks.EmailMultiAlternatives.send", return_value=0)
    def test_zero_sent_messages_raises_instead_of_returning_success(self, _mock_send):
        with self.assertRaises(smtplib.SMTPException):
            send_otp_email_task.delay(
                email="investor.user@example.com",
                otp="112233",
                purpose=OTPPurpose.PASSWORD_RESET,
                user_name="Aarav",
            ).get()

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    def test_invalid_gmail_smtp_settings_raise_value_error(self):
        with override_settings(EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD=""):
            with self.assertRaises(ValueError):
                send_otp_email_task.delay("a@example.com", "123456", OTPPurpose.LOGIN_OTP).get()

        with override_settings(EMAIL_HOST_PASSWORD="short"):
            with self.assertRaises(ValueError):
                send_otp_email_task.delay("a@example.com", "123456", OTPPurpose.LOGIN_OTP).get()

        with override_settings(EMAIL_USE_TLS=True, EMAIL_USE_SSL=True):
            with self.assertRaises(ValueError):
                send_otp_email_task.delay("a@example.com", "123456", OTPPurpose.LOGIN_OTP).get()


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_HOST="smtp.gmail.com",
    EMAIL_PORT=587,
    EMAIL_USE_TLS=True,
    EMAIL_USE_SSL=False,
    EMAIL_HOST_USER="configured-sender@example.com",
    EMAIL_HOST_PASSWORD="testapppassword1",
    DEFAULT_FROM_EMAIL="WiseInvestor <configured-sender@example.com>",
)
class OTPEmailWorkflowRegressionTests(TestCase):
    """End-to-end regression tests for registration, login, resend, and password-reset OTP emails."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        mail.outbox = []
        self.client = APIClient()

    def _extract_otp(self, message) -> str:
        lines = [line.strip() for line in message.body.splitlines()]
        return next(line for line in lines if line.isdigit() and len(line) == 6)

    def test_all_otp_workflows_send_from_configured_sender(self):
        from apps.organizations.models import Organization

        org = Organization.objects.create(
            name="Wise Advisory",
            slug="wise-advisory",
            code="WISE_ADV",
            is_active=True,
        )

        # 1. Registration OTP
        with self.captureOnCommitCallbacks(execute=True):
            reg_res = self.client.post(
                reverse("accounts:register"),
                {
                    "first_name": "Meera",
                    "last_name": "Nair",
                    "email": "meera.nair@example.com",
                    "password": "StrongPassword!123",
                    "confirm_password": "StrongPassword!123",
                    "organization_slug": org.slug,
                },
                format="json",
            )
        self.assertEqual(reg_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].from_email,
            "WiseInvestor <configured-sender@example.com>",
        )

        # Clear cooldown cache and test resend-otp before verifying registration
        from django.core.cache import cache

        from apps.accounts.identity import otp_identity
        from apps.accounts.models import User
        from apps.accounts.otp import _cooldown_key
        scoped_user = User.objects.get(email="meera.nair@example.com")
        cache.delete(_cooldown_key(OTPPurpose.REGISTER_VERIFY, otp_identity(scoped_user)))
        resend_res = self.client.post(
            reverse("accounts:resend-otp"),
            {"email": "meera.nair@example.com", "purpose": OTPPurpose.REGISTER_VERIFY},
            format="json",
        )
        self.assertEqual(resend_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            mail.outbox[1].from_email,
            "WiseInvestor <configured-sender@example.com>",
        )

        reg_otp = self._extract_otp(mail.outbox[1])
        verify_res = self.client.post(
            reverse("accounts:verify-otp"),
            {"email": "meera.nair@example.com", "otp": reg_otp},
            format="json",
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertIn("access", verify_res.data["data"]["tokens"])

        # 2. Login OTP
        login_otp_req = self.client.post(
            reverse("accounts:login"),
            {"email": "meera.nair@example.com", "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(login_otp_req.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(
            mail.outbox[2].from_email,
            "WiseInvestor <configured-sender@example.com>",
        )

        login_otp = self._extract_otp(mail.outbox[2])
        login_otp_verify = self.client.post(
            reverse("accounts:login-otp-verify"),
            {"email": "meera.nair@example.com", "otp": login_otp,
             "challenge": login_otp_req.data["data"]["challenge"]},
            format="json",
        )
        self.assertEqual(login_otp_verify.status_code, status.HTTP_200_OK)
        self.assertIn("access", login_otp_verify.data["data"]["tokens"])

        # 3. Password Reset OTP
        reset_req = self.client.post(
            reverse("accounts:password-reset-request"),
            {"email": "meera.nair@example.com"},
            format="json",
        )
        self.assertEqual(reset_req.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 4)
        self.assertEqual(
            mail.outbox[3].from_email,
            "WiseInvestor <configured-sender@example.com>",
        )

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    @patch("apps.accounts.tasks.EmailMultiAlternatives.send")
    def test_login_otp_endpoint_surfaces_error_when_smtp_auth_fails(self, mock_send):
        User.objects.create_user(
            email="smtpfail@example.com",
            password="StrongPassword!123",
            first_name="Smtp",
            is_verified=True,
            is_active=True,
        )
        mock_send.side_effect = smtplib.SMTPAuthenticationError(
            535, b"5.7.8 Username and Password not accepted."
        )

        res = self.client.post(
            reverse("accounts:login"),
            {"email": "smtpfail@example.com", "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertFalse(res.data["success"])
        self.assertEqual(res.data["error"]["code"], "INTERNAL_SERVER_ERROR")
        self.assertNotIn("testapppassword1", str(res.data))
