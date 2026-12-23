"""Native Django admin presentation and input stay local; storage stays UTC."""
from datetime import datetime, timezone as datetime_timezone

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.research.models import ResearchArticle


class NativeAdminLocalTimeTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            email="admin-time@example.invalid", password=None,
        )
        self.client.force_login(self.admin)
        self.article = ResearchArticle.objects.create(
            title="Time-zone example", body="Test body", author=self.admin,
            published_at=datetime(2026, 12, 21, 23, 0, tzinfo=datetime_timezone.utc),
        )

    def test_admin_form_and_list_display_ist_including_date_rollover(self):
        change = reverse("admin:research_researcharticle_change", args=[self.article.pk])
        with timezone.override("UTC"):
            response = self.client.get(change)
            self.assertContains(response, 'data-admin-utc-offset="19800"')
            self.assertContains(response, 'value="2026-12-22"')
            self.assertContains(response, 'value="04:30:00"')
            self.assertContains(response, "Times shown in IST")
            listing = self.client.get(reverse("admin:research_researcharticle_changelist"))
            self.assertContains(listing, "4:30 a.m.")
            self.assertEqual(timezone.get_current_timezone_name(), "UTC")

    def test_admin_post_interprets_entered_times_as_ist_and_preserves_utc_storage(self):
        response = self.client.post(
            reverse("admin:research_researcharticle_change", args=[self.article.pk]),
            {
                "title": self.article.title, "body": self.article.body, "author": self.admin.pk,
                "visibility": self.article.visibility, "status": self.article.status,
                "published_at_0": "2026-12-22", "published_at_1": "09:15:00",
                "_save": "Save",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.article.refresh_from_db()
        self.assertEqual(self.article.published_at.utcoffset().total_seconds(), 0)
        self.assertEqual(self.article.published_at, datetime(2026, 12, 22, 3, 45, tzinfo=datetime_timezone.utc))

    def test_organization_admin_code_is_generated_and_password_required(self):
        from apps.organizations.models import Organization, OrganizationMembership
        url = reverse("admin:organizations_organization_add")
        response = self.client.get(url)
        self.assertContains(response, "Unique organization identifier")
        form = response.context["adminform"].form
        self.assertFalse(form.fields["code"].required)
        self.assertTrue(form.fields["admin_password"].required)
        self.assertTrue(form.fields["admin_email"].required)
        data = {
            "name":"Example Firm", "slug":"example-firm", "code":"",
            "settings":"{}", "is_active":"on", "admin_email":"owner@example.test",
            "memberships-TOTAL_FORMS":"0", "memberships-INITIAL_FORMS":"0",
            "memberships-MIN_NUM_FORMS":"0", "memberships-MAX_NUM_FORMS":"1000",
        }
        invalid = self.client.post(url, data)
        self.assertContains(invalid, "This field is required")
        self.assertFalse(Organization.objects.filter(slug="example-firm").exists())
        result = self.client.post(url, {**data, "admin_password":"SecureFixturePassword!123"})
        self.assertEqual(result.status_code, 302, result.context and result.context["adminform"].form.errors)
        org = Organization.objects.get(slug="example-firm")
        self.assertEqual(org.code, "EXAMPLEFIRM")
        member = OrganizationMembership.objects.get(organization=org, user__email="owner@example.test")
        self.assertEqual(member.role.role_name, "ORG_ADMIN")
        self.assertTrue(member.user.check_password("SecureFixturePassword!123"))
        from django.test import Client
        self.assertTrue(member.user.groups.filter(name="ORG_ADMIN").exists())
        self.assertTrue(member.user.has_perm("organizations.view_organization"))
        self.assertFalse(member.user.is_superuser)
        browser = Client()
        login = browser.post(reverse("org_portal:login", kwargs={"organization_slug":org.slug}),
                             {"email":member.user.email,"password":"SecureFixturePassword!123"}, follow=True)
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.request["PATH_INFO"], f"/o/{org.slug}/dashboard/")



    def test_new_org_superadmin_portal_creates_missing_role_group_and_dashboard_access(self):
        from django.contrib.auth.models import Group
        from django.test import Client
        from apps.organizations.models import Organization, OrganizationMembership
        self.assertFalse(Group.objects.filter(name="ORG_ADMIN").exists())
        payload = {
            "name":"New Firm", "slug":"new-firm", "code":"NEWFIRM",
            "is_active":"on", "admin_email":"owner-new@example.test",
            "admin_password":"SecureFixturePassword!123",
        }
        response = self.client.post(reverse("superadmin:org_create"), payload)
        self.assertEqual(response.status_code, 302)
        org = Organization.objects.get(slug="new-firm")
        member = OrganizationMembership.objects.get(organization=org, user__email=payload["admin_email"])
        self.assertEqual(member.role.role_name, "ORG_ADMIN")
        self.assertTrue(member.user.groups.filter(name="ORG_ADMIN").exists())
        self.assertTrue(member.user.has_perm("organizations.view_organization"))
        self.assertFalse(member.user.is_superuser)
        browser = Client()
        response = browser.post(reverse("org_portal:login", kwargs={"organization_slug":org.slug}),
                                {"email":payload["admin_email"], "password":payload["admin_password"]}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request["PATH_INFO"], f"/o/{org.slug}/dashboard/")
        self.assertEqual(browser.get("/superadmin/").status_code, 403)
