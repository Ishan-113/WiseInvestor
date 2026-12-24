from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Role
from apps.organizations.models import (
    Organization, OrganizationEgressAssignment, OrganizationEgressEndpoint,
    OrganizationMembership,
)


@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev")
class StaticIPSignupTests(APITestCase):
    endpoint = "/api/v1/organizations/execution-ip/"
    choose_plan = "/api/v1/subscriptions/signup-plan/"

    def setUp(self):
        self.org = Organization.objects.create(name="Main", slug="main", code="MAIN")
        self.other = Organization.objects.create(name="Other", slug="other", code="OTHER")
        self.role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)

    def make_member(self, email, tier="PENDING"):
        user = get_user_model().objects.create_user(
            email=email, password="Password!541234", is_verified=True,
        )
        return OrganizationMembership.objects.create(
            organization=self.org, user=user, role=self.role, signup_plan=tier,
        )

    def make_ip(self, org, addr, active=True):
        return OrganizationEgressEndpoint.objects.create(
            organization=org, public_ip=addr, proxy_host="proxy.internal",
            proxy_port=443, is_active=active, secret_ref="secret-do-not-expose",
        )

    def select(self, member):
        self.client.force_authenticate(member.user)
        response = self.client.post(self.choose_plan + "demo-payment/", {
            "organization_slug": self.org.slug, "tier": "GOLD", "confirmed": True,
        }, format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(response.status_code, 200, response.data)

    def test_selection_assigns_only_free_active_ip_from_same_org(self):
        self.make_ip(self.other, "192.0.2.1")
        self.make_ip(self.org, "192.0.2.2", active=False)
        free = self.make_ip(self.org, "192.0.2.3")
        a = self.make_member("first@example.com")
        b = self.make_member("second@example.com")
        self.select(a)
        self.select(a)
        self.select(b)
        self.assertEqual(
            list(OrganizationEgressAssignment.objects.values_list("membership_id", "endpoint_id")),
            [(a.pk, free.pk)],
        )
        self.client.force_authenticate(a.user)
        response = self.client.get(self.endpoint, HTTP_X_ORGANIZATION_SLUG=self.org.slug)
        self.assertEqual(response.data["data"], {"status": "assigned", "ip": "192.0.2.3"})

    def test_no_free_ip_request_is_account_scoped_and_idempotent(self):
        member = self.make_member("request@example.com", tier="GOLD")
        self.client.force_authenticate(member.user)
        out = self.client.post(self.endpoint, {}, format="json", HTTP_X_ORGANIZATION_SLUG=self.other.slug)
        self.assertEqual(out.data["data"], {"status": "unavailable", "ip": None})
        before = self.client.get(self.endpoint, HTTP_X_ORGANIZATION_SLUG=self.org.slug)
        self.assertEqual(before.data["data"]["status"], "available")
        for _ in range(2):
            response = self.client.post(self.endpoint, {}, format="json", HTTP_X_ORGANIZATION_SLUG=self.org.slug)
            self.assertEqual(response.data["data"], {"status": "requested", "ip": None})
            member.refresh_from_db()
            self.assertIsNotNone(member.static_ip_requested_at)
            if _ == 0:
                requested_at = member.static_ip_requested_at
            else:
                self.assertEqual(member.static_ip_requested_at, requested_at)
        self.assertFalse(OrganizationEgressAssignment.objects.exists())

    def test_incomplete_plan_cannot_request_ip(self):
        member = self.make_member("pending@example.com")
        self.client.force_authenticate(member.user)
        out = self.client.post(self.endpoint, {}, format="json", HTTP_X_ORGANIZATION_SLUG=self.org.slug)
        self.assertEqual(out.data["data"], {"status": "not_eligible", "ip": None})

    def test_free_tier_cannot_request_ip_and_upgrade_reserves_one(self):
        ip = self.make_ip(self.org, "192.0.2.10")
        member = self.make_member("free@example.com")
        self.client.force_authenticate(member.user)
        headers = {"HTTP_X_ORGANIZATION_SLUG": self.org.slug}
        data = {"organization_slug": self.org.slug, "tier": "FREE"}
        self.assertEqual(self.client.post(self.choose_plan, data, format="json").status_code, 200)
        self.assertFalse(OrganizationEgressAssignment.objects.exists())
        for method in (self.client.get, self.client.post):
            response = method(self.endpoint, **headers)
            self.assertEqual(response.data["data"], {"status": "not_eligible", "ip": None})
        member.refresh_from_db()
        self.assertIsNone(member.static_ip_requested_at)
        self.select(member)
        self.assertTrue(OrganizationEgressAssignment.objects.filter(membership=member, endpoint=ip).exists())
        self.assertEqual(self.client.post(self.choose_plan, data, format="json").status_code, 409)

    def test_free_not_manually_assignable(self):
        from django.core.exceptions import ValidationError
        member = self.make_member("manual-free@example.com", tier="FREE")
        ip = self.make_ip(self.org, "192.0.2.11")
        with self.assertRaises(ValidationError):
            OrganizationEgressAssignment(membership=member, endpoint=ip).full_clean()
