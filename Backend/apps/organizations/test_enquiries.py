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
        self.data = {"organization_name":"Fixture Firm","contact_name":"Fixture Contact","email":"contact@example.test","phone":"+91 9000000000","requirements":"Need an analyst workspace."}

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


    def test_all_five_public_fields_are_required_and_trimmed(self):
        from apps.organizations.models import OrganizationEnquiry
        for field in self.data:
            for malformed in ({k: v for k, v in self.data.items() if k != field},
                              {**self.data, field: "  "}):
                cache.clear()
                response = self.api.post(self.url, malformed, format="json")
                self.assertEqual(response.status_code, 400, (field, response.data))
        self.assertFalse(OrganizationEnquiry.objects.exists())
        cache.clear()
        response = self.api.post(self.url, {k: "  " + v + "  " for k, v in self.data.items()}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(OrganizationEnquiry.objects.get().phone, self.data["phone"])
        self.assertEqual(OrganizationEnquiry.objects.get().requirements, self.data["requirements"])

    def test_enquiry_conversion_is_private_prefilled_and_once_only(self):
        from apps.organizations.models import OrganizationEnquiry
        row = OrganizationEnquiry.objects.create(**self.data)
        inbox = reverse("superadmin:enquiry_list")
        create_url = reverse("superadmin:org_create")
        before = Organization.objects.count()
        self.assertEqual(self.client.get(create_url, {"enquiry": row.pk}).status_code, 302)
        ordinary = User.objects.create_user(email="ordinary2@example.test", is_verified=True)
        self.client.force_login(ordinary)
        self.assertEqual(self.client.get(create_url, {"enquiry": row.pk}).status_code, 403)
        self.assertEqual(self.client.post(create_url, {"enquiry_id": row.pk}).status_code, 403)
        admin = User.objects.create_superuser(email="admin2@example.test", password="TestPass!1234", is_verified=True)
        self.client.force_login(admin)
        response = self.client.get(inbox)
        self.assertContains(response, f"{create_url}?enquiry={row.pk}")
        self.assertContains(response, "Mark contacted")
        self.assertNotContains(response, ">Save<")
        self.assertNotContains(response, self.data["email"])
        response = self.client.get(create_url, {"enquiry": row.pk})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        form = response.context["form"]
        self.assertEqual(form["name"].value(), row.organization_name)
        self.assertEqual(form["contact_email"].value(), row.email)
        self.assertEqual(form["admin_email"].value(), row.email)
        self.assertEqual(form["admin_first_name"].value(), "Fixture")
        self.assertEqual(form["admin_last_name"].value(), "Contact")
        self.assertIsNone(form["admin_password"].value())
        # Requirements are private enquiry context, not published organization copy.
        self.assertFalse(form["description"].value())
        self.assertContains(response, row.requirements)
        self.assertEqual(Organization.objects.count(), before)
        self.assertEqual(self.client.post(create_url, {"enquiry_id": row.pk, "name":row.organization_name}).status_code, 200)
        self.assertEqual(Organization.objects.count(), before)
        submitted = {"enquiry_id": row.pk, "name": row.organization_name, "code": "FIXTURE",
                     "slug": "fixture-firm", "contact_email": row.email, "admin_email": row.email,
                     "admin_first_name": "Fixture", "admin_last_name": "Contact",
                     "admin_password": "StrongFixturePass!24", "is_active": "on"}
        response = self.client.post(create_url, submitted)
        self.assertEqual(response.status_code, 302, response.context)
        row.refresh_from_db()
        org = Organization.objects.get(code="FIXTURE")
        self.assertEqual(row.created_organization_id, org.pk)
        self.assertEqual(row.status, "CLOSED")
        self.assertEqual(Organization.objects.count(), before + 1)
        self.assertContains(self.client.get(inbox), "View Organization")
        self.assertRedirects(self.client.get(create_url, {"enquiry": row.pk}), reverse("superadmin:org_detail", kwargs={"org_id":org.pk}), fetch_redirect_response=False)
        self.assertRedirects(self.client.post(create_url, {**submitted, "name": "Another Firm", "code": "OTHER", "slug": "other-firm"}), reverse("superadmin:org_detail", kwargs={"org_id":org.pk}), fetch_redirect_response=False)
        self.assertEqual(Organization.objects.count(), before + 1)
        self.assertEqual(self.client.post(inbox, {"id": row.pk, "status": "NEW"}).status_code, 302)
        row.refresh_from_db()
        self.assertEqual(row.status, "CLOSED")
        repeated = OrganizationEnquiry.objects.create(**self.data)
        result = self.client.post(create_url, {**submitted, "enquiry_id": repeated.pk,
                                               "code": "OTHER", "slug": "other-firm"})
        self.assertContains(result, "An organization with this name and contact email already exists")
        self.assertEqual(Organization.objects.count(), before + 1)

    def test_legacy_incomplete_enquiry_remains_readable(self):
        from apps.organizations.models import OrganizationEnquiry
        row = OrganizationEnquiry.objects.create(organization_name="Legacy", contact_name="Contact", email="legacy@example.test")
        admin = User.objects.create_superuser(email="admin3@example.test", password="TestPass!1234", is_verified=True)
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("superadmin:enquiry_list")), "Legacy")
        self.assertEqual(row.phone, "")
        self.assertEqual(row.requirements, "")


    def test_reject_is_distinct_and_must_be_reopened_before_conversion(self):
        from apps.organizations.models import OrganizationEnquiry
        row = OrganizationEnquiry.objects.create(**self.data)
        admin = User.objects.create_superuser(email="reject@example.test", password="TestPass!1234", is_verified=True)
        self.client.force_login(admin)
        inbox = reverse("superadmin:enquiry_list")
        create_url = reverse("superadmin:org_create")
        before = Organization.objects.count()
        self.assertContains(self.client.get(inbox), "Reject request")
        result = self.client.post(inbox, {"id": row.pk, "status": "REJECTED"})
        self.assertEqual(result.status_code, 302)
        row.refresh_from_db()
        self.assertEqual(row.status, "REJECTED")
        self.assertContains(self.client.get(inbox), "Rejected")
        self.assertNotContains(self.client.get(inbox), f"{create_url}?enquiry={row.pk}")
        self.assertEqual(self.client.get(create_url, {"enquiry": row.pk}).status_code, 302)
        self.assertEqual(self.client.post(create_url, {"enquiry_id": row.pk}).status_code, 302)
        self.assertEqual(Organization.objects.count(), before)
        self.assertEqual(self.client.post(inbox, {"id": row.pk, "status": "NEW"}).status_code, 302)
        self.assertContains(self.client.get(inbox), f"{create_url}?enquiry={row.pk}")

    def test_delete_requires_confirmation_post_and_protects_converted_enquiries(self):
        from apps.organizations.models import OrganizationEnquiry
        row = OrganizationEnquiry.objects.create(**self.data)
        other = OrganizationEnquiry.objects.create(**{**self.data, "organization_name": "Another Firm"})
        org = Organization.objects.create(name="Existing fixture", code="EXISTING", slug="existing-fixture")
        converted = OrganizationEnquiry.objects.create(
            **{**self.data, "organization_name": "Converted Firm"}, created_organization=org, status="CLOSED")
        inbox = reverse("superadmin:enquiry_list")
        ordinary = User.objects.create_user(email="ordinary-delete@example.test", is_verified=True)
        self.client.force_login(ordinary)
        self.assertEqual(self.client.get(inbox, {"confirm_delete": row.pk}).status_code, 403)
        self.assertEqual(self.client.post(inbox, {"id": row.pk, "action": "delete", "confirm_delete": row.pk}).status_code, 403)
        admin = User.objects.create_superuser(email="delete@example.test", password="TestPass!1234", is_verified=True)
        self.client.force_login(admin)
        self.assertContains(self.client.get(inbox), f"?confirm_delete={row.pk}")
        self.assertNotContains(self.client.get(inbox), f"?confirm_delete={converted.pk}")
        response = self.client.get(inbox, {"confirm_delete": row.pk})
        self.assertContains(response, "Permanently delete enquiry")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertTrue(OrganizationEnquiry.objects.filter(pk=row.pk).exists())
        self.assertEqual(self.client.post(inbox, {"id": row.pk, "action": "delete"}).status_code, 400)
        self.assertTrue(OrganizationEnquiry.objects.filter(pk=row.pk).exists())
        self.assertEqual(self.client.post(inbox, {"id": row.pk, "action": "delete", "confirm_delete": row.pk}).status_code, 302)
        self.assertFalse(OrganizationEnquiry.objects.filter(pk=row.pk).exists())
        self.assertTrue(OrganizationEnquiry.objects.filter(pk=other.pk).exists())
        self.assertEqual(self.client.post(inbox, {"id": converted.pk, "action": "delete",
                                                 "confirm_delete": converted.pk}).status_code, 409)
        self.assertTrue(OrganizationEnquiry.objects.filter(pk=converted.pk).exists())
        self.assertTrue(Organization.objects.filter(pk=org.pk).exists())
