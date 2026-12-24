"""Test suite covering accounts auth flows, OTP policy, Google OAuth2, RBAC, and encryption."""
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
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
        from apps.organizations.models import Organization, OrganizationMembership

        org = Organization.objects.create(
            name="Default Advisory",
            slug="default-advisory",
            code="DEFAULT_ADV",
            is_active=True,
        )
        register_url = reverse("accounts:register")
        payload = {
            "first_name": "Aarav",
            "last_name": "Sharma",
            "email": "Aarav.Sharma@Example.com",
            "mobile": "+919876543210",
            "password": "StrongPassword!123",
            "confirm_password": "StrongPassword!123",
            "organization_slug": org.slug,
        }
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(register_url, payload, format="json")

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Verify your WiseInvestor account", mail.outbox[0].subject)

        user = User.objects.get(email="aarav.sharma@example.com")
        self.assertFalse(user.is_verified)
        self.assertFalse(user.is_active)
        membership = OrganizationMembership.objects.get(user=user, organization=org)
        self.assertEqual(membership.role.role_name, Role.RoleName.ORG_MEMBER)
        self.assertTrue(membership.is_active)
        self.assertTrue(membership.is_default)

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
        self.assertNotIn("tokens", verified_login.data["data"])
        self.assertIn("challenge", verified_login.data["data"])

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
            reverse("accounts:login"),
            {"email": user.email, "password": "InitialPassword!123"},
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
            reverse("accounts:login-otp-request"),
            {"email": user.email, "challenge": req_res.data["data"]["challenge"]},
            format="json",
        )
        self.assertEqual(resend_cooldown.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(resend_cooldown.data["error"]["code"], "OTP_COOLDOWN")

        ver_res = self.client.post(
            reverse("accounts:login-otp-verify"),
            {"email": user.email, "otp": login_otp, "challenge": req_res.data["data"]["challenge"]},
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
        challenge = ok_login.data["data"]["challenge"]
        otp_code = next(line.strip() for line in mail.outbox[-1].body.splitlines()
                        if line.strip().isdigit() and len(line.strip()) == 6)
        wrong_otp_login = self.client.post(
            reverse("accounts:login-otp-verify"),
            {
                "email": member.email,
                "otp": otp_code,
                "challenge": challenge,
                "organization_slug": org_b.slug,
            },
            format="json",
        )
        self.assertEqual(wrong_otp_login.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            wrong_otp_login.data["error"]["code"],
            "ORGANIZATION_MISMATCH",
        )

        ok_otp_login = self.client.post(
            reverse("accounts:login-otp-verify"),
            {
                "email": member.email,
                "otp": otp_code,
                "challenge": challenge,
                "organization_slug": org_a.slug,
            },
            format="json",
        )
        self.assertEqual(ok_otp_login.status_code, status.HTTP_200_OK)

        # Registration with validated organization creates USER + active ORG_MEMBER atomically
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
        new_user = User.objects.get(email="newuser@example.com")
        self.assertEqual(new_user.get_role_names(), [Role.RoleName.USER])
        self.assertEqual(
            OrganizationMembership.objects.filter(user=new_user).count(), 1
        )
        reg_membership = OrganizationMembership.objects.get(
            organization=org_a, user=new_user
        )
        self.assertEqual(reg_membership.role.role_name, Role.RoleName.ORG_MEMBER)
        self.assertTrue(reg_membership.is_active)
        self.assertTrue(reg_membership.is_default)

        reg_otp = next(
            line.strip()
            for line in mail.outbox[-1].body.splitlines()
            if line.strip().isdigit() and len(line.strip()) == 6
        )

        # Unverified user registered in org_a cannot verify OTP against org_b
        cross_verify_res = self.client.post(
            reverse("accounts:verify-otp"),
            {
                "email": "newuser@example.com",
                "otp": reg_otp,
                "purpose": OTPPurpose.REGISTER_VERIFY,
                "organization_slug": org_b.slug,
            },
            format="json",
        )
        self.assertEqual(cross_verify_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            cross_verify_res.data["error"]["code"], "ORGANIZATION_ACCESS_DENIED"
        )
        self.assertFalse(
            OrganizationMembership.objects.filter(
                organization=org_b, user=new_user
            ).exists()
        )

        # Fresh OTP for org_a completes verification idempotently and preserves membership
        cache.clear()
        from apps.accounts.identity import otp_identity
        reg_otp_2, _ = create_otp(otp_identity(new_user), OTPPurpose.REGISTER_VERIFY)
        verify_res = self.client.post(
            reverse("accounts:verify-otp"),
            {
                "email": "newuser@example.com",
                "otp": reg_otp_2,
                "purpose": OTPPurpose.REGISTER_VERIFY,
                "organization_slug": org_a.slug,
            },
            format="json",
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertEqual(verify_res.data["data"]["user"]["roles"], [Role.RoleName.USER])
        self.assertEqual(
            len(verify_res.data["data"]["user"]["organizations"]), 1
        )
        self.assertEqual(
            verify_res.data["data"]["user"]["organizations"][0]["organization_slug"],
            org_a.slug,
        )
        self.assertEqual(
            OrganizationMembership.objects.filter(user=new_user).count(), 1
        )

        # Repeated OTP verification does not create duplicate account or membership
        repeat_verify_res = self.client.post(
            reverse("accounts:verify-otp"),
            {
                "email": "newuser@example.com",
                "otp": reg_otp_2,
                "purpose": OTPPurpose.REGISTER_VERIFY,
                "organization_slug": org_a.slug,
            },
            format="json",
        )
        self.assertEqual(repeat_verify_res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(User.objects.filter(email="newuser@example.com").count(), 1)
        self.assertEqual(
            OrganizationMembership.objects.filter(user=new_user).count(), 1
        )

        # Newly registered user can log in to org_a, but NOT org_b
        self.assertEqual(
            self.client.post(
                reverse("accounts:login"),
                {
                    "email": "newuser@example.com",
                    "password": "StrongPassword!123",
                    "organization_slug": org_a.slug,
                },
                format="json",
            ).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(
                reverse("accounts:login"),
                {
                    "email": "newuser@example.com",
                    "password": "StrongPassword!123",
                    "organization_slug": org_b.slug,
                },
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_registration_requires_valid_non_platform_organization(self):
        from apps.organizations.models import Organization

        platform_org = Organization.objects.create(
            name="WiseInvestor Platform",
            slug="platform-org",
            code="PLATFORM",
            is_platform_org=True,
            is_active=True,
        )
        inactive_org = Organization.objects.create(
            name="Inactive Org",
            slug="inactive-org",
            code="INACT",
            is_active=False,
        )
        active_org = Organization.objects.create(
            name="AiNextech",
            slug="ainextech",
            code="AINEX",
            is_active=True,
        )

        # Missing org context
        missing_res = self.client.post(
            reverse("accounts:register"),
            {
                "first_name": "Missing",
                "email": "missing.org@example.com",
                "password": "StrongPassword!123",
                "confirm_password": "StrongPassword!123",
            },
            format="json",
        )
        self.assertEqual(missing_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            missing_res.data["error"]["code"], "ORGANIZATION_CONTEXT_REQUIRED"
        )
        self.assertFalse(User.objects.filter(email="missing.org@example.com").exists())

        # Platform org rejected
        platform_res = self.client.post(
            reverse("accounts:register"),
            {
                "first_name": "Platform",
                "email": "platform.attempt@example.com",
                "password": "StrongPassword!123",
                "confirm_password": "StrongPassword!123",
                "organization_slug": platform_org.slug,
            },
            format="json",
        )
        self.assertEqual(platform_res.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(
            User.objects.filter(email="platform.attempt@example.com").exists()
        )

        # Inactive org rejected
        inactive_res = self.client.post(
            reverse("accounts:register"),
            {
                "first_name": "Inactive",
                "email": "inactive.attempt@example.com",
                "password": "StrongPassword!123",
                "confirm_password": "StrongPassword!123",
                "organization_slug": inactive_org.slug,
            },
            format="json",
        )
        self.assertEqual(inactive_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(
            User.objects.filter(email="inactive.attempt@example.com").exists()
        )

        # Header vs body mismatch rejected
        mismatch_res = self.client.post(
            reverse("accounts:register"),
            {
                "first_name": "Mismatch",
                "email": "mismatch@example.com",
                "password": "StrongPassword!123",
                "confirm_password": "StrongPassword!123",
                "organization_slug": active_org.slug,
            },
            format="json",
            HTTP_X_ORGANIZATION_SLUG="other-slug",
        )
        self.assertEqual(mismatch_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            mismatch_res.data["error"]["code"], "ORGANIZATION_MISMATCH"
        )
        self.assertFalse(User.objects.filter(email="mismatch@example.com").exists())

        # Valid server-side X-Organization-Slug header succeeds
        with self.captureOnCommitCallbacks(execute=True):
            header_res = self.client.post(
                reverse("accounts:register"),
                {
                    "first_name": "Header",
                    "email": "header.user@example.com",
                    "password": "StrongPassword!123",
                    "confirm_password": "StrongPassword!123",
                },
                format="json",
                HTTP_X_ORGANIZATION_SLUG=active_org.slug,
            )
        self.assertEqual(header_res.status_code, status.HTTP_201_CREATED)
        header_user = User.objects.get(email="header.user@example.com")
        self.assertTrue(
            header_user.organization_memberships.filter(
                organization=active_org,
                role__role_name=Role.RoleName.ORG_MEMBER,
                is_active=True,
            ).exists()
        )


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        }
    },
    CELERY_TASK_ALWAYS_EAGER=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class AccountsRegistrationRoleAndAdminTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        from apps.organizations.models import Organization

        cache.clear()
        self.client = APIClient()
        self.org = Organization.objects.create(
            name="AiNextech",
            slug="ainextech",
            code="AINEX",
            is_active=True,
        )

    def test_public_registration_and_otp_verification_persist_user_role(self):
        from apps.organizations.models import OrganizationMembership

        with self.captureOnCommitCallbacks(execute=True):
            reg_res = self.client.post(
                reverse("accounts:register"),
                {
                    "first_name": "Rohan",
                    "last_name": "Verma",
                    "email": "rohan.verma@example.com",
                    "password": "StrongPassword!123",
                    "confirm_password": "StrongPassword!123",
                    "organization_slug": self.org.slug,
                },
                format="json",
            )
        self.assertEqual(reg_res.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="rohan.verma@example.com")
        self.assertEqual(user.get_role_names(), [Role.RoleName.USER])
        self.assertTrue(
            OrganizationMembership.objects.filter(
                user=user,
                organization=self.org,
                role__role_name=Role.RoleName.ORG_MEMBER,
                is_active=True,
            ).exists()
        )

        # Even if UserRole was absent prior to OTP verification, REGISTER_VERIFY ensures USER.
        from common.permissions import clear_user_role_cache

        user.user_roles.all().delete()
        clear_user_role_cache(user)
        self.assertEqual(user.get_role_names(), [])

        otp_code = next(
            line.strip()
            for line in mail.outbox[-1].body.splitlines()
            if line.strip().isdigit() and len(line.strip()) == 6
        )
        verify_res = self.client.post(
            reverse("accounts:verify-otp"),
            {
                "email": user.email,
                "otp": otp_code,
                "purpose": OTPPurpose.REGISTER_VERIFY,
                "organization_slug": self.org.slug,
            },
            format="json",
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            verify_res.data["data"]["user"]["roles"], [Role.RoleName.USER]
        )

        from rest_framework_simplejwt.tokens import AccessToken

        access = AccessToken(verify_res.data["data"]["tokens"]["access"])
        self.assertEqual(access["roles"], [Role.RoleName.USER])

        user = User.objects.get(pk=user.pk)
        self.assertEqual(user.get_role_names(), [Role.RoleName.USER])
        self.assertEqual(
            OrganizationMembership.objects.filter(user=user).count(), 1
        )

    def test_public_registration_ignores_client_supplied_elevated_roles(self):
        for role_candidate in (
            Role.RoleName.ADMIN,
            Role.RoleName.ORG_ADMIN,
            Role.RoleName.SUPER_ADMIN,
            Role.RoleName.RESEARCH_ANALYST,
            Role.RoleName.SUPPORT,
        ):
            email = f"attempt.{role_candidate.lower()}@example.com"
            with self.subTest(role_candidate=role_candidate):
                with self.captureOnCommitCallbacks(execute=True):
                    res = self.client.post(
                        reverse("accounts:register"),
                        {
                            "first_name": "Attempt",
                            "last_name": "Privilege",
                            "email": email,
                            "password": "StrongPassword!123",
                            "confirm_password": "StrongPassword!123",
                            "organization_slug": self.org.slug,
                            "role": role_candidate,
                            "roles": [role_candidate, Role.RoleName.SUPER_ADMIN],
                            "role_name": role_candidate,
                            "is_staff": True,
                            "is_superuser": True,
                        },
                        format="json",
                    )
                self.assertEqual(res.status_code, status.HTTP_201_CREATED)
                user = User.objects.get(email=email)
                self.assertFalse(user.is_staff)
                self.assertFalse(user.is_superuser)
                self.assertEqual(user.get_role_names(), [Role.RoleName.USER])
                self.assertEqual(
                    user.organization_memberships.get(organization=self.org).role.role_name,
                    Role.RoleName.ORG_MEMBER,
                )

                otp_code = next(
                    line.strip()
                    for line in mail.outbox[-1].body.splitlines()
                    if line.strip().isdigit() and len(line.strip()) == 6
                )
                verify_res = self.client.post(
                    reverse("accounts:verify-otp"),
                    {
                        "email": email,
                        "otp": otp_code,
                        "purpose": OTPPurpose.REGISTER_VERIFY,
                        "organization_slug": self.org.slug,
                    },
                    format="json",
                )
                self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
                user.refresh_from_db()
                self.assertFalse(user.is_staff)
                self.assertFalse(user.is_superuser)
                self.assertEqual(user.get_role_names(), [Role.RoleName.USER])

    def test_django_admin_shows_global_roles_and_restricts_user_role_editing(self):
        from django.contrib import admin
        from django.contrib.auth.models import Permission
        from django.test import Client, RequestFactory

        from apps.accounts.admin import UserAdmin, UserRoleAdmin, UserRoleInline
        from apps.accounts.models import UserRole

        super_admin = User.objects.create_user(
            email="superadmin@wiseinvestor.test",
            password="StrongPassword!123",
            first_name="Super",
            last_name="Admin",
            is_verified=True,
            is_active=True,
            is_staff=True,
            is_superuser=True,
        )
        assign_role(super_admin, Role.RoleName.SUPER_ADMIN)

        limited_staff = User.objects.create_user(
            email="staff@wiseinvestor.test",
            password="StrongPassword!123",
            first_name="Limited",
            last_name="Staff",
            is_verified=True,
            is_active=True,
            is_staff=True,
            is_superuser=False,
        )
        assign_role(limited_staff, Role.RoleName.SUPPORT)
        # Even with Django model permissions on User & UserRole, non-super-admins
        # must not be allowed to view/edit UserRoleInline or UserRoleAdmin.
        limited_staff.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="accounts",
                codename__in=[
                    "view_user",
                    "change_user",
                    "view_userrole",
                    "add_userrole",
                    "change_userrole",
                    "delete_userrole",
                ],
            )
        )

        target_user = User.objects.create_user(
            email="target.user@example.com",
            password="StrongPassword!123",
            first_name="Target",
            last_name="Investor",
            is_verified=True,
            is_active=True,
        )
        assign_role(target_user, Role.RoleName.USER)

        user_admin = UserAdmin(User, admin.site)
        user_role_admin = UserRoleAdmin(UserRole, admin.site)
        user_role_inline = UserRoleInline(User, admin.site)
        rf = RequestFactory()

        super_req = rf.get("/admin/accounts/user/")
        super_req.user = super_admin
        staff_req = rf.get("/admin/accounts/user/")
        staff_req.user = limited_staff

        self.assertIn("rbac_roles", user_admin.get_list_display(super_req))
        self.assertNotIn("rbac_roles", user_admin.get_list_display(staff_req))
        super_fields = [
            field
            for _, opts in user_admin.get_fieldsets(super_req, target_user)
            for field in opts["fields"]
        ]
        staff_fields = [
            field
            for _, opts in user_admin.get_fieldsets(staff_req, target_user)
            for field in opts["fields"]
        ]
        self.assertIn("rbac_roles", super_fields)
        self.assertNotIn("rbac_roles", staff_fields)
        self.assertEqual(user_admin.rbac_roles(target_user), "USER")

        self.assertTrue(user_role_inline.has_view_permission(super_req, target_user))
        self.assertTrue(user_role_inline.has_change_permission(super_req, target_user))
        self.assertFalse(user_role_inline.has_view_permission(staff_req, target_user))
        self.assertFalse(user_role_inline.has_add_permission(staff_req, target_user))
        self.assertFalse(user_role_inline.has_change_permission(staff_req, target_user))
        self.assertFalse(user_role_inline.has_delete_permission(staff_req, target_user))

        self.assertTrue(user_role_admin.has_module_permission(super_req))
        self.assertFalse(user_role_admin.has_module_permission(staff_req))
        self.assertFalse(user_role_admin.has_change_permission(staff_req))

        from apps.organizations.services import add_or_update_member

        add_or_update_member(
            organization=self.org,
            user=target_user,
            role_name=Role.RoleName.ORG_MEMBER,
            is_active=True,
            is_default=True,
        )

        super_client = Client()
        super_client.force_login(super_admin)
        changelist_res = super_client.get(reverse("admin:accounts_user_changelist"))
        self.assertEqual(changelist_res.status_code, 200)
        self.assertContains(changelist_res, "Global Roles")
        self.assertContains(changelist_res, "Organization Memberships")
        self.assertContains(changelist_res, "USER")
        self.assertContains(changelist_res, "AiNextech (AINEX)")
        self.assertContains(changelist_res, "ORG_MEMBER")
        self.assertContains(changelist_res, "[Active]")

        change_res = super_client.get(
            reverse("admin:accounts_user_change", args=[target_user.pk])
        )
        self.assertEqual(change_res.status_code, 200)
        self.assertContains(change_res, "Global Roles")
        self.assertContains(change_res, "Organization Memberships")
        self.assertContains(change_res, "AiNextech (AINEX)")
        self.assertContains(change_res, "User roles")

        staff_client = Client()
        staff_client.force_login(limited_staff)
        staff_change_res = staff_client.get(
            reverse("admin:accounts_user_change", args=[target_user.pk])
        )
        self.assertEqual(staff_change_res.status_code, 200)
        self.assertNotContains(staff_change_res, "User roles")
        staff_role_res = staff_client.get(reverse("admin:accounts_userrole_changelist"))
        self.assertEqual(staff_role_res.status_code, 403)

    def test_associate_user_organization_command_is_safe_and_idempotent(self):
        from io import StringIO
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from apps.organizations.models import Organization, OrganizationMembership

        affected = User.objects.create_user(
            email="ishanprajapati12112007@gmail.com",
            password="StrongPassword!123",
            first_name="Ishan",
            is_verified=True,
            is_active=True,
        )
        assign_role(affected, Role.RoleName.USER)
        unrelated = User.objects.create_user(
            email="unrelated@example.com",
            password="StrongPassword!123",
            first_name="Unrelated",
            is_verified=True,
            is_active=True,
        )
        platform_org = Organization.objects.create(
            name="Platform",
            slug="platform",
            code="PLAT",
            is_platform_org=True,
            is_active=True,
        )

        # Dry-run leaves DB untouched
        dry_out = StringIO()
        call_command(
            "associate_user_organization",
            email=affected.email,
            organization="AiNextech",
            dry_run=True,
            stdout=dry_out,
        )
        self.assertIn("[DRY RUN]", dry_out.getvalue())
        self.assertFalse(OrganizationMembership.objects.filter(user=affected).exists())

        # First execution associates user idempotently
        out1 = StringIO()
        call_command(
            "associate_user_organization",
            email=affected.email,
            organization="AiNextech",
            stdout=out1,
        )
        self.assertEqual(User.objects.filter(email=affected.email).count(), 1)
        self.assertEqual(OrganizationMembership.objects.filter(user=affected).count(), 1)
        mem = OrganizationMembership.objects.get(user=affected, organization=self.org)
        self.assertEqual(mem.role.role_name, Role.RoleName.ORG_MEMBER)
        self.assertTrue(mem.is_active)
        self.assertTrue(mem.is_default)
        self.assertEqual(affected.get_role_names(), [Role.RoleName.USER])
        self.assertFalse(OrganizationMembership.objects.filter(user=unrelated).exists())

        # Second execution is a clean no-op
        out2 = StringIO()
        call_command(
            "associate_user_organization",
            email=affected.email,
            organization="ainextech",
            stdout=out2,
        )
        self.assertIn("No change", out2.getvalue())
        self.assertEqual(OrganizationMembership.objects.filter(user=affected).count(), 1)

        # Rejects platform org
        with self.assertRaises(CommandError):
            call_command(
                "associate_user_organization",
                email=affected.email,
                organization=platform_org.slug,
            )


class AuthCorsPreflightTests(TestCase):
    def test_cors_middleware_precedes_common_middleware_and_allows_org_headers(self):
        from django.conf import settings

        middleware = list(settings.MIDDLEWARE)
        self.assertLess(
            middleware.index("corsheaders.middleware.CorsMiddleware"),
            middleware.index("django.middleware.common.CommonMiddleware"),
        )
        for expected_header in (
            "accept",
            "authorization",
            "content-type",
            "origin",
            "user-agent",
            "x-csrftoken",
            "x-requested-with",
            "x-request-id",
            "x-organization-id",
            "x-organization-slug",
            "idempotency-key",
        ):
            self.assertIn(expected_header, settings.CORS_ALLOW_HEADERS)

    @override_settings(
        CORS_ALLOW_ALL_ORIGINS=False,
        CORS_ALLOWED_ORIGIN_REGEXES=[
            r"^https?://localhost(:\d+)?$",
            r"^https?://127\.0\.0\.1(:\d+)?$",
        ],
    )
    def test_auth_preflight_allows_organization_headers_for_flutter_web_localhost(self):
        for endpoint in (reverse("accounts:login"), reverse("accounts:register")):
            with self.subTest(endpoint=endpoint):
                response = self.client.options(
                    endpoint,
                    HTTP_ORIGIN="http://localhost:50734",
                    HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                    HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type,x-organization-slug",
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response["Access-Control-Allow-Origin"],
                    "http://localhost:50734",
                )
                allowed_headers = {
                    header.strip().lower()
                    for header in response["Access-Control-Allow-Headers"].split(",")
                }
                self.assertIn("x-organization-slug", allowed_headers)
                self.assertIn("x-organization-id", allowed_headers)
                self.assertIn("authorization", allowed_headers)
                self.assertIn("content-type", allowed_headers)

    @override_settings(
        CORS_ALLOW_ALL_ORIGINS=False,
        CORS_ALLOWED_ORIGIN_REGEXES=[
            r"^https?://localhost(:\d+)?$",
            r"^https?://127\.0\.0\.1(:\d+)?$",
        ],
    )
    def test_auth_preflight_blocks_disallowed_origin(self):
        response = self.client.options(
            reverse("accounts:login"),
            HTTP_ORIGIN="https://evil.example.com",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type,x-organization-slug",
        )
        self.assertNotIn("Access-Control-Allow-Origin", response)
