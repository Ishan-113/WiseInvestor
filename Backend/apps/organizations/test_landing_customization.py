from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member


class LandingCustomizationTests(TransactionTestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Alpha", slug="alpha", code="ALPHA",
                                               settings={"private_marker": "do-not-expose"})
        self.other = Organization.objects.create(name="Beta", slug="beta", code="BETA")
        self.admin = User.objects.create_user(email="admin@alpha.test", password="ExamplePass123!",
                                              is_verified=True, is_active=True, is_staff=True)
        add_or_update_member(organization=self.org, user=self.admin,
                             role_name=Role.RoleName.ORG_ADMIN, is_active=True)
        self.investor = User.objects.create_user(email="investor@alpha.test", password="ExamplePass123!",
                                                 is_verified=True, is_active=True)
        add_or_update_member(organization=self.org, user=self.investor,
                             role_name=Role.RoleName.ORG_MEMBER, is_active=True)
        self.url = "/o/alpha/customise-landing/"
        self.client.force_login(self.admin)

    def _data(self):
        return {"hero_title": "Welcome to Alpha", "welcome_message": "Alpha's home",
                "hero_eyebrow": "ALPHA INVESTORS", "features_title": "Explore Alpha",
                "portfolio_title": "Holdings", "portfolio_text": "Portfolio detail",
                "research_title": "Research", "research_text": "Research detail",
                "strategies_title": "Strategies", "strategies_text": "Strategy detail"}

    def test_admin_can_edit_public_copy_without_leaking_settings(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Customise landing page")
        self.assertContains(page, "Logo image")
        self.assertEqual(self.client.post(self.url, self._data()).status_code, 302)
        self.org.refresh_from_db()
        self.assertEqual(self.org.settings["private_marker"], "do-not-expose")
        data = self.client.get(reverse("organizations:organization-list"), {"slug": "alpha"}).json()["data"][0]
        self.assertEqual(data["landing_copy"]["hero_title"], "Welcome to Alpha")
        self.assertEqual(data["landing_copy"]["strategies_text"], "Strategy detail")
        self.assertEqual(data["welcome_message"], "Alpha's home")
        self.assertNotIn("settings", data)
        self.assertNotIn("private_marker", data["landing_copy"])
        other = self.client.get(reverse("organizations:organization-list"), {"slug": "beta"}).json()["data"][0]
        self.assertNotIn("hero_title", other["landing_copy"])

    def test_cross_tenant_and_investor_are_denied(self):
        self.assertEqual(self.client.post("/o/beta/customise-landing/", self._data()).status_code, 403)
        self.other.refresh_from_db()
        self.assertNotIn("landing_copy", self.other.settings)
        self.client.force_login(self.investor)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, self._data()).status_code, 403)

    def test_logo_upload_reencodes_png_and_rejects_non_images(self):
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            malicious = SimpleUploadedFile("bad.svg", b"<svg><script>alert(1)</script></svg>",
                                           content_type="image/svg+xml")
            invalid = self.client.post(self.url, {**self._data(), "logo": malicious})
            self.assertEqual(invalid.status_code, 200)
            self.assertContains(invalid, "PNG, JPEG or WebP")
            self.org.refresh_from_db()
            self.assertNotIn("landing_logo_path", self.org.settings)

            buffer = BytesIO()
            Image.new("RGB", (64, 64), "teal").save(buffer, format="JPEG")
            logo = SimpleUploadedFile("logo.jpg", buffer.getvalue(), content_type="image/jpeg")
            self.assertEqual(self.client.post(self.url, {**self._data(), "logo": logo}).status_code, 302)
            data = self.client.get(reverse("organizations:organization-list"), {"slug": "alpha"}).json()["data"][0]
            self.assertTrue(data["logo_url"].startswith("/api/v1/organizations/alpha/landing-logo/"))
            self.client.logout()
            served = self.client.get(data["logo_url"])
            self.assertEqual(served.status_code, 200)
            self.assertEqual(served["Content-Type"], "image/png")
            self.assertEqual(served["X-Content-Type-Options"], "nosniff")
            self.assertTrue(b"".join(served.streaming_content).startswith(b"\x89PNG"))
            self.assertEqual(self.client.get("/api/v1/organizations/beta/landing-logo/").status_code, 404)
            self.org.is_active = False
            self.org.save(update_fields=["is_active"])
            self.assertEqual(self.client.get(data["logo_url"]).status_code, 404)

    def test_sidebar_contains_customise_landing_for_admin_only(self):
        response = self.client.get("/o/alpha/dashboard/")
        self.assertContains(response, 'href="/o/alpha/customise-landing/"')
        self.assertContains(response, "Customise landing page")
        self.client.force_login(self.investor)
        page = self.client.get("/o/alpha/customise-landing/")
        self.assertEqual(page.status_code, 403)

    def test_logo_removal_updates_public_api_and_old_url(self):
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            buffer = BytesIO()
            Image.new("RGB", (32, 32), "teal").save(buffer, format="PNG")
            upload = SimpleUploadedFile("logo.png", buffer.getvalue(), content_type="image/png")
            self.org.settings = {**self.org.settings, "logo_url": "https://example.test/old-logo.png"}
            self.org.save(update_fields=["settings"])
            self.assertEqual(self.client.post(self.url, {**self._data(), "logo": upload}).status_code, 302)
            public_url = reverse("organizations:organization-list")
            before = self.client.get(public_url, {"slug": "alpha"})
            old_url = before.json()["data"][0]["logo_url"]
            logo_response = self.client.get(old_url)
            self.assertEqual(logo_response.status_code, 200)
            logo_response.close()
            self.assertEqual(self.client.post(self.url, {"action": "remove_logo"}).status_code, 302)
            self.org.refresh_from_db()
            self.assertNotIn("landing_logo_path", self.org.settings)
            self.assertNotIn("logo_url", self.org.settings)
            self.assertEqual(self.org.settings["landing_copy"]["hero_title"], "Welcome to Alpha")
            after = self.client.get(public_url, {"slug": "alpha"})
            self.assertEqual(after.json()["data"][0]["logo_url"], "")
            self.assertIn("no-store", after["Cache-Control"])
            self.assertEqual(self.client.get(old_url).status_code, 404)

    def test_validated_accent_is_tenant_specific(self):
        self.assertEqual(self.client.post(self.url, {**self._data(), "brand_color": "#3355CC"}).status_code, 302)
        public_url = reverse("organizations:organization-list")
        alpha = self.client.get(public_url, {"slug": "alpha"}).json()["data"][0]
        beta = self.client.get(public_url, {"slug": "beta"}).json()["data"][0]
        self.assertEqual(alpha["brand_color"], "#3355CC")
        self.assertEqual(beta["brand_color"], "#006B60")
        invalid = self.client.post(self.url, {**self._data(), "brand_color": "url(javascript:alert(1))"})
        self.assertEqual(invalid.status_code, 200)
        self.assertContains(invalid, "Choose a valid hex color")
        self.org.refresh_from_db()
        self.assertEqual(self.org.settings["brand_color"], "#3355CC")
