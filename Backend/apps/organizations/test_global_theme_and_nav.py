"""Tests for global Dark/Light theme persistence and universal Logout-only dropdown across all roles."""
import json
import re

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, ThemePreference, User
from apps.accounts.services import assign_role
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
)
class GlobalThemeAndLogoutDropdownTests(TestCase):
    def setUp(self):
        self.password = "StrongPass!123"

        self.superadmin = User.objects.create_user(
            email="superadmin@wiseinvestor.test",
            password=self.password,
            first_name="Super",
            last_name="Admin",
            is_verified=True,
            is_active=True,
            is_staff=True,
            is_superuser=True,
        )
        assign_role(self.superadmin, Role.RoleName.SUPER_ADMIN)

        self.org_alpha = Organization.objects.create(
            name="Alpha Wealth",
            code="ALPHA01",
            slug="alpha-wealth",
            contact_email="contact@alpha.test",
            is_active=True,
        )
        self.org_beta = Organization.objects.create(
            name="Beta Capital",
            code="BETA01",
            slug="beta-capital",
            contact_email="contact@beta.test",
            is_active=True,
        )

        self.org_admin = self._create_org_user("orgadmin@alpha.test", "Org", "Admin", Role.RoleName.ORG_ADMIN)
        self.org_member = self._create_org_user("member@alpha.test", "Org", "Member", Role.RoleName.ORG_MEMBER)
        self.analyst = self._create_org_user("analyst@alpha.test", "Research", "Analyst", Role.RoleName.RESEARCH_ANALYST)
        self.support = self._create_org_user("support@alpha.test", "Support", "Staff", Role.RoleName.SUPPORT)

    def _create_org_user(self, email: str, first_name: str, last_name: str, role_name: str) -> User:
        user = User.objects.create_user(
            email=email,
            password=self.password,
            first_name=first_name,
            last_name=last_name,
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=user,
            role_name=role_name,
            is_active=True,
        )
        return user

    def _login_superadmin(self, client: Client) -> None:
        res = client.post(
            reverse("superadmin:login"),
            {"email": self.superadmin.email, "password": self.password},
            follow=True,
        )
        self.assertEqual(res.status_code, 200)

    def _login_org_user(self, client: Client, user: User) -> None:
        res = client.post(
            reverse("org_portal:login", kwargs={"organization_slug": self.org_alpha.slug}),
            {"email": user.email, "password": self.password},
            follow=True,
        )
        self.assertEqual(res.status_code, 200)

    def _extract_brand_dropdown_html(self, html: str) -> str:
        start_marker = '<div class="wi-dropdown wi-sidebar-brand-dd" data-dropdown>'
        end_marker = '<nav class="wi-sidebar__nav">'
        start_idx = html.find(start_marker)
        end_idx = html.find(end_marker, start_idx)
        self.assertNotEqual(start_idx, -1, "Expected universal WiseInvestor brand dropdown in sidebar.")
        self.assertNotEqual(end_idx, -1, "Expected sidebar nav after brand dropdown.")
        return html[start_idx:end_idx]

    def test_theme_default_toggle_navigation_and_logout_login_persistence_all_roles(self):
        profiles = [
            (
                "superadmin",
                self.superadmin,
                lambda c: self._login_superadmin(c),
                reverse("superadmin:dashboard"),
                reverse("superadmin:org_list"),
                reverse("superadmin:logout"),
            ),
            (
                "org_admin",
                self.org_admin,
                lambda c: self._login_org_user(c, self.org_admin),
                reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:user_list", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:logout", kwargs={"organization_slug": self.org_alpha.slug}),
            ),
            (
                "org_member",
                self.org_member,
                lambda c: self._login_org_user(c, self.org_member),
                reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:analyst_list", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:logout", kwargs={"organization_slug": self.org_alpha.slug}),
            ),
            (
                "research_analyst",
                self.analyst,
                lambda c: self._login_org_user(c, self.analyst),
                reverse("org_portal:researcher_workspace", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:recommendation_list", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:logout", kwargs={"organization_slug": self.org_alpha.slug}),
            ),
            (
                "support",
                self.support,
                lambda c: self._login_org_user(c, self.support),
                reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:audit_list", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:logout", kwargs={"organization_slug": self.org_alpha.slug}),
            ),
        ]

        theme_url = reverse("user-theme-preference")

        for label, user, login_fn, primary_url, secondary_url, logout_url in profiles:
            with self.subTest(profile=label):
                client = Client()
                login_fn(client)

                # 1. Default theme is dark
                res = client.get(primary_url)
                self.assertEqual(res.status_code, 200)
                html = res.content.decode("utf-8")
                self.assertIn('data-theme="dark"', html)
                self.assertIn('data-user-theme="dark"', html)
                self.assertIn("data-theme-toggle", html)
                self.assertIn('id="wi-sidebar"', html)
                self.assertIn('aria-controls="wi-sidebar"', html)
                self.assertIn('<p class="wi-sidebar__title">WiseInvestor</p>', html)
                self.assertIn("wi-brand-dd-trigger", html)

                # 2. Switch to light theme via global theme preference API
                save_res = client.post(
                    theme_url,
                    data=json.dumps({"theme": ThemePreference.LIGHT}),
                    content_type="application/json",
                )
                self.assertEqual(save_res.status_code, 200)
                user.refresh_from_db()
                self.assertEqual(user.theme_preference, ThemePreference.LIGHT)

                # 3. Persists across page navigation
                nav_res = client.get(secondary_url)
                self.assertEqual(nav_res.status_code, 200)
                nav_html = nav_res.content.decode("utf-8")
                self.assertIn('data-theme="light"', nav_html)
                self.assertIn('data-user-theme="light"', nav_html)

                # 4. Persists after logout and re-login
                client.post(logout_url)
                login_fn(client)
                relogin_res = client.get(primary_url)
                self.assertEqual(relogin_res.status_code, 200)
                relogin_html = relogin_res.content.decode("utf-8")
                self.assertIn('data-theme="light"', relogin_html)
                self.assertIn('data-user-theme="light"', relogin_html)

                # 5. Switch back to dark and verify
                save_dark = client.post(
                    theme_url,
                    data=json.dumps({"theme": ThemePreference.DARK}),
                    content_type="application/json",
                )
                self.assertEqual(save_dark.status_code, 200)
                dark_res = client.get(primary_url)
                self.assertIn('data-theme="dark"', dark_res.content.decode("utf-8"))

    def test_theme_preference_endpoint_security_and_validation(self):
        client = Client()
        theme_url = reverse("user-theme-preference")

        anon_res = client.post(
            theme_url,
            data=json.dumps({"theme": "light"}),
            content_type="application/json",
        )
        self.assertEqual(anon_res.status_code, 401)

        self._login_org_user(client, self.org_member)
        bad_res = client.post(
            theme_url,
            data=json.dumps({"theme": "neon"}),
            content_type="application/json",
        )
        self.assertEqual(bad_res.status_code, 400)

    def test_dropdown_logout_only_and_redirect_all_roles(self):
        profiles = [
            (
                "superadmin",
                lambda c: self._login_superadmin(c),
                reverse("superadmin:dashboard"),
                reverse("superadmin:logout"),
                reverse("superadmin:login"),
            ),
            (
                "org_admin",
                lambda c: self._login_org_user(c, self.org_admin),
                reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:logout", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:login", kwargs={"organization_slug": self.org_alpha.slug}),
            ),
            (
                "org_member",
                lambda c: self._login_org_user(c, self.org_member),
                reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:logout", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:login", kwargs={"organization_slug": self.org_alpha.slug}),
            ),
            (
                "research_analyst",
                lambda c: self._login_org_user(c, self.analyst),
                reverse("org_portal:researcher_workspace", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:logout", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:login", kwargs={"organization_slug": self.org_alpha.slug}),
            ),
            (
                "support",
                lambda c: self._login_org_user(c, self.support),
                reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:logout", kwargs={"organization_slug": self.org_alpha.slug}),
                reverse("org_portal:login", kwargs={"organization_slug": self.org_alpha.slug}),
            ),
        ]

        for label, login_fn, dashboard_url, expected_logout_url, expected_login_url in profiles:
            with self.subTest(profile=label):
                client = Client()
                login_fn(client)
                res = client.get(dashboard_url)
                self.assertEqual(res.status_code, 200)
                html = res.content.decode("utf-8")
                dd_html = self._extract_brand_dropdown_html(html)

                # Must contain ONLY the single Logout option (no links, no extra menu items)
                items = re.findall(r'class="wi-dropdown__item"[^>]*>(.*?)</(?:button|a)>', dd_html, re.DOTALL)
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0].strip(), "Logout")
                self.assertNotIn("<a ", dd_html)
                self.assertIn(f'action="{expected_logout_url}"', dd_html)

                # Clicking Logout clears session and redirects to the correct login page
                logout_res = client.post(expected_logout_url, follow=False)
                self.assertEqual(logout_res.status_code, 302)
                self.assertEqual(logout_res.url, expected_login_url)
                self.assertNotIn("_auth_user_id", client.session)

                # Subsequent access to dashboard redirects to login (session cleared)
                after_res = client.get(dashboard_url, follow=False)
                self.assertEqual(after_res.status_code, 302)

    def test_dashboard_status_overview_workspace_and_activity_by_role(self):
        dashboard_url = reverse(
            "org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug}
        )

        # Research Analyst: no pie chart, no My Workspace sidebar item, no Recent Organization Activity,
        # has Status Overview and Researcher Workspace
        analyst_client = Client()
        self._login_org_user(analyst_client, self.analyst)
        analyst_html = analyst_client.get(dashboard_url).content.decode("utf-8")
        self.assertNotIn("wi-org-role-chart-data", analyst_html)
        self.assertNotIn("Organization Member Role Breakdown", analyst_html)
        self.assertNotIn("My Workspace", analyst_html)
        self.assertNotIn("Recent Organization Activity", analyst_html)
        self.assertIn("Status Overview", analyst_html)
        self.assertIn("Published", analyst_html)
        self.assertIn("Active", analyst_html)
        self.assertIn("Researcher Workspace", analyst_html)
        self.assertIn("+ New Recommendation", analyst_html)

        # Org Admin: no pie chart, no My Workspace sidebar item, has Status Overview,
        # Recent Organization Activity, and recommendation monitoring without authoring access.
        admin_client = Client()
        self._login_org_user(admin_client, self.org_admin)
        admin_html = admin_client.get(dashboard_url).content.decode("utf-8")
        self.assertNotIn("wi-org-role-chart-data", admin_html)
        self.assertNotIn("My Workspace", admin_html)
        self.assertIn("Status Overview", admin_html)
        self.assertIn("Recent Organization Activity", admin_html)
        self.assertIn("Recommendation Monitoring", admin_html)
        self.assertNotIn("Researcher Workspace", admin_html)
        self.assertNotIn("+ New Recommendation", admin_html)

        # Org Member: has Status Overview & Recent Organization Activity, no Researcher Workspace
        member_client = Client()
        self._login_org_user(member_client, self.org_member)
        member_html = member_client.get(dashboard_url).content.decode("utf-8")
        self.assertNotIn("wi-org-role-chart-data", member_html)
        self.assertIn("Status Overview", member_html)
        self.assertIn("Recent Organization Activity", member_html)
        self.assertNotIn("Researcher Workspace", member_html)

