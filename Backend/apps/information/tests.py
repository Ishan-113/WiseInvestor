from datetime import timedelta

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.configuration.admin import (
    RiskDisclosureAdmin,
    UserDisclosureAcceptanceAdmin,
)
from apps.configuration.models import RiskDisclosure, UserDisclosureAcceptance
from apps.information.admin import InformationPageAdmin
from apps.information.content_blocks import validate_content_blocks
from apps.information.models import (
    InformationFAQ,
    InformationPage,
    PublicationStatus,
    PublicAnnouncement,
)
from apps.organizations.models import Organization


VALID_BLOCKS = [{"type": "paragraph", "text": "Public text."}]


class ContentBlockValidationTests(TestCase):
    def test_supported_blocks_are_accepted(self):
        validate_content_blocks(
            [
                {"type": "heading", "level": 2, "text": "Section"},
                {"type": "paragraph", "text": "Text"},
                {
                    "type": "image",
                    "url": "/media/image.png",
                    "alt": "Description",
                    "caption": "Caption",
                },
                {"type": "bullet_list", "items": ["One", "Two"]},
                {"type": "numbered_list", "items": ["One", "Two"]},
                {"type": "link", "label": "Link", "url": "https://example.test/"},
                {
                    "type": "call_to_action",
                    "label": "Continue",
                    "url": "/information/",
                },
            ]
        )

    def test_unknown_malformed_and_unsafe_blocks_are_rejected(self):
        invalid_blocks = [
            [{"type": "html", "html": "<script>alert(1)</script>"}],
            [{"type": "heading", "level": 7, "text": "Bad heading"}],
            [{"type": "paragraph", "text": "Text", "html": "<b>Text</b>"}],
            [{"type": "link", "label": "Unsafe", "url": "javascript:alert(1)"}],
            [{"type": "image", "url": "//example.test/image.png", "alt": "Image"}],
            [{"type": "bullet_list", "items": []}],
            {"type": "paragraph", "text": "Not a list"},
        ]
        for blocks in invalid_blocks:
            with self.subTest(blocks=blocks):
                with self.assertRaises(ValidationError):
                    validate_content_blocks(blocks)


class InformationModelTests(TestCase):
    def setUp(self):
        self.editor = User.objects.create_user(
            email="editor@example.test",
            password="NotARealPassword-123",
            first_name="Editor",
        )

    def test_page_publication_creates_immutable_current_versions(self):
        first = InformationPage.objects.create(
            slug="about",
            version=1,
            title="About",
            summary="First version",
            content_blocks=VALID_BLOCKS,
        )
        first.publish_as_current(actor=self.editor)

        second = first.create_next_draft_version(actor=self.editor)
        second.title = "About updated"
        second.summary = "Second version"
        second.content_blocks = [{"type": "paragraph", "text": "Updated text."}]
        second.save()
        second.publish_as_current()

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, PublicationStatus.PUBLISHED)
        self.assertFalse(first.is_current)
        self.assertEqual(first.content_blocks, VALID_BLOCKS)
        self.assertEqual(first.updated_by, self.editor)
        self.assertTrue(second.is_current)
        self.assertEqual(second.version, 2)

        first.title = "Overwritten"
        with self.assertRaises(ValidationError):
            first.save()

    def test_incomplete_page_cannot_be_published(self):
        page = InformationPage.objects.create(
            slug="incomplete",
            title="Incomplete",
            content_blocks=[],
        )
        with self.assertRaises(ValidationError):
            page.publish_as_current(actor=self.editor)
        page.refresh_from_db()
        self.assertEqual(page.status, PublicationStatus.DRAFT)
        self.assertFalse(page.is_current)

    def test_faq_and_announcement_require_complete_content_to_publish(self):
        faq = InformationFAQ.objects.create()
        with self.assertRaises(ValidationError):
            faq.publish(actor=self.editor)

        announcement = PublicAnnouncement.objects.create(
            title="Announcement",
            summary="Summary",
            content_blocks=VALID_BLOCKS,
            expires_at=timezone.now() - timedelta(days=1),
        )
        with self.assertRaises(ValidationError):
            announcement.publish(actor=self.editor)

    def test_announcement_expiry_must_follow_publication(self):
        now = timezone.now()
        announcement = PublicAnnouncement(
            title="Announcement",
            summary="Summary",
            content_blocks=VALID_BLOCKS,
            status=PublicationStatus.PUBLISHED,
            published_at=now,
            expires_at=now,
        )
        with self.assertRaises(ValidationError):
            announcement.full_clean()


class PublicInformationAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.page = InformationPage.objects.create(
            slug="published-page",
            title="Published page",
            summary="Page summary",
            content_blocks=VALID_BLOCKS,
        )
        self.page.publish_as_current()
        InformationPage.objects.create(
            slug="draft-page",
            title="Draft page",
            summary="Draft summary",
            content_blocks=VALID_BLOCKS,
        )
        archived_page = InformationPage.objects.create(
            slug="archived-page",
            title="Archived page",
            summary="Archived summary",
            content_blocks=VALID_BLOCKS,
        )
        archived_page.publish_as_current()
        archived_page.archive()

    def test_anonymous_apis_only_return_published_information(self):
        pages = self.client.get("/api/v1/information/pages/")
        self.assertEqual(pages.status_code, 200)
        page_slugs = [item["slug"] for item in pages.data["results"]]
        self.assertEqual(page_slugs, ["published-page"])
        self.assertNotIn("archived-page", page_slugs)
        self.assertEqual(
            self.client.get("/api/v1/information/pages/draft-page/").status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/api/v1/information/pages/published-page/").data["data"][
                "version"
            ],
            1,
        )

    def test_faqs_and_announcements_hide_drafts_and_expired_announcements(self):
        faq = InformationFAQ.objects.create(
            question="Published question?",
            answer="Published answer.",
            category="General",
        )
        faq.publish()
        InformationFAQ.objects.create(
            question="Draft question?",
            answer="Draft answer.",
            category="General",
        )

        current_announcement = PublicAnnouncement.objects.create(
            title="Current announcement",
            summary="Current summary",
            content_blocks=VALID_BLOCKS,
        )
        current_announcement.publish()
        expired_announcement = PublicAnnouncement.objects.create(
            title="Expired announcement",
            summary="Expired summary",
            content_blocks=VALID_BLOCKS,
            published_at=timezone.now() - timedelta(days=3),
            expires_at=timezone.now() - timedelta(days=1),
            status=PublicationStatus.PUBLISHED,
        )
        self.assertIsNotNone(expired_announcement.pk)

        faq_response = self.client.get("/api/v1/information/faqs/?category=General")
        announcement_response = self.client.get(
            "/api/v1/information/announcements/"
        )
        self.assertEqual(
            [item["question"] for item in faq_response.data["results"]],
            ["Published question?"],
        )
        self.assertEqual(
            [item["title"] for item in announcement_response.data["results"]],
            ["Current announcement"],
        )

    def test_public_risk_disclosures_are_read_only_global_content(self):
        disclosure = RiskDisclosure.objects.create(
            version="public-version",
            title="Public disclosure",
            content="Public risk text.",
            document_reference="PUBLIC-REF",
            effective_from=timezone.localdate() - timedelta(days=1),
            is_active=True,
        )
        organization = Organization.objects.create(
            name="Tenant",
            slug="tenant",
            code="TENANT",
        )
        RiskDisclosure.objects.create(
            organization=organization,
            version="tenant-version",
            title="Tenant disclosure",
            content="Tenant-only text.",
            document_reference="TENANT-REF",
            effective_from=timezone.localdate() - timedelta(days=1),
            is_active=True,
        )

        response = self.client.get("/api/v1/information/risk-disclosure/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "public-version",
            [item["version"] for item in response.data["data"]],
        )
        self.assertNotIn(
            "tenant-version",
            [item["version"] for item in response.data["data"]],
        )
        self.assertNotIn("accepted", response.data["data"][0])

        accept_response = self.client.post(
            f"/api/v1/config/disclosures/{disclosure.id}/accept/"
        )
        self.assertEqual(accept_response.status_code, 401)
        self.assertFalse(disclosure.acceptances.exists())
        self.assertEqual(
            self.client.get("/api/v1/information/enquiries/").status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/api/v1/information/acceptances/").status_code,
            404,
        )


class PublicInformationWebsiteTests(TestCase):
    def test_public_website_renders_published_content_only(self):
        page = InformationPage.objects.create(
            slug="website-page",
            title="Website page",
            summary="Website summary",
            content_blocks=VALID_BLOCKS,
        )
        page.publish_as_current()
        escaped_page = InformationPage.objects.create(
            slug="escaped-page",
            title="Escaped page",
            summary="Plain text content",
            content_blocks=[
                {"type": "paragraph", "text": "<script>alert(1)</script>"}
            ],
        )
        escaped_page.publish_as_current()
        InformationPage.objects.create(
            slug="website-draft",
            title="Website draft",
            summary="Draft",
            content_blocks=VALID_BLOCKS,
        )
        faq = InformationFAQ.objects.create(question="Public FAQ?", answer="Answer.")
        faq.publish()
        announcement = PublicAnnouncement.objects.create(
            title="Public announcement",
            summary="Announcement summary",
            content_blocks=VALID_BLOCKS,
        )
        announcement.publish()
        expired_announcement = PublicAnnouncement.objects.create(
            title="Expired website announcement",
            summary="Expired summary",
            content_blocks=VALID_BLOCKS,
            published_at=timezone.now() - timedelta(days=3),
            expires_at=timezone.now() - timedelta(days=1),
            status=PublicationStatus.PUBLISHED,
        )
        self.assertIsNotNone(expired_announcement.pk)

        client = Client()
        index = client.get(reverse("information_web:index"))
        detail = client.get(reverse("information_web:page", kwargs={"slug": "website-page"}))
        escaped_detail = client.get(
            reverse("information_web:page", kwargs={"slug": "escaped-page"})
        )
        draft_detail = client.get(
            reverse("information_web:page", kwargs={"slug": "website-draft"})
        )
        faq_page = client.get(reverse("information_web:faqs"))
        announcement_page = client.get(reverse("information_web:announcements"))
        announcement_detail = client.get(
            reverse(
                "information_web:announcement-detail",
                kwargs={"announcement_id": announcement.id},
            )
        )

        self.assertEqual(index.status_code, 200)
        self.assertContains(index, "Website page")
        self.assertNotContains(index, "Website draft")
        self.assertEqual(detail.status_code, 200)
        self.assertContains(
            escaped_detail,
            "&lt;script&gt;alert(1)&lt;/script&gt;",
        )
        self.assertNotContains(escaped_detail, "<script>alert(1)</script>")
        self.assertEqual(draft_detail.status_code, 404)
        self.assertContains(faq_page, "Public FAQ?")
        self.assertContains(announcement_page, "Public announcement")
        self.assertNotContains(announcement_page, "Expired website announcement")
        self.assertEqual(announcement_detail.status_code, 200)

    def test_unpublished_catalog_page_has_graceful_unavailable_response(self):
        response = Client().get(
            reverse("information_web:page", kwargs={"slug": "about-us"})
        )
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Content not published", status_code=404)
        self.assertContains(
            response,
            "Approved information for this page has not been published.",
            status_code=404,
        )


class InformationAdminPermissionTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            email="staff@example.test",
            password="NotARealPassword-123",
            first_name="Staff",
            is_staff=True,
        )
        self.superuser = User.objects.create_user(
            email="superuser@example.test",
            password="NotARealPassword-123",
            first_name="Superuser",
            is_staff=True,
            is_superuser=True,
        )
        self.admin_url = reverse("admin:information_informationpage_changelist")

    def test_admin_requires_model_permissions(self):
        client = Client()
        client.force_login(self.staff)
        self.assertEqual(client.get(self.admin_url).status_code, 403)

        client.force_login(self.superuser)
        self.assertEqual(client.get(self.admin_url).status_code, 200)

    def test_admin_publish_action_uses_model_validation(self):
        page = InformationPage.objects.create(
            slug="admin-page",
            title="Admin page",
            summary="Admin summary",
            content_blocks=VALID_BLOCKS,
        )
        model_admin = InformationPageAdmin(InformationPage, admin.site)
        request = Client()
        request.force_login(self.superuser)
        response = request.post(
            self.admin_url,
            {
                "action": "publish_pages_as_current",
                "_selected_action": [page.pk],
                "index": 0,
            },
        )
        self.assertIn(response.status_code, (200, 302))
        page.refresh_from_db()
        self.assertEqual(page.status, PublicationStatus.PUBLISHED)
        self.assertTrue(page.is_current)
        self.assertEqual(
            model_admin.get_readonly_fields(
                None,
                page,
            ),
            model_admin.readonly_fields
            + [
                "slug",
                "version",
                "title",
                "summary",
                "content_blocks",
                "effective_from",
                "display_order",
            ],
        )

        incomplete_page = InformationPage.objects.create(
            slug="incomplete-admin-page",
            title="Incomplete page",
            summary="Missing content",
        )
        response = request.post(
            self.admin_url,
            {
                "action": "publish_pages_as_current",
                "_selected_action": [incomplete_page.pk],
                "index": 0,
            },
        )
        self.assertIn(response.status_code, (200, 302))
        incomplete_page.refresh_from_db()
        self.assertEqual(incomplete_page.status, PublicationStatus.DRAFT)
        self.assertFalse(incomplete_page.is_current)

    def test_existing_risk_disclosure_content_is_immutable_in_admin(self):
        disclosure = RiskDisclosure.objects.create(
            version="admin-version",
            title="Admin disclosure",
            content="Existing text",
            document_reference="ADMIN-REF",
            effective_from=timezone.localdate(),
        )
        risk_admin = RiskDisclosureAdmin(RiskDisclosure, admin.site)
        readonly = risk_admin.get_readonly_fields(None, disclosure)
        for field in ("version", "title", "content", "document_reference", "effective_from"):
            self.assertIn(field, readonly)
        self.assertFalse(risk_admin.has_delete_permission(None, disclosure))

    def test_disclosure_acceptance_history_is_read_only_in_admin(self):
        user = User.objects.create_user(
            email="acceptance@example.test",
            password="NotARealPassword-123",
            first_name="Acceptance",
        )
        disclosure = RiskDisclosure.objects.create(
            version="acceptance-version",
            title="Acceptance disclosure",
            content="Disclosure text",
            document_reference="ACCEPTANCE-REF",
            effective_from=timezone.localdate(),
        )
        acceptance = UserDisclosureAcceptance.objects.create(
            user=user,
            disclosure=disclosure,
            acceptance_context={"source": "test"},
        )
        acceptance_admin = UserDisclosureAcceptanceAdmin(
            UserDisclosureAcceptance,
            admin.site,
        )

        self.assertFalse(acceptance_admin.has_add_permission(None))
        self.assertFalse(acceptance_admin.has_delete_permission(None, acceptance))
        self.assertEqual(
            set(acceptance_admin.get_readonly_fields(None, acceptance)),
            {"user", "disclosure", "accepted_at", "acceptance_context"},
        )
