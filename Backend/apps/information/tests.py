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
        self.assertNotContains(detail, "Version 1")
        self.assertNotContains(detail, "Draft Version")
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
                "organization",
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

    def test_tenant_admin_mixin_scopes_information_records_by_organization(self):
        from types import SimpleNamespace
        from apps.accounts.models import Role
        from apps.organizations.models import OrganizationMembership

        org_a = Organization.objects.create(name="Org A", slug="org-a", code="ORGA")
        org_b = Organization.objects.create(name="Org B", slug="org-b", code="ORGB")
        org_admin_role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_ADMIN)
        OrganizationMembership.objects.create(
            organization=org_a,
            user=self.staff,
            role=org_admin_role,
            is_active=True,
        )

        page_a = InformationPage.objects.create(
            organization=org_a,
            slug="about-us",
            title="Org A About",
            content_blocks=VALID_BLOCKS,
        )
        page_b = InformationPage.objects.create(
            organization=org_b,
            slug="about-us",
            title="Org B About",
            content_blocks=VALID_BLOCKS,
        )
        page_global = InformationPage.objects.create(
            organization=None,
            slug="about-us",
            title="Global About",
            content_blocks=VALID_BLOCKS,
        )

        model_admin = InformationPageAdmin(InformationPage, admin.site)
        staff_req = SimpleNamespace(user=self.staff)
        super_req = SimpleNamespace(user=self.superuser)

        staff_qs = list(model_admin.get_queryset(staff_req))
        self.assertEqual(staff_qs, [page_a])
        self.assertTrue(model_admin.has_change_permission(staff_req, page_a))
        self.assertFalse(model_admin.has_change_permission(staff_req, page_b))
        self.assertFalse(model_admin.has_change_permission(staff_req, page_global))

        super_qs = list(model_admin.get_queryset(super_req))
        self.assertEqual(set(super_qs), {page_a, page_b, page_global})


class MultiTenantInformationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.web_client = Client()
        self.platform_org = Organization.objects.create(
            name="WiseInvestor Platform",
            slug="wiseinvestor-platform",
            code="PLATFORM",
            is_platform_org=True,
            is_active=True,
        )
        self.org_a = Organization.objects.create(
            name="Alpha Wealth",
            slug="alpha-wealth",
            code="ALPHA",
            description="Alpha advisory",
            is_active=True,
        )
        self.org_b = Organization.objects.create(
            name="Beta Capital",
            slug="beta-capital",
            code="BETA",
            description="Beta advisory",
            is_active=True,
        )
        self.inactive_org = Organization.objects.create(
            name="Dormant Partners",
            slug="dormant-partners",
            code="DORMANT",
            is_active=False,
        )

        # Global records (must remain preserved & strictly unscoped)
        self.global_about = InformationPage.objects.create(
            slug="about-us",
            title="Global About Us",
            summary="Global company info",
            content_blocks=[{"type": "paragraph", "text": "Global About text."}],
        )
        self.global_about.publish_as_current()

        self.global_faq = InformationFAQ.objects.create(
            question="Global FAQ?",
            answer="Global answer.",
            category="General",
        )
        self.global_faq.publish()

        self.global_ann = PublicAnnouncement.objects.create(
            title="Global Announcement",
            summary="Global announcement summary",
            content_blocks=[{"type": "paragraph", "text": "Global news."}],
        )
        self.global_ann.publish()

        self.global_disclosure = RiskDisclosure.objects.create(
            version="global-v1",
            title="Global Disclosure",
            content="Global risk content.",
            document_reference="GLOBAL-RD-1",
            effective_from=timezone.localdate() - timedelta(days=1),
            is_active=True,
        )

        # Org A records across all 6 required sections
        for slug, title, text in (
            ("about-us", "Alpha About Us", "Alpha company story"),
            ("how-it-works", "Alpha How It Works", "Alpha workflow"),
            ("help-support", "Alpha Help & Support", "Alpha support desk"),
        ):
            page = InformationPage.objects.create(
                organization=self.org_a,
                slug=slug,
                title=title,
                summary=f"{title} summary",
                content_blocks=[{"type": "paragraph", "text": text}],
            )
            page.publish_as_current()

        InformationPage.objects.create(
            organization=self.org_a,
            slug="secret-draft",
            title="Alpha Draft",
            summary="Unpublished",
            content_blocks=VALID_BLOCKS,
        )

        self.faq_a = InformationFAQ.objects.create(
            organization=self.org_a,
            question="Alpha FAQ?",
            answer="Alpha FAQ answer.",
            category="General",
        )
        self.faq_a.publish()
        InformationFAQ.objects.create(
            organization=self.org_a,
            question="Alpha Draft FAQ?",
            answer="Should stay hidden.",
            category="General",
        )

        self.ann_a = PublicAnnouncement.objects.create(
            organization=self.org_a,
            title="Alpha Announcement",
            summary="Alpha update",
            content_blocks=[{"type": "paragraph", "text": "Alpha announcement body"}],
        )
        self.ann_a.publish()
        PublicAnnouncement.objects.create(
            organization=self.org_a,
            title="Alpha Expired Announcement",
            summary="Expired",
            content_blocks=VALID_BLOCKS,
            published_at=timezone.now() - timedelta(days=3),
            expires_at=timezone.now() - timedelta(days=1),
            status=PublicationStatus.PUBLISHED,
        )

        self.disclosure_a = RiskDisclosure.objects.create(
            organization=self.org_a,
            version="alpha-v1",
            title="Alpha Risk Disclosure",
            content="Alpha disclosure details.",
            document_reference="ALPHA-RD-1",
            effective_from=timezone.localdate() - timedelta(days=1),
            is_active=True,
        )

        # Org B records across all 6 required sections
        for slug, title, text in (
            ("about-us", "Beta About Us", "Beta company story"),
            ("how-it-works", "Beta How It Works", "Beta workflow"),
            ("help-support", "Beta Help & Support", "Beta support desk"),
        ):
            page = InformationPage.objects.create(
                organization=self.org_b,
                slug=slug,
                title=title,
                summary=f"{title} summary",
                content_blocks=[{"type": "paragraph", "text": text}],
            )
            page.publish_as_current()

        self.faq_b = InformationFAQ.objects.create(
            organization=self.org_b,
            question="Beta FAQ?",
            answer="Beta FAQ answer.",
            category="General",
        )
        self.faq_b.publish()

        self.ann_b = PublicAnnouncement.objects.create(
            organization=self.org_b,
            title="Beta Announcement",
            summary="Beta update",
            content_blocks=[{"type": "paragraph", "text": "Beta announcement body"}],
        )
        self.ann_b.publish()

        self.disclosure_b = RiskDisclosure.objects.create(
            organization=self.org_b,
            version="beta-v1",
            title="Beta Risk Disclosure",
            content="Beta disclosure details.",
            document_reference="BETA-RD-1",
            effective_from=timezone.localdate() - timedelta(days=1),
            is_active=True,
        )

    def test_public_organization_discovery_lists_active_non_platform_orgs(self):
        response = self.client.get("/api/v1/organizations/")
        self.assertEqual(response.status_code, 200)
        slugs = [item["slug"] for item in response.data["data"]]
        self.assertEqual(slugs, ["alpha-wealth", "beta-capital"])
        self.assertNotIn("dormant-partners", slugs)
        self.assertNotIn("wiseinvestor-platform", slugs)

        filtered = self.client.get("/api/v1/organizations/?search=beta")
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(
            [item["slug"] for item in filtered.data["data"]],
            ["beta-capital"],
        )

    def test_tenant_information_is_strictly_isolated_across_all_sections(self):
        # Pages list and details for Org A
        pages_a = self.client.get(
            "/api/v1/information/pages/?organization_slug=alpha-wealth"
        )
        self.assertEqual(pages_a.status_code, 200)
        self.assertEqual(
            {item["title"] for item in pages_a.data["results"]},
            {"Alpha About Us", "Alpha How It Works", "Alpha Help & Support"},
        )
        for item in pages_a.data["results"]:
            self.assertEqual(item["organization_slug"], "alpha-wealth")
            self.assertEqual(item["organization_name"], "Alpha Wealth")

        for slug, expected_title in (
            ("about-us", "Alpha About Us"),
            ("how-it-works", "Alpha How It Works"),
            ("help-support", "Alpha Help & Support"),
        ):
            detail = self.client.get(
                f"/api/v1/information/pages/{slug}/?organization_slug=alpha-wealth"
            )
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.data["data"]["title"], expected_title)
            self.assertEqual(detail.data["data"]["organization_slug"], "alpha-wealth")

        # Org B via header also works and only returns Beta records
        pages_b = self.client.get(
            "/api/v1/information/pages/",
            HTTP_X_ORGANIZATION_SLUG="beta-capital",
        )
        self.assertEqual(pages_b.status_code, 200)
        self.assertEqual(
            {item["title"] for item in pages_b.data["results"]},
            {"Beta About Us", "Beta How It Works", "Beta Help & Support"},
        )

        # Drafts remain hidden per tenant
        self.assertEqual(
            self.client.get(
                "/api/v1/information/pages/secret-draft/?organization_slug=alpha-wealth"
            ).status_code,
            404,
        )

        # FAQs isolated
        faqs_a = self.client.get("/api/v1/information/faqs/?organization_slug=alpha-wealth")
        faqs_b = self.client.get("/api/v1/information/faqs/?organization_slug=beta-capital")
        self.assertEqual(
            [item["question"] for item in faqs_a.data["results"]],
            ["Alpha FAQ?"],
        )
        self.assertEqual(
            [item["question"] for item in faqs_b.data["results"]],
            ["Beta FAQ?"],
        )

        # Announcements isolated + expired hidden
        anns_a = self.client.get(
            "/api/v1/information/announcements/?organization_slug=alpha-wealth"
        )
        anns_b = self.client.get(
            "/api/v1/information/announcements/?organization_slug=beta-capital"
        )
        self.assertEqual(
            [item["title"] for item in anns_a.data["results"]],
            ["Alpha Announcement"],
        )
        self.assertEqual(
            [item["title"] for item in anns_b.data["results"]],
            ["Beta Announcement"],
        )

        # Risk Disclosures isolated
        rd_a = self.client.get(
            "/api/v1/information/risk-disclosure/?organization_slug=alpha-wealth"
        )
        rd_b = self.client.get(
            "/api/v1/information/risk-disclosure/?organization_slug=beta-capital"
        )
        self.assertEqual(
            [item["title"] for item in rd_a.data["data"]],
            ["Alpha Risk Disclosure"],
        )
        self.assertEqual(
            [item["title"] for item in rd_b.data["data"]],
            ["Beta Risk Disclosure"],
        )

    def test_global_records_are_preserved_and_never_mixed_with_tenants(self):
        # Unscoped API returns ONLY global records, never tenant records
        pages = self.client.get("/api/v1/information/pages/")
        self.assertEqual(
            [item["title"] for item in pages.data["results"]],
            ["Global About Us"],
        )
        faqs = self.client.get("/api/v1/information/faqs/")
        self.assertEqual(
            [item["question"] for item in faqs.data["results"]],
            ["Global FAQ?"],
        )
        anns = self.client.get("/api/v1/information/announcements/")
        self.assertEqual(
            [item["title"] for item in anns.data["results"]],
            ["Global Announcement"],
        )
        disclosures = self.client.get("/api/v1/information/risk-disclosure/")
        disclosure_titles = [item["title"] for item in disclosures.data["data"]]
        self.assertIn("Global Disclosure", disclosure_titles)
        self.assertNotIn("Alpha Risk Disclosure", disclosure_titles)
        self.assertNotIn("Beta Risk Disclosure", disclosure_titles)

        # Tenant with no custom 'contact-us' page does NOT fall back to global or other orgs
        self.assertEqual(
            self.client.get(
                "/api/v1/information/pages/contact-us/?organization_slug=alpha-wealth"
            ).status_code,
            404,
        )

    def test_invalid_inactive_platform_and_mismatched_organizations_are_rejected(self):
        cases = [
            ("/api/v1/information/pages/?organization_slug=does-not-exist", 404),
            ("/api/v1/information/pages/?organization_slug=wiseinvestor-platform", 404),
            ("/api/v1/information/pages/?organization_slug=dormant-partners", 403),
            ("/api/v1/information/pages/?organization_slug=", 400),
            ("/api/v1/information/pages/?organization_slug=invalid%20slug!", 400),
            ("/api/v1/information/pages/?organization_id=abc", 400),
            ("/api/v1/information/pages/?organization_id=0", 400),
            (
                f"/api/v1/information/pages/?organization_id={self.org_a.id}&organization_slug=beta-capital",
                400,
            ),
        ]
        for url, expected_status in cases:
            with self.subTest(url=url):
                res = self.client.get(url)
                self.assertEqual(res.status_code, expected_status)

    def test_public_website_respects_and_preserves_organization_context(self):
        index_a = self.web_client.get(
            reverse("information_web:index") + "?organization_slug=alpha-wealth"
        )
        self.assertEqual(index_a.status_code, 200)
        self.assertContains(index_a, "Alpha Wealth")
        self.assertContains(index_a, "Alpha About Us")
        self.assertNotContains(index_a, "Beta About Us")
        self.assertContains(index_a, "?organization_slug=alpha-wealth")

        about_b = self.web_client.get(
            reverse("information_web:page", kwargs={"slug": "about-us"})
            + "?organization_slug=beta-capital"
        )
        self.assertEqual(about_b.status_code, 200)
        self.assertContains(about_b, "Beta company story")
        self.assertNotContains(about_b, "Alpha company story")

        invalid_org = self.web_client.get(
            reverse("information_web:index") + "?organization_slug=dormant-partners"
        )
        self.assertEqual(invalid_org.status_code, 403)
        self.assertContains(invalid_org, "Organization unavailable", status_code=403)
