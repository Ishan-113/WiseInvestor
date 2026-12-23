from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member


class PublicOrganizationLandingTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(
            name="Alpha Advisory",
            code="ALPHA01",
            slug="alpha-advisory",
            description="Alpha public identity",
            contact_email="private@example.test",
            settings={
                "logo_url": "https://alpha.example/logo.png",
                "welcome_message": "Welcome, Alpha investors",
                "private_value": "private-setting",
            },
        )
        Organization.objects.create(name="Alpha Secondary", code="ALPHA02", slug="alpha-advisory-extra")
        Organization.objects.create(name="Inactive", code="INACTIVE", slug="inactive", is_active=False)
        Organization.objects.create(name="Platform", code="PLATFORM", slug="platform", is_platform_org=True)

    def test_exact_slug_returns_only_public_branding(self):
        response = self.client.get(reverse("organizations:organization-list"), {"slug": self.org.slug})
        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertEqual(len(data), 1)
        branding = data[0]
        self.assertEqual(branding["slug"], self.org.slug)
        self.assertEqual(branding["description"], self.org.description)
        self.assertEqual(branding["logo_url"], "https://alpha.example/logo.png")
        self.assertEqual(branding["welcome_message"], "Welcome, Alpha investors")
        self.assertNotIn("contact_email", branding)
        self.assertNotIn("settings", branding)
        self.assertNotContains(response, "private-setting")

    def test_unavailable_organization_is_not_exposed(self):
        for slug in ("inactive", "platform", "unknown", "", "alpha"):
            with self.subTest(slug=slug):
                response = self.client.get(reverse("organizations:organization-list"), {"slug": slug})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["data"], [])

    def test_logo_url_never_exposes_an_unsafe_scheme(self):
        for url in ("javascript:alert(1)", "//untrusted.example/logo.png", "https://user:secret@alpha.example/logo.png", "https://[bad"):
            with self.subTest(url=url):
                self.org.settings = {"logo_url": url}
                self.org.save(update_fields=["settings"])
                response = self.client.get(reverse("organizations:organization-list"), {"slug": self.org.slug})
                self.assertEqual(response.json()["data"][0]["logo_url"], "")
        self.org.settings = {"logo_url": "/media/logos/alpha.png"}
        self.org.save(update_fields=["settings"])
        response = self.client.get(reverse("organizations:organization-list"), {"slug": self.org.slug})
        self.assertEqual(response.json()["data"][0]["logo_url"], "/media/logos/alpha.png")

    @override_settings(PUBLIC_FRONTEND_BASE_URL="https://app.wiseinvestor.example/")
    def test_admin_can_copy_only_own_public_landing_url(self):
        admin = User.objects.create_user(
            email="admin@alpha.test", password="ExamplePass123!", is_verified=True, is_active=True, is_staff=True
        )
        add_or_update_member(organization=self.org, user=admin, role_name=Role.RoleName.ORG_ADMIN, is_active=True)
        self.client.force_login(admin)
        for page in ("dashboard", "profile"):
            with self.subTest(page=page):
                response = self.client.get(reverse(f"org_portal:{page}", kwargs={"organization_slug": self.org.slug}))
                self.assertContains(response, "User landing page URL")
                self.assertContains(response, "https://app.wiseinvestor.example/p/alpha-advisory/landing")
                self.assertContains(response, "data-copy-target")
                other = self.client.get(reverse(f"org_portal:{page}", kwargs={"organization_slug": "alpha-advisory-extra"}))
                self.assertEqual(other.status_code, 403)

    @override_settings(
        PUBLIC_FRONTEND_BASE_URL="https://app.wiseinvestor.example",
        PUBLIC_BASE_URL="https://admin.wiseinvestor.example",
    )
    def test_admin_detail_links_separate_public_and_staff_destinations(self):
        super_admin = User.objects.create_superuser(
            email="super@alpha.test", password="ExamplePass123!", is_verified=True,
        )
        self.client.force_login(super_admin)
        public_url = "https://app.wiseinvestor.example/p/alpha-advisory/landing"
        for route, kwargs in (
            ("admin:organizations_organization_change", {"object_id": self.org.pk}),
            ("superadmin:org_detail", {"org_id": self.org.pk}),
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route, kwargs=kwargs))
                self.assertEqual(response.status_code, 200)
                text = response.content.decode("utf-8")
                self.assertRegex(text, rf'<a[^>]+href="{public_url}"[^>]*>Open Portal</a>')
                self.assertRegex(text, r'<a[^>]+href="(?:https://admin.wiseinvestor.example)?/o/alpha-advisory/"[^>]*>Open Admin Workspace</a>')
                self.assertContains(response, f'value="{public_url}"')
