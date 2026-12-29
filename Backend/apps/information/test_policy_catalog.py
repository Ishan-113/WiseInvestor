from django.test import TestCase
from django.urls import reverse

from apps.information.models import InformationPage
from apps.organizations.models import Organization


class LegalPolicyCatalogTests(TestCase):
    def test_tenant_policy_published_and_draft_unavailable(self):
        alpha = Organization.objects.create(name="Alpha", slug="alpha-policy", code="A-POL")
        beta = Organization.objects.create(name="Beta", slug="beta-policy", code="B-POL")
        for organization, text in (
            (None, "Global policy sample"),
            (alpha, "Alpha policy sample"),
            (beta, "Beta private draft"),
        ):
            page = InformationPage.objects.create(
                organization=organization,
                slug="cookie-policy",
                title="Cookie & Browser Storage Policy",
                summary="Synthetic test fixture",
                content_blocks=[{"type": "paragraph", "text": text}],
            )
            if organization != beta:
                page.publish_as_current()

        path = reverse("information_web:page", kwargs={"slug": "cookie-policy"})
        alpha_page = self.client.get(path, {"organization_slug": alpha.slug})
        self.assertContains(alpha_page, "Alpha policy sample")
        self.assertNotContains(alpha_page, "Beta private draft")
        self.assertNotContains(alpha_page, "Global policy sample")

        beta_page = self.client.get(path, {"organization_slug": beta.slug})
        self.assertContains(beta_page, "Cookie &amp; Browser Storage Policy", status_code=404)
        self.assertNotContains(beta_page, "Beta private draft", status_code=404)
        self.assertNotContains(beta_page, "Alpha policy sample", status_code=404)
        self.assertNotContains(beta_page, "Global policy sample", status_code=404)
        self.assertContains(self.client.get(path), "Global policy sample")

        api_path = "/api/v1/information/pages/cookie-policy/"
        alpha_api = self.client.get(api_path, {"organization_slug": alpha.slug})
        self.assertEqual(alpha_api.status_code, 200)
        self.assertContains(alpha_api, "Alpha policy sample")
        self.assertNotContains(alpha_api, "Global policy sample")
        self.assertNotContains(alpha_api, "Beta private draft")
        beta_api = self.client.get(api_path, {"organization_slug": beta.slug})
        self.assertEqual(beta_api.status_code, 404)
        self.assertNotContains(beta_api, "Global policy sample", status_code=404)
        self.assertNotContains(beta_api, "Beta private draft", status_code=404)
        self.assertNotContains(beta_api, "Alpha policy sample", status_code=404)
        self.assertContains(self.client.get(api_path), "Global policy sample")

        hub = self.client.get(reverse("information_web:index"), {"organization_slug": alpha.slug})
        self.assertContains(hub, f"{path}?organization_slug={alpha.slug}")
    def test_investor_charter_only_published_in_its_own_tenant(self):
        alpha = Organization.objects.create(name="Alpha", slug="charter-alpha", code="A-CHR")
        beta = Organization.objects.create(name="Beta", slug="charter-beta", code="B-CHR")
        page = InformationPage.objects.create(
            organization=alpha,
            slug="investor-charter",
            title="Investor Charter",
            summary="Synthetic test fixture only",
            content_blocks=[{"type": "paragraph", "text": "Alpha charter sample"}],
        )
        path = reverse("information_web:page", kwargs={"slug": page.slug})
        api = "/api/v1/information/pages/investor-charter/"
        self.assertEqual(self.client.get(path, {"organization_slug": alpha.slug}).status_code, 404)
        self.assertEqual(self.client.get(api, {"organization_slug": alpha.slug}).status_code, 404)
        page.publish_as_current()
        for route in (path, api):
            self.assertContains(self.client.get(route, {"organization_slug": alpha.slug}), "Alpha charter sample")
            self.assertNotContains(
                self.client.get(route, {"organization_slug": beta.slug}),
                "Alpha charter sample",
                status_code=404,
            )
        hub = self.client.get(reverse("information_web:index"), {"organization_slug": alpha.slug})
        self.assertContains(hub, f"{path}?organization_slug={alpha.slug}")
