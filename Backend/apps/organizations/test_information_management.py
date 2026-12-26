"""End-to-end tests for Organization Portal Information Management & tenant isolation."""
from datetime import date
import importlib
import json

from django.apps import apps as django_apps
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.html import escape
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.audit.models import AdminAuditLog
from apps.configuration.models import RiskDisclosure, UserDisclosureAcceptance
from apps.information.models import (
    InformationFAQ,
    InformationPage,
    PublicationStatus,
    PublicAnnouncement,
)
from apps.organizations.models import Organization
from apps.organizations.portal_utils import format_org_activity_log
from apps.organizations.services import add_or_update_member


EXPECTED_PAGE_TITLES = [
    "About Us",
    "How It Works",
    "Contact Us",
    "Terms & Conditions",
    "Refund & Cancellation Policy",
    "Privacy Policy",
    "Cookie & Browser Storage Policy",
    "Investor Charter",
    "Disclaimer",
    "Grievance Redressal",
    "Help & Support",
    "Subscription Information",
    "Broker Connection Guide",
    "Customer Reviews",
]
EXPECTED_RESOURCE_TITLES = ["FAQs", "Announcements", "Risk Disclosure"]


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
)
class OrganizationInformationManagementTests(TestCase):
    def setUp(self):
        self.password = "StrongPass!123"

        self.superadmin = User.objects.create_user(
            email="superadmin@wiseinvestor.test",
            password=self.password,
            first_name="Platform",
            last_name="SuperAdmin",
            is_verified=True,
            is_active=True,
            is_staff=True,
            is_superuser=True,
        )
        assign_role(self.superadmin, Role.RoleName.SUPER_ADMIN)

        self.org_alpha = Organization.objects.create(
            name="Alpha Advisory",
            code="ALPHA01",
            slug="alpha-advisory",
            contact_email="alpha@test.in",
            is_active=True,
        )
        self.org_beta = Organization.objects.create(
            name="Beta Capital",
            code="BETA01",
            slug="beta-capital",
            contact_email="beta@test.in",
            is_active=True,
        )

        self.alpha_admin = User.objects.create_user(
            email="admin@alpha.test",
            password=self.password,
            first_name="Alpha",
            last_name="Admin",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=self.alpha_admin,
            role_name=Role.RoleName.ORG_ADMIN,
            is_active=True,
        )

        self.beta_admin = User.objects.create_user(
            email="admin@beta.test",
            password=self.password,
            first_name="Beta",
            last_name="Admin",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_beta,
            user=self.beta_admin,
            role_name=Role.RoleName.ORG_ADMIN,
            is_active=True,
        )

        self.analyst = User.objects.create_user(
            email="analyst@alpha.test",
            password=self.password,
            first_name="Research",
            last_name="Analyst",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=self.analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            is_active=True,
        )

        self.support = User.objects.create_user(
            email="support@alpha.test",
            password=self.password,
            first_name="Support",
            last_name="User",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=self.support,
            role_name=Role.RoleName.SUPPORT,
            is_active=True,
        )

        self.org_member = User.objects.create_user(
            email="member@alpha.test",
            password=self.password,
            first_name="Org",
            last_name="Member",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=self.org_member,
            role_name=Role.RoleName.ORG_MEMBER,
            is_active=True,
        )

    def _login_portal(self, user: User, org: Organization) -> Client:
        client = Client()
        res = client.post(
            reverse("org_portal:login", kwargs={"organization_slug": org.slug}),
            {"email": user.email, "password": self.password},
            follow=True,
        )
        self.assertEqual(res.status_code, 200)
        return client

    def test_platform_information_management_uses_global_records_only(self):
        client = Client()
        self.assertEqual(client.get("/superadmin/information/").status_code, 302)
        client.force_login(self.alpha_admin)
        self.assertEqual(client.get("/superadmin/information/").status_code, 403)
        tenant = InformationPage.objects.create(
            organization=self.org_alpha, slug="about-us", title="Tenant only",
        )
        client.force_login(self.superadmin)
        index = client.get("/superadmin/information/")
        self.assertEqual(index.status_code, 200)
        self.assertEqual(
            [entry["title"] for entry in index.context["page_entries"]],
            [title for title in EXPECTED_PAGE_TITLES if title != "Customer Reviews"],
        )
        for entry in index.context["page_entries"]:
            if entry["slug"] in ("cookie-policy", "investor-charter"):
                self.assertEqual(entry["status_label"], "Not created")
                self.assertIsNone(entry["current_version"])
        for entry in index.context["page_entries"] + index.context["resource_entries"]:
            self.assertEqual(client.get(entry.get("editor_url", entry.get("url"))).status_code, 200)
        url = "/superadmin/information/pages/about-us/"
        result = client.post(url, {
            "title": "Platform About", "summary": "Global summary",
            "content_blocks": json.dumps([{"type": "paragraph", "text": "Global body"}]),
            "display_order": 0, "organization": self.org_alpha.pk,
        })
        self.assertEqual(result.status_code, 302)
        self.assertEqual(client.post(url + "publish/").status_code, 302)
        global_page = InformationPage.objects.get(organization=None, slug="about-us")
        self.assertTrue(global_page.is_current)
        tenant.refresh_from_db()
        self.assertEqual(tenant.title, "Tenant only")
        self.assertEqual(tenant.status, PublicationStatus.DRAFT)
        self.assertContains(Client().get("/information/about-us/"), "Global body")
        self.assertEqual(Client().get("/information/about-us/?organization_slug=alpha-advisory").status_code, 404)
        faq = InformationFAQ.objects.create(organization=self.org_alpha, question="Tenant FAQ")
        self.assertEqual(client.get(f"/superadmin/information/faqs/{faq.pk}/edit/").status_code, 404)

    def test_customer_reviews_are_public_only_after_tenant_publication(self):
        client = self._login_portal(self.alpha_admin, self.org_alpha)
        editor = reverse("org_portal:information_page", kwargs={"organization_slug": self.org_alpha.slug, "slug": "customer-reviews"})
        self.assertEqual(client.get(editor).status_code, 200)
        body = {"title": "Customer Reviews", "summary": "Published customer feedback", "content_blocks": json.dumps([{"type": "paragraph", "text": "Test review for Alpha"}]), "display_order": 0}
        self.assertEqual(client.post(editor, body).status_code, 302)
        public = APIClient()
        url = "/api/v1/information/pages/customer-reviews/"
        self.assertEqual(public.get(url, {"organization_slug": self.org_alpha.slug}).status_code, 404)
        self.assertEqual(client.post(editor + "publish/").status_code, 302)
        response = public.get(url, {"organization_slug": self.org_alpha.slug})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test review for Alpha")
        self.assertEqual(public.get(url, {"organization_slug": self.org_beta.slug}).status_code, 404)
        self.assertEqual(public.get(url).status_code, 404)
        self.assertEqual(client.post(editor + "archive/").status_code, 302)
        self.assertEqual(public.get(url, {"organization_slug": self.org_alpha.slug}).status_code, 404)

    def test_single_sidebar_item_and_exact_information_index_layout(self):
        client = self._login_portal(self.alpha_admin, self.org_alpha)
        index_url = reverse(
            "org_portal:information",
            kwargs={"organization_slug": self.org_alpha.slug},
        )
        res = client.get(index_url)
        self.assertEqual(res.status_code, 200)
        html = res.content.decode("utf-8")

        # Exactly ONE Information link in the portal sidebar
        self.assertEqual(html.count(f'href="{index_url}"'), 1)

        # Exact 14 Information Pages in exact order
        page_entries = res.context["page_entries"]
        self.assertEqual([entry["title"] for entry in page_entries], EXPECTED_PAGE_TITLES)

        # Exact 3 Resources in exact order
        resource_entries = res.context["resource_entries"]
        self.assertEqual(
            [entry["label"] for entry in resource_entries], EXPECTED_RESOURCE_TITLES
        )

        # Verify order in rendered HTML too
        positions = [
            html.index(escape(title))
            for title in EXPECTED_PAGE_TITLES + EXPECTED_RESOURCE_TITLES
        ]
        self.assertEqual(positions, sorted(positions))

        # Every single one of the 17 entries opens cleanly (200 OK)
        for entry in page_entries:
            with self.subTest(page=entry["slug"]):
                page_res = client.get(entry["editor_url"])
                self.assertEqual(page_res.status_code, 200)
        for entry in resource_entries:
            with self.subTest(resource=entry["key"]):
                resource_res = client.get(entry["url"])
                self.assertEqual(resource_res.status_code, 200)

    def test_all_information_pages_support_draft_versioning_publish_and_archive(self):
        client = self._login_portal(self.alpha_admin, self.org_alpha)
        page_entries = client.get(
            reverse(
                "org_portal:information",
                kwargs={"organization_slug": self.org_alpha.slug},
            )
        ).context["page_entries"]

        for entry in page_entries:
            slug = entry["slug"]
            title = entry["title"]
            page_url = reverse(
                "org_portal:information_page",
                kwargs={"organization_slug": self.org_alpha.slug, "slug": slug},
            )
            with self.subTest(slug=slug):
                # 1. Create draft v1 (including image attachment + link + paragraph blocks)
                blocks_v1 = [
                    {"type": "paragraph", "text": f"{title} content for Alpha."},
                    {
                        "type": "image",
                        "url": "/media/alpha/banner.png",
                        "alt": f"{title} banner",
                        "caption": "Attachment caption",
                    },
                    {
                        "type": "link",
                        "label": "Reference",
                        "url": "https://alpha.example.test/docs",
                    },
                ]
                create_res = client.post(
                    page_url,
                    {
                        "title": title,
                        "summary": f"{title} summary v1",
                        "content_blocks": json.dumps(blocks_v1),
                        "effective_from": "2026-01-15",
                        "display_order": "1",
                    },
                    follow=True,
                )
                self.assertEqual(create_res.status_code, 200)
                self.assertContains(create_res, escape(f"Created draft v1 for {title}."))
                v1 = InformationPage.objects.get(
                    organization=self.org_alpha, slug=slug, version=1
                )
                self.assertEqual(v1.status, PublicationStatus.DRAFT)
                self.assertEqual(v1.content_blocks, blocks_v1)

                # 2. Edit draft v1
                edit_res = client.post(
                    page_url,
                    {
                        "title": f"{title} Revised",
                        "summary": f"{title} summary v1 edited",
                        "content_blocks": json.dumps(blocks_v1),
                        "effective_from": "2026-01-16",
                        "display_order": "2",
                    },
                    follow=True,
                )
                self.assertEqual(edit_res.status_code, 200)
                self.assertContains(edit_res, escape(f"Saved draft v1 for {title}."))
                v1.refresh_from_db()
                self.assertEqual(v1.title, f"{title} Revised")

                # 3. Publish v1
                publish_url = reverse(
                    "org_portal:information_page_action",
                    kwargs={
                        "organization_slug": self.org_alpha.slug,
                        "slug": slug,
                        "action": "publish",
                    },
                )
                pub_res = client.post(publish_url, follow=True)
                self.assertEqual(pub_res.status_code, 200)
                self.assertContains(pub_res, escape(f"Published v1 of {title}."))
                v1.refresh_from_db()
                self.assertEqual(v1.status, PublicationStatus.PUBLISHED)
                self.assertTrue(v1.is_current)

                # Published version remains immutable
                v1.title = "Mutated directly"
                with self.assertRaises(ValidationError):
                    v1.save()
                v1.refresh_from_db()

                # 4. Submitting form creates next draft v2 without overwriting live v1
                blocks_v2 = [{"type": "paragraph", "text": f"{title} v2 draft text."}]
                v2_res = client.post(
                    page_url,
                    {
                        "title": f"{title} v2",
                        "summary": f"{title} summary v2",
                        "content_blocks": json.dumps(blocks_v2),
                        "effective_from": "2026-02-01",
                        "display_order": "2",
                    },
                    follow=True,
                )
                self.assertEqual(v2_res.status_code, 200)
                self.assertContains(v2_res, escape(f"Created draft v2 for {title}."))
                v1.refresh_from_db()
                v2 = InformationPage.objects.get(
                    organization=self.org_alpha, slug=slug, version=2
                )
                self.assertTrue(v1.is_current)
                self.assertEqual(v2.status, PublicationStatus.DRAFT)

                # 5. Publish v2 -> v1 becomes historical non-current, v2 becomes current
                pub2_res = client.post(publish_url, follow=True)
                self.assertEqual(pub2_res.status_code, 200)
                self.assertContains(pub2_res, escape(f"Published v2 of {title}."))
                v1.refresh_from_db()
                v2.refresh_from_db()
                self.assertFalse(v1.is_current)
                self.assertTrue(v2.is_current)

        # Verify incomplete page cannot bypass publication validation
        about_url = reverse(
            "org_portal:information_page",
            kwargs={"organization_slug": self.org_alpha.slug, "slug": "about-us"},
        )
        client.post(
            about_url,
            {
                "title": "About Us Empty",
                "summary": "",
                "content_blocks": "[]",
                "display_order": "1",
            },
        )
        bad_pub = client.post(
            reverse(
                "org_portal:information_page_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "slug": "about-us",
                    "action": "publish",
                },
            ),
            follow=True,
        )
        self.assertEqual(bad_pub.status_code, 200)
        self.assertContains(bad_pub, "A summary is required before publication.")

        # Archive works on published current page (using contact-us)
        archive_res = client.post(
            reverse(
                "org_portal:information_page_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "slug": "contact-us",
                    "action": "archive",
                },
            ),
            follow=True,
        )
        self.assertEqual(archive_res.status_code, 200)
        self.assertContains(archive_res, "Archived v2 of Contact Us.")
        contact_v2 = InformationPage.objects.get(
            organization=self.org_alpha, slug="contact-us", version=2
        )
        self.assertEqual(contact_v2.status, PublicationStatus.ARCHIVED)
        self.assertFalse(contact_v2.is_current)

        # Audit log formatting handles information actions cleanly
        saved_log = AdminAuditLog.objects.filter(
            organization=self.org_alpha,
            action="ORG_INFORMATION_PAGE_PUBLISHED",
        ).first()
        self.assertIsNotNone(saved_log)
        formatted = format_org_activity_log(saved_log)
        self.assertEqual(formatted["title"], "Information Page Published")
        self.assertTrue(formatted["resource"].startswith("Information Page #"))

    def test_faq_and_announcement_workflows_with_validation_and_audit(self):
        client = self._login_portal(self.alpha_admin, self.org_alpha)

        # FAQs: create blank draft, verify publish fails validation, edit, publish, archive
        faq_list_url = reverse(
            "org_portal:information_faq_list",
            kwargs={"organization_slug": self.org_alpha.slug},
        )
        res = client.post(
            faq_list_url,
            {"question": "", "answer": "", "category": "General", "display_order": "0"},
            follow=True,
        )
        self.assertContains(res, "Saved FAQ draft.")
        faq = InformationFAQ.objects.get(organization=self.org_alpha)
        self.assertEqual(faq.status, PublicationStatus.DRAFT)

        bad_pub = client.post(
            reverse(
                "org_portal:information_faq_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "item_id": faq.id,
                    "action": "publish",
                },
            ),
            follow=True,
        )
        self.assertContains(bad_pub, "A question is required before publication.")

        edit_res = client.post(
            reverse(
                "org_portal:information_faq_edit",
                kwargs={"organization_slug": self.org_alpha.slug, "item_id": faq.id},
            ),
            {
                "question": "How does Alpha onboarding work?",
                "answer": "Select Alpha Advisory and verify your OTP.",
                "category": "Onboarding",
                "display_order": "1",
            },
            follow=True,
        )
        self.assertContains(edit_res, "Updated FAQ.")

        pub_res = client.post(
            reverse(
                "org_portal:information_faq_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "item_id": faq.id,
                    "action": "publish",
                },
            ),
            follow=True,
        )
        self.assertContains(pub_res, "Published FAQ.")
        faq.refresh_from_db()
        self.assertEqual(faq.status, PublicationStatus.PUBLISHED)

        arch_res = client.post(
            reverse(
                "org_portal:information_faq_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "item_id": faq.id,
                    "action": "archive",
                },
            ),
            follow=True,
        )
        self.assertContains(arch_res, "Archived FAQ.")
        faq.refresh_from_db()
        self.assertEqual(faq.status, PublicationStatus.ARCHIVED)

        # Announcements: create draft, publish, archive
        ann_list_url = reverse(
            "org_portal:information_announcement_list",
            kwargs={"organization_slug": self.org_alpha.slug},
        )
        ann_res = client.post(
            ann_list_url,
            {
                "title": "Alpha Maintenance Window",
                "summary": "Scheduled maintenance this Sunday.",
                "content_blocks": json.dumps(
                    [{"type": "paragraph", "text": "Systems update at 02:00 IST."}]
                ),
                "display_order": "1",
            },
            follow=True,
        )
        self.assertContains(ann_res, "Saved announcement draft.")
        ann = PublicAnnouncement.objects.get(organization=self.org_alpha)

        ann_pub = client.post(
            reverse(
                "org_portal:information_announcement_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "item_id": ann.id,
                    "action": "publish",
                },
            ),
            follow=True,
        )
        self.assertContains(ann_pub, "Published announcement.")
        ann.refresh_from_db()
        self.assertEqual(ann.status, PublicationStatus.PUBLISHED)

        ann_arch = client.post(
            reverse(
                "org_portal:information_announcement_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "item_id": ann.id,
                    "action": "archive",
                },
            ),
            follow=True,
        )
        self.assertContains(ann_arch, "Archived announcement.")
        ann.refresh_from_db()
        self.assertEqual(ann.status, PublicationStatus.ARCHIVED)

    def test_risk_disclosure_draft_editing_blank_guard_and_immutability(self):
        client = self._login_portal(self.alpha_admin, self.org_alpha)
        list_url = reverse(
            "org_portal:information_risk_disclosure_list",
            kwargs={"organization_slug": self.org_alpha.slug},
        )

        # 1. Creating active disclosure with blank content must fail validation
        blank_active_res = client.post(
            list_url,
            {
                "version": "2026.1",
                "title": "Market Risk Disclosure",
                "content": "   ",
                "document_reference": "REF-2026-1",
                "effective_from": "2026-01-01",
                "is_active": "on",
            },
        )
        self.assertEqual(blank_active_res.status_code, 200)
        self.assertContains(
            blank_active_res,
            "Disclosure content is required before activating a risk disclosure.",
        )
        self.assertFalse(
            RiskDisclosure.objects.filter(
                organization=self.org_alpha, version="2026.1"
            ).exists()
        )

        # 2. Creating a draft (inactive) with blank content succeeds
        draft_res = client.post(
            list_url,
            {
                "version": "2026.1",
                "title": "Market Risk Disclosure",
                "content": "",
                "document_reference": "REF-2026-1",
                "effective_from": "2026-01-01",
            },
            follow=True,
        )
        self.assertContains(draft_res, "Saved draft risk disclosure v2026.1.")
        disclosure = RiskDisclosure.objects.get(
            organization=self.org_alpha, version="2026.1"
        )
        self.assertFalse(disclosure.is_active)

        # 3. Toggling activation on blank draft must be blocked
        toggle_url = reverse(
            "org_portal:information_risk_disclosure_toggle",
            kwargs={
                "organization_slug": self.org_alpha.slug,
                "item_id": disclosure.id,
            },
        )
        bad_toggle = client.post(toggle_url, follow=True)
        self.assertContains(
            bad_toggle, "Disclosure content is required before activating."
        )
        disclosure.refresh_from_db()
        self.assertFalse(disclosure.is_active)

        # 4. Edit draft to add content & activate
        edit_url = reverse(
            "org_portal:information_risk_disclosure_edit",
            kwargs={
                "organization_slug": self.org_alpha.slug,
                "item_id": disclosure.id,
            },
        )
        edit_get = client.get(edit_url)
        self.assertEqual(edit_get.status_code, 200)
        self.assertFalse(edit_get.context["is_immutable"])

        edit_post = client.post(
            edit_url,
            {
                "version": "2026.1",
                "title": "Alpha Market Risk Disclosure",
                "content": "Investments in securities market are subject to market risks.",
                "document_reference": "REF-2026-1",
                "effective_from": "2026-01-01",
                "is_active": "on",
            },
            follow=True,
        )
        self.assertContains(edit_post, "Updated and activated risk disclosure v2026.1.")
        disclosure.refresh_from_db()
        self.assertTrue(disclosure.is_active)

        # 5. Once approved/active, version is immutable (even after deactivation)
        immutable_get = client.get(edit_url)
        self.assertTrue(immutable_get.context["is_immutable"])
        immutable_post = client.post(
            edit_url,
            {
                "version": "2026.1",
                "title": "Tampered Title",
                "content": "Tampered",
                "document_reference": "REF-TAMPER",
                "effective_from": "2026-01-01",
            },
            follow=True,
        )
        self.assertContains(
            immutable_post,
            "Approved or accepted risk disclosure versions are immutable.",
        )
        disclosure.refresh_from_db()
        self.assertEqual(disclosure.title, "Alpha Market Risk Disclosure")

        # Deactivate & verify still immutable because it was previously activated
        deact_res = client.post(toggle_url, follow=True)
        self.assertContains(deact_res, "Deactivated risk disclosure v2026.1.")
        disclosure.refresh_from_db()
        self.assertFalse(disclosure.is_active)
        self.assertTrue(client.get(edit_url).context["is_immutable"])

        # Accepted draft version is also immutable
        accepted_draft = RiskDisclosure.objects.create(
            organization=self.org_alpha,
            version="2026.2",
            title="Accepted Draft",
            content="Accepted disclosure content.",
            document_reference="REF-2026-2",
            effective_from=date(2026, 2, 1),
            is_active=False,
        )
        UserDisclosureAcceptance.objects.create(
            user=self.org_member, disclosure=accepted_draft
        )
        accepted_edit_url = reverse(
            "org_portal:information_risk_disclosure_edit",
            kwargs={
                "organization_slug": self.org_alpha.slug,
                "item_id": accepted_draft.id,
            },
        )
        self.assertTrue(client.get(accepted_edit_url).context["is_immutable"])

    def test_permissions_superadmin_access_and_cross_tenant_isolation(self):
        # 1. Unauthorized org roles get 403 and no Information sidebar item
        for role_user in (self.analyst, self.support, self.org_member):
            client = self._login_portal(role_user, self.org_alpha)
            res = client.get(
                reverse(
                    "org_portal:information",
                    kwargs={"organization_slug": self.org_alpha.slug},
                )
            )
            self.assertEqual(res.status_code, 403)
            dash = client.get(
                reverse(
                    "org_portal:dashboard",
                    kwargs={"organization_slug": self.org_alpha.slug},
                )
            )
            self.assertNotContains(dash, f"/o/{self.org_alpha.slug}/information/")

        # 2. Granular section & read-only permissions
        faq_only_user = User.objects.create_user(
            email="faqonly@alpha.test",
            password=self.password,
            first_name="FAQ",
            last_name="Reader",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=faq_only_user,
            role_name=Role.RoleName.ORG_ADMIN,
            is_active=True,
        )
        faq_only_user.groups.clear()
        faq_only_user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="information",
                codename="view_informationfaq",
            )
        )
        faq_client = self._login_portal(faq_only_user, self.org_alpha)
        idx = faq_client.get(
            reverse(
                "org_portal:information",
                kwargs={"organization_slug": self.org_alpha.slug},
            )
        )
        self.assertEqual(idx.status_code, 200)
        self.assertContains(
            idx,
            reverse(
                "org_portal:information_faq_list",
                kwargs={"organization_slug": self.org_alpha.slug},
            ),
        )
        self.assertNotContains(
            idx,
            reverse(
                "org_portal:information_announcement_list",
                kwargs={"organization_slug": self.org_alpha.slug},
            ),
        )
        self.assertNotContains(
            idx,
            reverse(
                "org_portal:information_page",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "slug": "about-us",
                },
            ),
        )
        # Direct GET on unauthorized section -> 403; POST on FAQ without add_informationfaq -> 403
        self.assertEqual(
            faq_client.get(
                reverse(
                    "org_portal:information_announcement_list",
                    kwargs={"organization_slug": self.org_alpha.slug},
                )
            ).status_code,
            403,
        )
        self.assertEqual(
            faq_client.post(
                reverse(
                    "org_portal:information_faq_list",
                    kwargs={"organization_slug": self.org_alpha.slug},
                ),
                {"question": "Q", "answer": "A", "category": "General", "display_order": "0"},
            ).status_code,
            403,
        )

        # 3. Cross-tenant isolation and form tampering protection
        beta_faq = InformationFAQ.objects.create(
            organization=self.org_beta,
            question="Beta secret?",
            answer="Beta answer.",
            category="Beta",
        )
        beta_ann = PublicAnnouncement.objects.create(
            organization=self.org_beta,
            title="Beta Announcement",
            summary="Beta",
            content_blocks=[{"type": "paragraph", "text": "Beta only"}],
        )
        beta_risk = RiskDisclosure.objects.create(
            organization=self.org_beta,
            version="2026.9",
            title="Beta Risk",
            content="Beta content",
            document_reference="BETA-REF",
            effective_from=date(2026, 1, 1),
            is_active=False,
        )
        alpha_client = self._login_portal(self.alpha_admin, self.org_alpha)

        # Alpha admin cannot open Beta's portal
        self.assertEqual(
            alpha_client.get(
                reverse(
                    "org_portal:information",
                    kwargs={"organization_slug": self.org_beta.slug},
                )
            ).status_code,
            403,
        )
        # Alpha admin cannot access Beta's resource IDs through Alpha's URLs
        self.assertEqual(
            alpha_client.get(
                reverse(
                    "org_portal:information_faq_edit",
                    kwargs={
                        "organization_slug": self.org_alpha.slug,
                        "item_id": beta_faq.id,
                    },
                )
            ).status_code,
            404,
        )
        self.assertEqual(
            alpha_client.get(
                reverse(
                    "org_portal:information_announcement_edit",
                    kwargs={
                        "organization_slug": self.org_alpha.slug,
                        "item_id": beta_ann.id,
                    },
                )
            ).status_code,
            404,
        )
        self.assertEqual(
            alpha_client.get(
                reverse(
                    "org_portal:information_risk_disclosure_edit",
                    kwargs={
                        "organization_slug": self.org_alpha.slug,
                        "item_id": beta_risk.id,
                    },
                )
            ).status_code,
            404,
        )
        # Tampering POST `organization` / `slug` does not assign Beta
        alpha_client.post(
            reverse(
                "org_portal:information_page",
                kwargs={"organization_slug": self.org_alpha.slug, "slug": "about-us"},
            ),
            {
                "organization": str(self.org_beta.id),
                "slug": "tampered-slug",
                "title": "Alpha About",
                "summary": "Alpha summary",
                "content_blocks": json.dumps([{"type": "paragraph", "text": "Alpha"}]),
                "display_order": "0",
            },
        )
        self.assertTrue(
            InformationPage.objects.filter(
                organization=self.org_alpha, slug="about-us"
            ).exists()
        )
        self.assertFalse(
            InformationPage.objects.filter(organization=self.org_beta).exists()
        )

        # 4. Super Admin can access Manage Information link from Super Admin Org detail & manage both orgs
        super_client = Client()
        super_client.force_login(self.superadmin)
        org_detail = super_client.get(
            reverse("superadmin:org_detail", kwargs={"org_id": self.org_beta.id})
        )
        self.assertEqual(org_detail.status_code, 200)
        self.assertContains(
            org_detail,
            reverse(
                "org_portal:information",
                kwargs={"organization_slug": self.org_beta.slug},
            ),
        )
        beta_info = super_client.get(
            reverse(
                "org_portal:information",
                kwargs={"organization_slug": self.org_beta.slug},
            )
        )
        self.assertEqual(beta_info.status_code, 200)

    def test_published_portal_content_reaches_public_web_and_api_with_tenant_isolation(
        self,
    ):
        alpha_client = self._login_portal(self.alpha_admin, self.org_alpha)

        # Alpha publishes About Us, FAQ, Announcement, and Risk Disclosure
        alpha_client.post(
            reverse(
                "org_portal:information_page",
                kwargs={"organization_slug": self.org_alpha.slug, "slug": "about-us"},
            ),
            {
                "title": "About Alpha Advisory",
                "summary": "Alpha company profile.",
                "content_blocks": json.dumps(
                    [{"type": "paragraph", "text": "Alpha tenant body."}]
                ),
                "display_order": "1",
            },
        )
        alpha_client.post(
            reverse(
                "org_portal:information_page_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "slug": "about-us",
                    "action": "publish",
                },
            )
        )
        # Unpublished draft page on Alpha must remain hidden
        alpha_client.post(
            reverse(
                "org_portal:information_page",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "slug": "how-it-works",
                },
            ),
            {
                "title": "Alpha Draft Workflow",
                "summary": "Unpublished draft.",
                "content_blocks": json.dumps(
                    [{"type": "paragraph", "text": "Draft only."}]
                ),
                "display_order": "2",
            },
        )

        alpha_client.post(
            reverse(
                "org_portal:information_faq_list",
                kwargs={"organization_slug": self.org_alpha.slug},
            ),
            {
                "question": "Alpha Public FAQ?",
                "answer": "Alpha public FAQ answer.",
                "category": "General",
                "display_order": "1",
            },
        )
        alpha_faq = InformationFAQ.objects.get(
            organization=self.org_alpha, question="Alpha Public FAQ?"
        )
        alpha_client.post(
            reverse(
                "org_portal:information_faq_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "item_id": alpha_faq.id,
                    "action": "publish",
                },
            )
        )
        InformationFAQ.objects.create(
            organization=self.org_alpha,
            question="Alpha Draft FAQ?",
            answer="Hidden draft answer.",
            category="General",
        )

        alpha_client.post(
            reverse(
                "org_portal:information_announcement_list",
                kwargs={"organization_slug": self.org_alpha.slug},
            ),
            {
                "title": "Alpha Public Notice",
                "summary": "Alpha notice summary.",
                "content_blocks": json.dumps(
                    [{"type": "paragraph", "text": "Alpha announcement details."}]
                ),
                "display_order": "1",
            },
        )
        alpha_ann = PublicAnnouncement.objects.get(
            organization=self.org_alpha, title="Alpha Public Notice"
        )
        alpha_client.post(
            reverse(
                "org_portal:information_announcement_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "item_id": alpha_ann.id,
                    "action": "publish",
                },
            )
        )

        alpha_client.post(
            reverse(
                "org_portal:information_risk_disclosure_list",
                kwargs={"organization_slug": self.org_alpha.slug},
            ),
            {
                "version": "2026.5",
                "title": "Alpha Active Risk Disclosure",
                "content": "Alpha specific market risk statement.",
                "document_reference": "ALPHA-RISK-5",
                "effective_from": "2026-01-01",
                "is_active": "on",
            },
        )

        # Public web views show Alpha's published content and hide drafts & Beta leakage
        anon_web = Client()
        hub_alpha = anon_web.get(
            reverse("information_web:index") + f"?organization_slug={self.org_alpha.slug}"
        )
        self.assertEqual(hub_alpha.status_code, 200)
        self.assertContains(hub_alpha, "About Alpha Advisory")
        self.assertNotContains(hub_alpha, "Alpha Draft Workflow")

        page_alpha = anon_web.get(
            reverse("information_web:page", kwargs={"slug": "about-us"})
            + f"?organization_slug={self.org_alpha.slug}"
        )
        self.assertEqual(page_alpha.status_code, 200)
        self.assertContains(page_alpha, "Alpha tenant body.")

        self.assertEqual(
            anon_web.get(
                reverse("information_web:page", kwargs={"slug": "how-it-works"})
                + f"?organization_slug={self.org_alpha.slug}"
            ).status_code,
            404,
        )

        faqs_alpha = anon_web.get(
            reverse("information_web:faqs") + f"?organization_slug={self.org_alpha.slug}"
        )
        self.assertContains(faqs_alpha, "Alpha Public FAQ?")
        self.assertNotContains(faqs_alpha, "Alpha Draft FAQ?")

        ann_alpha = anon_web.get(
            reverse("information_web:announcements")
            + f"?organization_slug={self.org_alpha.slug}"
        )
        self.assertContains(ann_alpha, "Alpha Public Notice")

        risk_alpha = anon_web.get(
            reverse("information_web:risk-disclosure")
            + f"?organization_slug={self.org_alpha.slug}"
        )
        self.assertContains(risk_alpha, "Alpha Active Risk Disclosure")

        # Beta public views & APIs see ZERO Alpha content
        beta_api = APIClient()
        self.assertEqual(
            beta_api.get(
                f"/api/v1/information/pages/about-us/?organization_slug={self.org_beta.slug}"
            ).status_code,
            404,
        )
        self.assertEqual(
            beta_api.get(
                f"/api/v1/information/faqs/?organization_slug={self.org_beta.slug}"
            ).data["results"],
            [],
        )
        self.assertEqual(
            beta_api.get(
                f"/api/v1/information/announcements/?organization_slug={self.org_beta.slug}"
            ).data["results"],
            [],
        )
        self.assertEqual(
            beta_api.get(
                f"/api/v1/information/risk-disclosure/?organization_slug={self.org_beta.slug}"
            ).data["data"],
            [],
        )

        # Alpha public APIs return Alpha's published items
        alpha_page_api = beta_api.get(
            f"/api/v1/information/pages/about-us/?organization_slug={self.org_alpha.slug}"
        )
        self.assertEqual(alpha_page_api.status_code, 200)
        self.assertEqual(alpha_page_api.data["data"]["title"], "About Alpha Advisory")

        # Deactivating Risk Disclosure removes it from public endpoint
        risk = RiskDisclosure.objects.get(
            organization=self.org_alpha, version="2026.5"
        )
        alpha_client.post(
            reverse(
                "org_portal:information_risk_disclosure_toggle",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "item_id": risk.id,
                },
            )
        )
        self.assertEqual(
            beta_api.get(
                f"/api/v1/information/risk-disclosure/?organization_slug={self.org_alpha.slug}"
            ).data["data"],
            [],
        )

    def test_migration_0004_backfills_information_permissions_to_existing_groups(self):
        # Remove information permissions from ORG_ADMIN group to simulate pre-migration state,
        # then re-apply migration 0004 to verify backfill works for pre-existing groups/users.
        org_admin_group = Group.objects.get(name="ORG_ADMIN")
        org_admin_group.permissions.filter(
            codename__in=[
                "view_informationpage",
                "add_informationpage",
                "change_informationpage",
                "view_informationfaq",
                "add_informationfaq",
                "change_informationfaq",
                "view_publicannouncement",
                "add_publicannouncement",
                "change_publicannouncement",
                "view_riskdisclosure",
                "add_riskdisclosure",
                "change_riskdisclosure",
            ]
        ).delete()
        self.alpha_admin.groups.remove(org_admin_group)

        migration_mod = importlib.import_module(
            "apps.organizations.migrations.0004_grant_information_management_permissions"
        )
        migration_mod.grant_information_management_permissions(django_apps, None)

        self.alpha_admin.refresh_from_db()
        refreshed_user = User.objects.get(pk=self.alpha_admin.pk)
        self.assertTrue(refreshed_user.has_perm("information.view_informationpage"))
        self.assertTrue(refreshed_user.has_perm("information.change_informationfaq"))
        self.assertTrue(refreshed_user.has_perm("information.change_publicannouncement"))
        self.assertTrue(refreshed_user.has_perm("configuration.change_riskdisclosure"))

    def test_rich_text_editor_renders_without_raw_json_and_converts_all_formats(self):
        client = self._login_portal(self.alpha_admin, self.org_alpha)
        for slug in ("about-us", "how-it-works", "help-support"):
            page_url = reverse(
                "org_portal:information_page",
                kwargs={"organization_slug": self.org_alpha.slug, "slug": slug},
            )
            res = client.get(page_url)
            self.assertEqual(res.status_code, 200)
            html = res.content.decode("utf-8")
            self.assertIn('id="wi-rte-canvas"', html)
            self.assertIn('data-rte-block="H2"', html)
            self.assertIn('data-rte-block="H3"', html)
            self.assertIn('data-rte-cmd="bold"', html)
            self.assertIn('data-rte-cmd="italic"', html)
            self.assertIn('data-rte-cmd="insertUnorderedList"', html)
            self.assertIn('data-rte-cmd="insertOrderedList"', html)
            self.assertNotIn('placeholder=\'[{"type":', html)

        about_url = reverse(
            "org_portal:information_page",
            kwargs={"organization_slug": self.org_alpha.slug, "slug": "about-us"},
        )
        rich_html = (
            "<h2>Company Mission</h2>"
            "<h3>How We Advise</h3>"
            "<p>We offer <strong>transparent</strong> and <em>independent</em> research.<br>"
            "Line two stays in the same paragraph.</p>"
            "<ul><li>Registered research desk</li><li>Audit-ready reports</li></ul>"
            "<ol><li>Select your organization</li><li>Review every detail</li></ol>"
        )
        post_res = client.post(
            about_url,
            {
                "title": "About Alpha Advisory",
                "summary": "Independent financial research.",
                "editor_mode": "rich_text",
                "editor_html": rich_html,
                "supplemental_blocks_json": "[]",
                "effective_from": "2026-03-01",
                "display_order": "1",
            },
            follow=True,
        )
        self.assertEqual(post_res.status_code, 200)
        self.assertContains(post_res, "Created draft v1 for About Us.")

        v1 = InformationPage.objects.get(
            organization=self.org_alpha, slug="about-us", version=1
        )
        self.assertEqual(
            v1.content_blocks,
            [
                {"type": "heading", "level": 2, "text": "Company Mission"},
                {"type": "heading", "level": 3, "text": "How We Advise"},
                {
                    "type": "paragraph",
                    "text": (
                        "We offer **transparent** and *independent* research.\n"
                        "Line two stays in the same paragraph."
                    ),
                },
                {
                    "type": "bullet_list",
                    "items": ["Registered research desk", "Audit-ready reports"],
                },
                {
                    "type": "numbered_list",
                    "items": ["Select your organization", "Review every detail"],
                },
            ],
        )

        # Publish and inspect public web rendering (formatted tags, no raw markers, no Version badge)
        client.post(
            reverse(
                "org_portal:information_page_action",
                kwargs={
                    "organization_slug": self.org_alpha.slug,
                    "slug": "about-us",
                    "action": "publish",
                },
            )
        )
        public_res = Client().get(
            reverse("information_web:page", kwargs={"slug": "about-us"})
            + f"?organization_slug={self.org_alpha.slug}"
        )
        self.assertEqual(public_res.status_code, 200)
        self.assertContains(public_res, "<h2>Company Mission</h2>", html=True)
        self.assertContains(public_res, "<h3>How We Advise</h3>", html=True)
        self.assertContains(public_res, "<strong>transparent</strong>", html=True)
        self.assertContains(public_res, "<em>independent</em>", html=True)
        self.assertContains(public_res, "<li>Registered research desk</li>", html=True)
        self.assertNotContains(public_res, "Version 1")

    def test_rich_text_editor_preserves_supplemental_blocks_and_next_draft_version(self):
        client = self._login_portal(self.alpha_admin, self.org_alpha)
        how_url = reverse(
            "org_portal:information_page",
            kwargs={"organization_slug": self.org_alpha.slug, "slug": "how-it-works"},
        )
        # Seed v1 with prose + image + link + CTA (simulating existing JSON record)
        initial_blocks = [
            {"type": "heading", "level": 2, "text": "Overview"},
            {"type": "paragraph", "text": "Initial **workflow** paragraph."},
            {
                "type": "image",
                "url": "/media/alpha/diagram.png",
                "alt": "Workflow diagram",
                "caption": "How it works",
            },
            {
                "type": "call_to_action",
                "label": "Open FAQs",
                "url": "/information/faqs",
            },
        ]
        v1 = InformationPage.objects.create(
            organization=self.org_alpha,
            slug="how-it-works",
            version=1,
            title="How Alpha Works",
            summary="Workflow summary",
            content_blocks=initial_blocks,
        )
        v1.publish_as_current(actor=self.alpha_admin)

        # GET loads editor HTML and preserves supplemental blocks in hidden field
        get_res = client.get(how_url)
        self.assertEqual(get_res.status_code, 200)
        form = get_res.context["form"]
        self.assertIn("<strong>workflow</strong>", form.initial["editor_html"])
        self.assertIn("Workflow diagram", form.initial["supplemental_blocks_json"])

        # Editing published v1 creates immutable draft v2 while keeping supplemental blocks
        client.post(
            how_url,
            {
                "title": "How Alpha Works v2",
                "summary": "Updated summary",
                "editor_mode": "rich_text",
                "editor_html": "<h2>Overview</h2><p>Updated <strong>workflow</strong> text.</p>",
                "supplemental_blocks_json": form.initial["supplemental_blocks_json"],
                "display_order": "1",
            },
            follow=True,
        )
        v1.refresh_from_db()
        self.assertTrue(v1.is_current)
        self.assertEqual(v1.content_blocks, initial_blocks)

        v2 = InformationPage.objects.get(
            organization=self.org_alpha, slug="how-it-works", version=2
        )
        self.assertEqual(v2.status, PublicationStatus.DRAFT)
        self.assertEqual(
            [b["type"] for b in v2.content_blocks],
            ["heading", "paragraph", "image", "call_to_action"],
        )
        self.assertEqual(v2.content_blocks[2]["url"], "/media/alpha/diagram.png")
        self.assertEqual(v2.content_blocks[3]["label"], "Open FAQs")

    def test_rich_text_editor_sanitizes_xss_and_unsafe_markup(self):
        client = self._login_portal(self.alpha_admin, self.org_alpha)
        about_url = reverse(
            "org_portal:information_page",
            kwargs={"organization_slug": self.org_alpha.slug, "slug": "about-us"},
        )
        client.post(
            about_url,
            {
                "title": "Sanitized About",
                "summary": "Safe summary",
                "editor_mode": "rich_text",
                "editor_html": (
                    "<script>alert('xss')</script>"
                    '<p onclick="evil()">Safe &lt;tag&gt; text <strong>bold</strong></p>'
                ),
                "supplemental_blocks_json": json.dumps(
                    [{"type": "link", "label": "Bad", "url": "javascript:alert(1)"}]
                ),
                "display_order": "1",
            },
        )
        self.assertFalse(
            InformationPage.objects.filter(
                organization=self.org_alpha, slug="about-us"
            ).exists()
        )

        # Without unsafe link, script tag is stripped and literal angle brackets are escaped publicly
        client.post(
            about_url,
            {
                "title": "Sanitized About",
                "summary": "Safe summary",
                "editor_mode": "rich_text",
                "editor_html": (
                    "<script>alert('xss')</script>"
                    '<p onclick="evil()">Safe &lt;tag&gt; text <strong>bold</strong></p>'
                ),
                "supplemental_blocks_json": "[]",
                "display_order": "1",
            },
            follow=True,
        )
        page = InformationPage.objects.get(
            organization=self.org_alpha, slug="about-us", version=1
        )
        self.assertEqual(
            page.content_blocks,
            [{"type": "paragraph", "text": "Safe <tag> text **bold**"}],
        )
        page.publish_as_current(actor=self.alpha_admin)
        public_res = Client().get(
            reverse("information_web:page", kwargs={"slug": "about-us"})
            + f"?organization_slug={self.org_alpha.slug}"
        )
        self.assertNotContains(public_res, "<script>")
        self.assertNotContains(public_res, "onclick")
        self.assertContains(public_res, "&lt;tag&gt;")
        self.assertContains(public_res, "<strong>bold</strong>", html=True)
