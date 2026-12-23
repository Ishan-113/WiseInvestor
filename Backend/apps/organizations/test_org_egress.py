from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.organizations.models import (
    Organization, OrganizationEgressAssignment, OrganizationEgressEndpoint,
)
from apps.organizations.services import add_or_update_member


class OrganizationEgressPortalTests(TestCase):
    def setUp(self):
        self.alpha = Organization.objects.create(name="Alpha", code="AL", slug="alpha")
        self.beta = Organization.objects.create(name="Beta", code="BE", slug="beta")
        self.admin = User.objects.create_user(email="admin@example.test", is_verified=True, is_staff=True)
        self.member = User.objects.create_user(email="member@example.test", is_verified=True)
        add_or_update_member(
            organization=self.alpha, user=self.admin, role_name=Role.RoleName.ORG_ADMIN, is_active=True,
        )
        for org in (self.alpha, self.beta):
            add_or_update_member(
                organization=org, user=self.member, role_name=Role.RoleName.ORG_MEMBER, is_active=True,
            )
        self.a_mem = self.member.organization_memberships.get(organization=self.alpha)
        self.b_mem = self.member.organization_memberships.get(organization=self.beta)
        self.a_ip = self.endpoint(self.alpha, "192.0.2.10", "alpha-proxy.example.test")
        self.b_ip = self.endpoint(self.beta, "192.0.2.20", "beta-proxy.example.test")
        self.url = reverse("org_portal:broker_egress", kwargs={"organization_slug": self.alpha.slug})
        self.beta_url = reverse("org_portal:broker_egress", kwargs={"organization_slug": self.beta.slug})
        self.client.force_login(self.admin)

    def endpoint(self, org, ip, host):
        return OrganizationEgressEndpoint.objects.create(
            organization=org, public_ip=ip, proxy_host=host, proxy_port=443
        )

    def test_only_current_organization_rows_and_portal_link(self):
        masked = self.client.get(self.url)
        self.assertContains(masked, "192.***.***.10")
        self.assertNotContains(masked, self.a_ip.public_ip)
        self.assertNotContains(masked, self.a_ip.proxy_host)
        self.assertContains(self.client.get(self.url, {"reveal":self.a_ip.pk}), self.a_ip.proxy_host)
        self.assertNotContains(self.client.get(self.url, {"reveal":self.b_ip.pk}), self.b_ip.proxy_host)
        self.assertNotContains(self.client.get(self.url), self.b_ip.proxy_host)
        self.assertEqual(self.client.get(self.beta_url).status_code, 403)
        brokers = reverse("org_portal:broker_list", kwargs={"organization_slug": self.alpha.slug})
        self.assertContains(self.client.get(brokers), self.url)
        dashboard = reverse("org_portal:dashboard", kwargs={"organization_slug": self.alpha.slug})
        self.assertContains(self.client.get(dashboard), self.url)

    def test_inventory_pages_stay_inside_organization(self):
        for i in range(30,48):
            self.endpoint(self.alpha,f"192.0.2.{i}",f"local-{i}.example.test")
        first=self.client.get(self.url,{"tab":"add","page":1})
        second=self.client.get(self.url,{"tab":"add","page":2})
        self.assertEqual(first.context["page_obj"].paginator.count,19)
        self.assertEqual(len(first.context["endpoints"]),15)
        self.assertEqual(len(second.context["endpoints"]),4)
        self.assertFalse({x.pk for x in first.context["endpoints"]}&{x.pk for x in second.context["endpoints"]})
        self.assertNotContains(second,self.b_ip.proxy_host)
        self.assertContains(first,"Page 1 of 2")
        self.assertContains(second,"Page 2 of 2")

    def test_static_ip_labels_do_not_name_a_broker(self):
        inventory = self.client.get(self.url)
        self.assertContains(inventory, "<title>Static IP - Alpha</title>", html=True)
        self.assertContains(inventory, '<h2 class="wi-section-title">Static IP</h2>', html=True)
        for route in ("org_portal:broker_list", "org_portal:dashboard"):
            page = self.client.get(reverse(route, kwargs={"organization_slug": self.alpha.slug}))
            self.assertContains(page, ">Static IP</a>")
            self.assertNotContains(page, "Zerodha static IPs")


    def test_member_cannot_read_or_write_inventory(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"action": "add_endpoint"}).status_code, 403)

    def test_create_and_release_preserve_history(self):
        response = self.client.post(self.url, {
            "action": "add_endpoint", "public_ip": "192.0.2.30",
            "proxy_scheme": "https", "proxy_host": "new.example.test", "proxy_port": 443,
        })
        self.assertRedirects(response, self.url)
        endpoint = OrganizationEgressEndpoint.objects.get(public_ip="192.0.2.30")
        self.assertEqual(endpoint.organization, self.alpha)
        self.assertRedirects(self.client.post(self.url, {
            "action": "assign", "endpoint": endpoint.pk, "membership": self.a_mem.pk,
        }), self.url + "?tab=users")
        assignment = OrganizationEgressAssignment.objects.get(endpoint=endpoint)
        self.assertEqual(assignment.assigned_by, self.admin)
        self.assertRedirects(self.client.post(self.url, {
            "action": "release", "assignment_id": assignment.pk,
        }), self.url + "?tab=users")
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.released_at)
        self.assertRedirects(self.client.post(self.url, {
            "action": "assign", "endpoint": endpoint.pk, "membership": self.a_mem.pk,
        }), self.url + "?tab=users")
        self.assertEqual(OrganizationEgressAssignment.objects.filter(endpoint=endpoint).count(), 2)

    def test_cross_tenant_ids_are_rejected_even_for_the_same_user(self):
        for endpoint, member in ((self.a_ip, self.b_mem), (self.b_ip, self.a_mem)):
            self.assertEqual(self.client.post(self.url, {
                "action": "assign", "endpoint": endpoint.pk, "membership": member.pk,
            }).status_code, 400)
            with self.assertRaises(ValidationError):
                OrganizationEgressAssignment(endpoint=endpoint, membership=member).clean()
        other = OrganizationEgressAssignment.objects.create(endpoint=self.b_ip, membership=self.b_mem)
        self.assertEqual(self.client.post(self.url, {
            "action": "release", "assignment_id": other.pk,
        }).status_code, 404)
        other.refresh_from_db()
        self.assertIsNone(other.released_at)

    def test_database_rejects_duplicate_active_assignments(self):
        OrganizationEgressAssignment.objects.create(endpoint=self.a_ip, membership=self.a_mem)
        second = self.endpoint(self.alpha, "192.0.2.40", "another.example.test")
        for endpoint in (self.a_ip, second):
            with self.assertRaises(IntegrityError), transaction.atomic():
                OrganizationEgressAssignment.objects.create(endpoint=endpoint, membership=self.a_mem)

    def test_tabs_keep_the_ip_form_and_user_assignments_separate(self):
        OrganizationEgressAssignment.objects.create(endpoint=self.a_ip, membership=self.a_mem)
        add = self.client.get(self.url + "?tab=add")
        self.assertContains(add, "Users IP")
        self.assertContains(add, 'name="proxy_host"')
        self.assertNotContains(add, 'name="proxy_scheme"')
        self.assertNotContains(add, 'name="proxy_port"')
        self.assertNotContains(add, 'name="secret_ref"')
        self.assertNotContains(add, "Advanced proxy settings")
        self.assertNotContains(add, 'value="assign"')
        users = self.client.get(self.url + "?tab=users")
        self.assertContains(users, "Add IP")
        self.assertContains(users, 'value="assign"')
        self.assertContains(users, "m***@e***.test")
        self.assertContains(users, "192.***.***.10")
        self.assertNotContains(users, self.member.email)
        self.assertNotContains(users, self.a_ip.public_ip)
        self.assertNotContains(users, 'name="proxy_host"')
        self.assertNotContains(users, self.a_ip.proxy_host)

    def test_add_tab_accepts_ip_and_proxy_host_only(self):
        response = self.client.post(self.url, {
            "action": "add_endpoint", "public_ip": "192.0.2.25",
            "proxy_host": "main.example.test",
        })
        self.assertEqual(response.status_code, 302)
        endpoint = OrganizationEgressEndpoint.objects.get(public_ip="192.0.2.25")
        self.assertEqual((endpoint.proxy_scheme, endpoint.proxy_port), ("https", 443))

    def test_pending_requests_surface_only_for_the_current_org_and_preselect(self):
        from django.utils import timezone

        self.member.first_name = "Pending Investor"
        self.member.save(update_fields=["first_name"])
        for member in (self.a_mem, self.b_mem):
            member.static_ip_requested_at = timezone.now()
            member.save(update_fields=["static_ip_requested_at"])
        dashboard = reverse("org_portal:dashboard", kwargs={"organization_slug": self.alpha.slug})
        pending_link = f"{self.url}?tab=users&amp;member={self.a_mem.pk}#assign-ip"
        for url in (dashboard, self.url + "?tab=add", self.url + "?tab=users"):
            response = self.client.get(url)
            self.assertContains(response, "Pending static IP requests")
            self.assertContains(response, "Pending Investor")
            self.assertContains(response, pending_link)
            self.assertNotContains(response, f"member={self.b_mem.pk}#assign-ip")
        selected = self.client.get(self.url, {"tab": "users", "member": self.a_mem.pk})
        self.assertEqual(selected.context["assignment_form"].initial["membership"], self.a_mem.pk)
        foreign = self.client.get(self.url, {"tab": "users", "member": self.b_mem.pk})
        self.assertNotIn("membership", foreign.context["assignment_form"].initial)

    def test_assignment_removes_pending_alert_from_both_pages(self):
        from django.utils import timezone

        self.a_mem.static_ip_requested_at = timezone.now()
        self.a_mem.save(update_fields=["static_ip_requested_at"])
        self.assertRedirects(self.client.post(self.url, {
            "action": "assign", "endpoint": self.a_ip.pk, "membership": self.a_mem.pk,
        }), self.url + "?tab=users")
        dashboard = reverse("org_portal:dashboard", kwargs={"organization_slug": self.alpha.slug})
        for url in (dashboard, self.url + "?tab=users"):
            self.assertNotContains(self.client.get(url), "Pending static IP requests")
