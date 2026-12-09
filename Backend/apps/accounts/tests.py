"""Test suite covering accounts auth flows, OTP policy, Google OAuth2, RBAC, and encryption."""
from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.constants import OTPPurpose
from apps.accounts.models import AuthProvider, Role, User
from apps.accounts.otp import create_otp, verify_otp
from apps.accounts.services import assign_role
from common.exceptions import RateLimitExceededError, ValidationError
from common.utilities import decrypt_secret, encrypt_secret, rotate_secret_envelope


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        }
    },
    CELERY_TASK_ALWAYS_EAGER=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    GOOGLE_OAUTH_CLIENT_IDS=["test-client-id.apps.googleusercontent.com"],
)
class AccountsAuthTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.client = APIClient()

    def test_register_verify_otp_and_login_flow(self):
        register_url = reverse("accounts:register")
        payload = {
            "first_name": "Aarav",
            "last_name": "Sharma",
            "email": "Aarav.Sharma@Example.com",
            "mobile": "+919876543210",
            "password": "StrongPassword!123",
            "confirm_password": "StrongPassword!123",
        }
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(register_url, payload, format="json")

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Verify your WiseInvestor account", mail.outbox[0].subject)

        user = User.objects.get(email="aarav.sharma@example.com")
        self.assertFalse(user.is_verified)
        self.assertFalse(user.is_active)

        # Unverified user cannot log in
        login_url = reverse("accounts:login")
        unverified_login = self.client.post(
            login_url,
            {"email": user.email, "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(unverified_login.status_code, status.HTTP_403_FORBIDDEN)

        # Extract 6-digit OTP from rendered plain-text email
        body_lines = [line.strip() for line in mail.outbox[0].body.splitlines()]
        otp_code = next(line for line in body_lines if line.isdigit() and len(line) == 6)

        # Verify OTP activates/verifies user and returns JWTs
        verify_url = reverse("accounts:verify-otp")
        verify_res = self.client.post(
            verify_url,
            {"email": user.email, "otp": otp_code},
            format="json",
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertIn("access", verify_res.data["data"]["tokens"])
        self.assertIn("refresh", verify_res.data["data"]["tokens"])

        user.refresh_from_db()
        self.assertTrue(user.is_verified)
        self.assertTrue(user.is_active)

        # OTP cannot be reused after successful verification
        reuse_res = self.client.post(
            verify_url,
            {"email": user.email, "otp": otp_code},
            format="json",
        )
        self.assertEqual(reuse_res.status_code, status.HTTP_409_CONFLICT)

        # Verified user can log in
        verified_login = self.client.post(
            login_url,
            {"email": user.email, "password": "StrongPassword!123"},
            format="json",
        )
        self.assertEqual(verified_login.status_code, status.HTTP_200_OK)
        self.assertIn("access", verified_login.data["data"]["tokens"])

    def test_otp_max_attempts_and_resend_cooldown(self):
        otp, _ = create_otp("lockout@example.com", OTPPurpose.LOGIN_OTP)

        # Immediate resend must trigger cooldown error
        with self.assertRaises(RateLimitExceededError):
            create_otp("lockout@example.com", OTPPurpose.LOGIN_OTP)

        # 4 wrong attempts raise ValidationError; 5th locks out
        for _ in range(4):
            with self.assertRaises(ValidationError):
                verify_otp("lockout@example.com", OTPPurpose.LOGIN_OTP, "000000")

        with self.assertRaises(RateLimitExceededError):
            verify_otp("lockout@example.com", OTPPurpose.LOGIN_OTP, "000000")

        # Even the previously valid OTP is now invalidated
        with self.assertRaises(ValidationError):
            verify_otp("lockout@example.com", OTPPurpose.LOGIN_OTP, otp)

    def test_otp_hashed_storage_expiry_and_cross_purpose_isolation(self):
        from django.core.cache import cache

        otp, expiry = create_otp("hashed@example.com", OTPPurpose.REGISTER_VERIFY)
        self.assertEqual(len(otp), 6)
        self.assertTrue(otp.isdigit())
        self.assertEqual(expiry, 300)

        raw_stored = cache.get("wiseinvestor:otp:REGISTER_VERIFY:hashed@example.com")
        self.assertIsNotNone(raw_stored)
        self.assertNotIn(otp, raw_stored)
        self.assertIn("otp_hash", raw_stored)

        with self.assertRaises(ValidationError):
            verify_otp("hashed@example.com", OTPPurpose.LOGIN_OTP, otp)

        cache.delete("wiseinvestor:otp:REGISTER_VERIFY:hashed@example.com")
        with self.assertRaises(ValidationError) as ctx:
            verify_otp("hashed@example.com", OTPPurpose.REGISTER_VERIFY, otp)
        self.assertEqual(ctx.exception.code, "OTP_EXPIRED")

    def test_resend_otp_endpoint_cooldown_and_login_and_reset_otp_flows(self):
        user = User.objects.create_user(
            email="otpflow@example.com",
            password="InitialPassword!123",
            first_name="Kavya",
            is_verified=True,
            is_active=True,
        )

        req_res = self.client.post(
            reverse("accounts:login-otp-request"),
            {"email": user.email},
            format="json",
        )
        self.assertEqual(req_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        login_otp = next(
            l.strip()
            for l in mail.outbox[0].body.splitlines()
            if l.strip().isdigit() and len(l.strip()) == 6
        )

        resend_cooldown = self.client.post(
            reverse("accounts:resend-otp"),
            {"email": user.email, "purpose": OTPPurpose.LOGIN_OTP},
            format="json",
        )
        self.assertEqual(resend_cooldown.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(resend_cooldown.data["error"]["code"], "OTP_COOLDOWN")

        ver_res = self.client.post(
            reverse("accounts:login-otp-verify"),
            {"email": user.email, "otp": login_otp},
            format="json",
        )
        self.assertEqual(ver_res.status_code, status.HTTP_200_OK)
        refresh_tok = ver_res.data["data"]["tokens"]["refresh"]

        pr_req = self.client.post(
            reverse("accounts:password-reset-request"),
            {"email": user.email},
            format="json",
        )
        self.assertEqual(pr_req.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 2)
        reset_otp = next(
            l.strip()
            for l in mail.outbox[1].body.splitlines()
            if l.strip().isdigit() and len(l.strip()) == 6
        )

        pr_conf = self.client.post(
            reverse("accounts:password-reset-confirm"),
            {
                "email": user.email,
                "otp": reset_otp,
                "new_password": "ResetPassword!456",
                "confirm_password": "ResetPassword!456",
            },
            format="json",
        )
        self.assertEqual(pr_conf.status_code, status.HTTP_200_OK)

        refresh_after_reset = self.client.post(
            reverse("accounts:token-refresh"),
            {"refresh": refresh_tok},
            format="json",
        )
        self.assertEqual(refresh_after_reset.status_code, status.HTTP_401_UNAUTHORIZED)

        login_new = self.client.post(
            reverse("accounts:login"),
            {"email": user.email, "password": "ResetPassword!456"},
            format="json",
        )
        self.assertEqual(login_new.status_code, status.HTTP_200_OK)

    @patch("apps.accounts.services.google_id_token.verify_oauth2_token")
    def test_google_oauth_creates_and_verifies_user(self, mock_verify):
        mock_verify.return_value = {
            "aud": "test-client-id.apps.googleusercontent.com",
            "iss": "https://accounts.google.com",
            "sub": "google-uid-99999",
            "email": "investor.google@gmail.com",
            "email_verified": True,
            "given_name": "Priya",
            "family_name": "Patel",
        }

        res = self.client.post(
            reverse("accounts:google-auth"),
            {"id_token": "fake-google-id-token"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data["data"]["is_new_user"])
        self.assertIn("access", res.data["data"]["tokens"])

        user = User.objects.get(email="investor.google@gmail.com")
        self.assertTrue(user.is_verified)
        self.assertEqual(user.auth_provider, AuthProvider.GOOGLE)
        self.assertIn(Role.RoleName.USER, user.get_role_names())

    def test_rbac_admin_endpoint_protection(self):
        regular = User.objects.create_user(
            email="user@example.com",
            password="StrongPassword!123",
            first_name="Regular",
            is_verified=True,
            is_active=True,
        )
        assign_role(regular, Role.RoleName.USER)

        admin = User.objects.create_user(
            email="admin@example.com",
            password="StrongPassword!123",
            first_name="Admin",
            is_verified=True,
            is_active=True,
        )
        assign_role(admin, Role.RoleName.ADMIN)

        roles_url = reverse("accounts:roles-list")

        self.client.force_authenticate(user=regular)
        res_user = self.client.get(roles_url)
        self.assertEqual(res_user.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=admin)
        res_admin = self.client.get(roles_url)
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)

    def test_envelope_encryption_roundtrip_and_rotation(self):
        from cryptography.fernet import Fernet

        key_v1 = Fernet.generate_key().decode()
        key_v2 = Fernet.generate_key().decode()

        with override_settings(ENCRYPTION_MASTER_KEY=key_v1, ENCRYPTION_FALLBACK_KEYS=[]):
            token = encrypt_secret("kite-access-token-secret")
            self.assertTrue(token.startswith("v1:"))
            self.assertEqual(decrypt_secret(token), "kite-access-token-secret")

        with override_settings(
            ENCRYPTION_MASTER_KEY=key_v2, ENCRYPTION_FALLBACK_KEYS=[key_v1]
        ):
            self.assertEqual(decrypt_secret(token), "kite-access-token-secret")
            rotated = rotate_secret_envelope(token)
            self.assertEqual(decrypt_secret(rotated), "kite-access-token-secret")

    def test_organization_membership_enforced_across_login_and_otp_flows(self):
        from apps.organizations.models import Organization, OrganizationMembership

        org_a = Organization.objects.create(
            name="Alpha Advisory",
            slug="alpha-advisory",
            code="ALPHA_ADV",
            is_active=True,
        )
        org_b = Organization.objects.create(
            name="Beta Advisory",
            slug="beta-advisory",
            code="BETA_ADV",
            is_active=True,
        )
        inactive_org = Organization.objects.create(
            name="Inactive Advisory",
            slug="inactive-advisory",
            code="INACTIVE_ADV",
            is_active=False,
        )
        user_role, _ = Role.objects.get_or_create(role_name=Role.RoleName.USER)

        member = User.objects.create_user(
            email="member@example.com",
            password="StrongPassword!123",
            first_name="Member",
            is_verified=True,
            is_active=True,
        )
        OrganizationMembership.objects.create(
            organization=org_a,
            user=member,
            role=user_role,
            is_active=True,
        )

        # Password login succeeds for member's own organization
        ok_login = self.client.post(
            reverse("accounts:login"),
            {
                "email": member.email,
                "password": "StrongPassword!123",
                "organization_slug": org_a.slug,
            },
            format="json",
        )
        self.assertEqual(ok_login.status_code, status.HTTP_200_OK)

        # Password login fails for another organization (does not auto-grant membership)
        wrong_org_login = self.client.post(
            reverse("accounts:login"),
            {
                "email": member.email,
                "password": "StrongPassword!123",
                "organization_slug": org_b.slug,
            },
            format="json",
        )
        self.assertEqual(wrong_org_login.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            wrong_org_login.data["error"]["code"],
            "ORGANIZATION_ACCESS_DENIED",
        )
        self.assertFalse(
            OrganizationMembership.objects.filter(
                organization=org_b, user=member
            ).exists()
        )

        # Inactive organization rejected
        inactive_login = self.client.post(
            reverse("accounts:login"),
            {
                "email": member.email,
                "password": "StrongPassword!123",
                "organization_slug": inactive_org.slug,
            },
            format="json",
        )
        self.assertEqual(inactive_login.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(inactive_login.data["error"]["code"], "ORGANIZATION_INACTIVE")

        # Login OTP verify also enforces organization membership
        otp_code, _ = create_otp(member.email, OTPPurpose.LOGIN_OTP)
        wrong_otp_login = self.client.post(
            reverse("accounts:login-otp-verify"),
            {
                "email": member.email,
                "otp": otp_code,
                "organization_slug": org_b.slug,
            },
            format="json",
        )
        self.assertEqual(wrong_otp_login.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            wrong_otp_login.data["error"]["code"],
            "ORGANIZATION_ACCESS_DENIED",
        )

        from django.core.cache import cache

        cache.clear()
        otp_code2, _ = create_otp(member.email, OTPPurpose.LOGIN_OTP)
        ok_otp_login = self.client.post(
            reverse("accounts:login-otp-verify"),
            {
                "email": member.email,
                "otp": otp_code2,
                "organization_slug": org_a.slug,
            },
            format="json",
        )
        self.assertEqual(ok_otp_login.status_code, status.HTTP_200_OK)

        # Registration & REGISTER_VERIFY never auto-grant membership even if org supplied
        with self.captureOnCommitCallbacks(execute=True):
            reg_res = self.client.post(
                reverse("accounts:register"),
                {
                    "first_name": "New",
                    "last_name": "User",
                    "email": "newuser@example.com",
                    "password": "StrongPassword!123",
                    "confirm_password": "StrongPassword!123",
                    "organization_slug": org_a.slug,
                },
                format="json",
            )
        self.assertEqual(reg_res.status_code, status.HTTP_201_CREATED)
        reg_otp = next(
            line.strip()
            for line in mail.outbox[-1].body.splitlines()
            if line.strip().isdigit() and len(line.strip()) == 6
        )
        verify_res = self.client.post(
            reverse("accounts:verify-otp"),
            {
                "email": "newuser@example.com",
                "otp": reg_otp,
                "purpose": OTPPurpose.REGISTER_VERIFY,
                "organization_slug": org_a.slug,
            },
            format="json",
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        new_user = User.objects.get(email="newuser@example.com")
        self.assertFalse(
            OrganizationMembership.objects.filter(user=new_user).exists()
        )
