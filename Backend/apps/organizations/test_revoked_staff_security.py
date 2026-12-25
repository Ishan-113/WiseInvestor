from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member


class RevokedTenantStaffTests(TestCase):
    def setUp(self):
        self.alpha = Organization.objects.create(name="Staff Alpha", code="SA", slug="staff-alpha")
        self.beta = Organization.objects.create(name="Staff Beta", code="SB", slug="staff-beta")
        self.analyst = self.user("analyst", account_organization_id=self.alpha.pk)
        self.support = self.user("support")
        add_or_update_member(organization=self.alpha, user=self.analyst, role_name=Role.RoleName.RESEARCH_ANALYST)
        add_or_update_member(organization=self.alpha, user=self.support, role_name=Role.RoleName.SUPPORT)
        self.client = APIClient()

    def user(self, name, **kwargs):
        return User.objects.create_user(email=f"{name}@example.test", first_name=name,
                                        password="SyntheticOnly123", is_verified=True, **kwargs)

    def authenticate(self, user):
        self.client.force_authenticate(User.objects.get(pk=user.pk))

    def test_revoked_and_downgraded_analyst_no_platform_fallback(self):
        url = "/api/v1/admin/recommendations/"
        self.authenticate(self.analyst)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url, HTTP_X_ORGANIZATION_ID=str(self.beta.pk)).status_code, 403)
        add_or_update_member(organization=self.alpha, user=self.analyst,
                             role_name=Role.RoleName.ORG_MEMBER)
        self.authenticate(self.analyst)
        self.assertEqual(self.client.get(url).status_code, 403)
        add_or_update_member(organization=self.alpha, user=self.analyst,
                             role_name=Role.RoleName.RESEARCH_ANALYST, is_active=False)
        self.authenticate(self.analyst)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(url, HTTP_X_ORGANIZATION_ID=str(self.alpha.pk)).status_code, 403)

    def test_revoked_legacy_support_no_cross_tenant_user_list(self):
        url = "/api/v1/admin/users/"
        self.authenticate(self.support)
        self.assertEqual(self.client.get(url).status_code, 200)
        add_or_update_member(organization=self.alpha, user=self.support,
                             role_name=Role.RoleName.SUPPORT, is_active=False)
        self.authenticate(self.support)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_platform_roles_without_membership_still_allowed(self):
        independent = self.user("independent")
        assign_role(independent, Role.RoleName.RESEARCH_ANALYST)
        self.authenticate(independent)
        self.assertEqual(self.client.get("/api/v1/admin/recommendations/").status_code, 200)
        superadmin = self.user("superadmin", is_superuser=True)
        self.authenticate(superadmin)
        self.assertEqual(self.client.get("/api/v1/admin/recommendations/").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/recommendations/", HTTP_X_ORGANIZATION_ID=str(self.beta.pk)).status_code, 200)
