from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from apps.accounts.models import User
from apps.organizations.models import Organization, OrganizationMembership


@override_settings(OTP_USE_DJANGO_CACHE=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", CELERY_TASK_ALWAYS_EAGER=True)
class TenantIdentityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.a = Organization.objects.create(name="Alpha", slug="alpha", code="ALPHA")
        self.b = Organization.objects.create(name="Beta", slug="beta", code="BETA")
        self.email = "same-mail@example.test"
        self.client = APIClient()

    def post(self, name, org, **data):
        return self.client.post(reverse("accounts:" + name), {"email": self.email, **data},
                                format="json", HTTP_X_ORGANIZATION_SLUG=org.slug)

    def otp(self):
        return next(l.strip() for l in mail.outbox[-1].body.splitlines() if l.strip().isdigit() and len(l.strip()) == 6)

    def register(self, org, password):
        with self.captureOnCommitCallbacks(execute=True):
            result = self.post("register", org, first_name=org.name, password=password,
                               confirm_password=password, mobile="+919876543210")
        self.assertEqual(result.status_code, 201, result.data)
        return self.otp()

    def test_same_mail_independent_signup_password_and_otp(self):
        code_a = self.register(self.a, "AlphaPassword!642")
        code_b = self.register(self.b, "BetaPassword!853")
        a = User.objects.get(organization_memberships__organization=self.a, email=self.email)
        b = User.objects.get(organization_memberships__organization=self.b, email=self.email)
        self.assertNotEqual(a.pk, b.pk)
        if code_a != code_b:
            self.assertNotEqual(self.post("verify-otp", self.b, otp=code_a).status_code, 200)
        verified_a = self.post("verify-otp", self.a, otp=code_a)
        self.assertEqual(verified_a.status_code, 200)
        verified_b = self.post("verify-otp", self.b, otp=code_b)
        self.assertEqual(verified_b.status_code, 200)
        OrganizationMembership.objects.filter(user=a).update(signup_plan="GOLD")
        OrganizationMembership.objects.filter(user=b).update(signup_plan="FREE")
        self.assertNotEqual(self.post("login", self.a, password="BetaPassword!853").status_code, 200)
        self.assertEqual(self.post("login", self.a, password="AlphaPassword!642").status_code, 200)
        self.assertEqual(self.post("login", self.b, password="BetaPassword!853").status_code, 200)
        self.assertEqual(self.post("password-reset-request", self.b).status_code, 200)
        reset = self.otp()
        self.assertNotEqual(self.post("password-reset-confirm", self.a, otp=reset,
                                     new_password="NewPassword!987", confirm_password="NewPassword!987").status_code, 200)
        self.assertEqual(self.post("password-reset-confirm", self.b, otp=reset,
                                   new_password="NewPassword!987", confirm_password="NewPassword!987").status_code, 200)
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertTrue(a.check_password("AlphaPassword!642"))
        self.assertTrue(b.check_password("NewPassword!987"))
        self.assertEqual(OrganizationMembership.objects.get(user=a).signup_plan, "GOLD")
        self.assertEqual(OrganizationMembership.objects.get(user=b).signup_plan, "FREE")
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
        self.assertFalse(BlacklistedToken.objects.filter(token__user=a).exists())
        self.assertTrue(BlacklistedToken.objects.filter(token__user=b).exists())
        self.assertEqual(OrganizationMembership.objects.filter(user=a).count(), 1)
        self.assertEqual(OrganizationMembership.objects.filter(user=b).count(), 1)

    def test_native_admin_and_scoped_staff_login_with_duplicate_mail(self):
        from django.contrib.auth import authenticate
        from apps.organizations.services import _get_or_create_org_user, add_or_update_member
        from apps.accounts.models import Role
        platform = User.objects.create_superuser(self.email, "PlatformSecret!321")
        for org, password in ((self.a, "AlphaStaff!321"), (self.b, "BetaStaff!321")):
            user, created = _get_or_create_org_user(organization=org, email=self.email,
                                                   password=password, is_staff=True)
            self.assertTrue(created)
            add_or_update_member(organization=org, user=user, role_name=Role.RoleName.ORG_ADMIN)
            self.assertEqual(authenticate(email=self.email, password=password, organization=org).pk, user.pk)
        self.assertEqual(authenticate(email=self.email, password="PlatformSecret!321").pk, platform.pk)
        self.assertIsNone(authenticate(email=self.email, password="BetaStaff!321", organization=self.a))
