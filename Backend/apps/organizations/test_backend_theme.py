"""Smoke checks for the shared WiseInvestor Django presentation layer."""
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse


class BackendThemeTests(TestCase):
    def test_custom_portals_use_the_shared_stylesheet(self):
        for url in ("/superadmin/login/", "/information/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "css/theme.css")

    def test_native_admin_loads_the_brand_theme_without_replacing_login(self):
        response = self.client.get(reverse("admin:login"))
        self.assertContains(response, "css/django_admin_theme.css")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertContains(response, 'name="password"')

    def test_portal_theme_uses_the_flutter_palette(self):
        theme = Path(finders.find("css/theme.css")).read_text(encoding="utf-8")
        for token in ("#111918", "#1B2826", "#78DACE", "#F0F4F1", "#006B60"):
            self.assertIn(token, theme)

    def test_superadmin_dashboard_has_a_distinct_metrics_summary(self):
        user = get_user_model().objects.create_superuser(
            email="theme-review@example.invalid", password=None,
        )
        self.client.force_login(user)
        response = self.client.get(reverse("superadmin:dashboard"))
        self.assertContains(response, 'aria-label="Platform at a glance"')
        self.assertContains(response, 'wi-kpi-grid--glass')
        self.assertContains(response, "Total Organizations")
