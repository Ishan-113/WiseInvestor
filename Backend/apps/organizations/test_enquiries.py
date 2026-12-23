from django.test import TestCase
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient
from apps.accounts.models import User
from apps.organizations.models import Organization


class OrganizationEnquiryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.api = APIClient()
        self.url = "/api/v1/organizations/enquiries/"
        self.data = {"organization_name":"Fixture Firm","contact_name":"Fixture Contact","email":"contact@example.test","requirements":"Need an analyst workspace."}

    def test_public_write_only_and_no_tenant_provisioning(self):
        before = Organization.objects.count()
        response = self.api.post(self.url, self.data, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("email", response.data["data"])
        self.assertEqual(self.api.get(self.url).status_code, 405)
        self.assertEqual(self.api.post(self.url, {**self.data, "email":"invalid"}, format="json").status_code, 400)
        self.assertEqual(Organization.objects.count(), before)
        from apps.organizations.models import OrganizationEnquiry
        self.assertEqual(OrganizationEnquiry.objects.get().status, "NEW")

    def test_admin_inbox_is_private_and_status_updates(self):
        self.assertEqual(self.api.post(self.url, self.data, format="json").status_code, 201)
        from apps.organizations.models import OrganizationEnquiry
        row = OrganizationEnquiry.objects.get()
        inbox = reverse("superadmin:enquiry_list")
        self.assertEqual(self.client.get(inbox).status_code, 302)
        ordinary = User.objects.create_user(email="ordinary@example.test", is_verified=True)
        self.client.force_login(ordinary)
        self.assertEqual(self.client.get(inbox).status_code, 403)
        self.assertEqual(self.client.post(inbox, {"id":row.pk,"status":"CONTACTED"}).status_code, 403)
        admin = User.objects.create_superuser(email="super@example.test", password="TestPass!1234", is_verified=True)
        self.client.force_login(admin)
        masked = self.client.get(inbox)
        self.assertContains(masked, "c***@e***.test")
        self.assertNotContains(masked, "contact@example.test")
        self.assertContains(self.client.get(inbox, {"reveal": row.pk}), "contact@example.test")
        self.assertEqual(self.client.post(inbox, {"id":row.pk,"status":"CONTACTED"}).status_code, 302)
        row.refresh_from_db()
        self.assertEqual(row.status, "CONTACTED")
