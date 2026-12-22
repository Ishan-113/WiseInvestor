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

    def test_organization_admin_explains_why_code_is_required(self):
        response = self.client.get(reverse("admin:organizations_organization_add"))
        self.assertContains(response, "Unique organization identifier")
        self.assertContains(response, "slug is used in portal URLs")
        self.assertTrue(response.context["adminform"].form.fields["code"].required)
