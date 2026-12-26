"""Keep member dashboard available without exposing internal audit events."""
from django.test import TestCase, Client
from django.urls import reverse
from apps.accounts.models import User, Role
from apps.audit.models import AdminAuditLog
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member


class DashboardAuditPrivacyTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Privacy QA", code="QA-PRIVACY", slug="qa-privacy")
        self.other = Organization.objects.create(name="Foreign QA", code="QA-OTHER", slug="qa-other")
        self.users = {}
        for name, role in (
            ("member", Role.RoleName.ORG_MEMBER),
            ("admin", Role.RoleName.ORG_ADMIN),
            ("support", Role.RoleName.SUPPORT),
            ("analyst", Role.RoleName.RESEARCH_ANALYST),
        ):
            user = User.objects.create_user(email=f"{name}@example.test", password="fixture-password", is_verified=True, account_organization_id=self.org.pk)
            add_or_update_member(organization=self.org, user=user, role_name=role, is_default=True)
            self.users[name] = user
        self.dashboard = reverse("org_portal:dashboard", kwargs={"organization_slug": self.org.slug})
        self.audit = reverse("org_portal:audit_list", kwargs={"organization_slug": self.org.slug})
        AdminAuditLog.objects.create(
            organization=self.org, actor=self.users["admin"], action="ORG_PORTAL_MEMBER_UPDATED",
            entity_type="OrganizationMembership", entity_id="synthetic", after_data={"email": "SYNTH-AUDIT-MEMBER@example.test", "role": "ORG_MEMBER"},
        )
        AdminAuditLog.objects.create(
            organization=self.other, actor=self.users["admin"], action="ORG_PORTAL_MEMBER_UPDATED",
            entity_type="OrganizationMembership", entity_id="foreign-synthetic", after_data={"email": "FOREIGN-AUDIT-SENTINEL@example.test", "role": "ORG_MEMBER"},
        )
        AdminAuditLog.objects.create(
            organization=self.org, actor=self.users["analyst"], action="RECOMMENDATION_UPDATE",
            entity_type="Recommendation", entity_id="synthetic-own", after_data={"title": "ANALYST-OWN-AUDIT-SENTINEL"},
        )

    def request(self, role, url):
        client = Client()
        client.force_login(self.users[role])
        return client.get(url)

    def test_member_has_dashboard_section_but_no_audit_content(self):
        self.assertEqual(self.request("member", self.audit).status_code, 403)
        result = self.request("member", self.dashboard)
        self.assertContains(result, "Recent Organization Activity")
        self.assertContains(result, "Organization activity is restricted to authorized staff.")
        self.assertNotContains(result, "SYNTH-AUDIT-MEMBER@example.test")
        self.assertNotContains(result, "ANALYST-OWN-AUDIT-SENTINEL")
        self.assertEqual(result.context["formatted_recent_logs"], [])
        self.assertEqual(result.context["recent_logs"], [])

    def test_authorized_roles_keep_own_org_activity_only(self):
        for role in ("admin", "support"):
            with self.subTest(role=role):
                self.assertEqual(self.request(role, self.audit).status_code, 200)
                result = self.request(role, self.dashboard)
                self.assertContains(result, "SYNTH-AUDIT-MEMBER@example.test")
                self.assertNotContains(result, "FOREIGN-AUDIT-SENTINEL@example.test")

    def test_analyst_keeps_own_activity_without_other_actor_records(self):
        result = self.request("analyst", self.dashboard)
        self.assertEqual(result.status_code, 200)
        self.assertNotContains(result, "SYNTH-AUDIT-MEMBER@example.test")
        self.assertNotContains(result, "FOREIGN-AUDIT-SENTINEL@example.test")
        self.assertEqual(result.context["formatted_recent_logs"], [])
        self.assertEqual(len(result.context["analyst_recent_logs"]), 1)
