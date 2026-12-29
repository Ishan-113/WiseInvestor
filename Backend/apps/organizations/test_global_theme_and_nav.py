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
        self.assertNotEqual(start_idx, -1, "Expected universal Intuvane brand dropdown in sidebar.")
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
                self.assertIn('<p class="wi-sidebar__title">Intuvane</p>', html)
                self.assertIn("brand/intuvane-app-icon.svg", html)
                self.assertIn("wi-brand-dd-trigger", html)
                if label == "superadmin":
                    aside_html = html.split('<aside id="wi-sidebar"', 1)[1].split("</aside>", 1)[0]
                    self.assertNotIn("Instruments", aside_html)
                    self.assertNotIn("Recommendations", aside_html)
                    self.assertNotIn("Research &amp; Analysis", aside_html)
                    self.assertNotIn(">Research<", aside_html)
                    self.assertEqual(aside_html.count(">Logout<"), 1)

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
        # no Status Overview on org dashboard, has Researcher Workspace
        analyst_client = Client()
        self._login_org_user(analyst_client, self.analyst)
        analyst_html = analyst_client.get(dashboard_url).content.decode("utf-8")
        self.assertNotIn("wi-org-role-chart-data", analyst_html)
        self.assertNotIn("Organization Member Role Breakdown", analyst_html)
        self.assertNotIn("My Workspace", analyst_html)
        self.assertNotIn("Isolated tenant workspace", analyst_html)
        self.assertNotIn("Recent Organization Activity", analyst_html)
        self.assertNotIn("Status Overview", analyst_html)
        self.assertIn("Recent Activity", analyst_html)
        self.assertIn("No recent activity yet.", analyst_html)
        self.assertIn("Researcher Workspace", analyst_html)
        self.assertIn("+ New Recommendation", analyst_html)

        # Org Admin: has Organisation Workspace with ONE global Add Member, no Status Overview,
        # no Open Directory, Recent Organization Activity, and recommendation monitoring without authoring access.
        admin_client = Client()
        self._login_org_user(admin_client, self.org_admin)
        admin_html = admin_client.get(dashboard_url).content.decode("utf-8")
        self.assertNotIn("wi-org-role-chart-data", admin_html)
        self.assertNotIn("My Workspace", admin_html)
        self.assertNotIn("Status Overview", admin_html)
        self.assertNotIn("Open Directory", admin_html)
        self.assertNotIn("Isolated tenant workspace", admin_html)
        self.assertIn("Organisation Workspace", admin_html)
        self.assertIn("Manage your organisation's team, members and research activities.", admin_html)
        self.assertEqual(admin_html.count("+ Add Member"), 1)
        self.assertIn("Copy Profile URL", admin_html)
        self.assertIn("Open Profile", admin_html)
        self.assertIn("View Activity", admin_html)
        self.assertIn("Edit Member", admin_html)
        self.assertIn("Recent Organization Activity", admin_html)
        self.assertIn("Recommendation Monitoring", admin_html)
        self.assertNotIn("Researcher Workspace", admin_html)
        self.assertNotIn("+ New Recommendation", admin_html)
        org_aside = admin_html.split('<aside id="wi-sidebar"', 1)[1].split("</aside>", 1)[0]
        self.assertNotIn("Organisation Settings", org_aside)
        self.assertEqual(org_aside.count(">Logout<"), 1)

        # Org Member: no Status Overview, has Recent Organization Activity, no Researcher Workspace, no Edit Member
        member_client = Client()
        self._login_org_user(member_client, self.org_member)
        member_html = member_client.get(dashboard_url).content.decode("utf-8")
        self.assertNotIn("wi-org-role-chart-data", member_html)
        self.assertNotIn("Status Overview", member_html)
        self.assertNotIn("Edit Member", member_html)
        self.assertIn("Recent Organization Activity", member_html)
        self.assertNotIn("Researcher Workspace", member_html)

    def test_instrument_master_excludes_call_and_put_options(self):
        from apps.instruments.models import Exchange, Instrument

        nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        Instrument.objects.create(
            organization=self.org_alpha,
            exchange=nse,
            trading_symbol="NIFTY26DEC24000CE",
            underlying_symbol="NIFTY",
            instrument_type=Instrument.InstrumentType.CE,
        )
        Instrument.objects.create(
            organization=self.org_alpha,
            exchange=nse,
            trading_symbol="RELIANCE",
            underlying_symbol="RELIANCE",
            instrument_type=Instrument.InstrumentType.EQ,
        )

        client = Client()
        self._login_org_user(client, self.org_admin)
        url = reverse(
            "org_portal:instrument_list",
            kwargs={"organization_slug": self.org_alpha.slug},
        )
        html = client.get(url).content.decode("utf-8")
        self.assertIn("Equity (EQ)", html)
        self.assertIn("Futures (FUT)", html)
        self.assertIn("Index (INDEX)", html)
        self.assertNotIn("Call Option (CE)", html)
        self.assertNotIn("Put Option (PE)", html)
        self.assertIn("NIFTY26DEC24000CE", html)

    def test_recent_activity_formatting_and_status_overview_counts_and_isolation(self):
        from apps.audit.models import AdminAuditLog
        from apps.instruments.models import Exchange
        from apps.organizations.models import Organization
        from apps.recommendations.models import Recommendation

        AdminAuditLog.objects.create(
            organization=self.org_alpha,
            actor=self.org_admin,
            action="ORG_PORTAL_MEMBER_SAVED",
            entity_type="OrganizationMembership",
            entity_id="99",
            after_data={"email": "new.member@alpha.com", "role": "RESEARCH_ANALYST"},
        )
        AdminAuditLog.objects.create(
            organization=self.org_alpha,
            actor=self.org_admin,
            action="ORGANIZATION_CREATED",
            entity_type="Organization",
            entity_id=str(self.org_alpha.id),
        )
        AdminAuditLog.objects.create(
            organization=self.org_alpha,
            actor=self.org_admin,
            action="CUSTOM_UNKNOWN_ACTION",
            entity_type="Organization",
            entity_id="1",
        )

        nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        org_beta, _ = Organization.objects.get_or_create(
            slug="beta-capital", defaults={"name": "Beta Capital", "is_active": True}
        )

        rec1 = Recommendation.objects.create(
            organization=self.org_alpha,
            recommendation_code="ALPHA-1",
            title="Alpha Draft 1",
            underlying_symbol="INFY",
            exchange=nse,
            status=Recommendation.Status.DRAFT,
            created_by=self.analyst,
        )
        Recommendation.objects.create(
            organization=self.org_alpha,
            recommendation_code="ALPHA-2",
            title="Alpha Draft 2",
            underlying_symbol="TCS",
            exchange=nse,
            status=Recommendation.Status.DRAFT,
            created_by=self.analyst,
        )
        Recommendation.objects.create(
            organization=org_beta,
            recommendation_code="BETA-1",
            title="Beta Active 1",
            underlying_symbol="HDFCBANK",
            exchange=nse,
            status=Recommendation.Status.ACTIVE,
            created_by=self.analyst,
        )

        client = Client()
        self._login_org_user(client, self.org_admin)
        dashboard_url = reverse(
            "org_portal:dashboard",
            kwargs={"organization_slug": self.org_alpha.slug},
        )
        html = client.get(dashboard_url).content.decode("utf-8")

        self.assertIn("New Member Added", html)
        self.assertIn("Organization Created", html)
        self.assertIn("Custom Unknown Action", html)
        self.assertNotIn("ORG_PORTAL_MEMBER_SAVED", html)
        self.assertNotIn("ORGANIZATION_CREATED", html)
        self.assertNotIn("CUSTOM_UNKNOWN_ACTION", html)

        json_res = client.get(f"{dashboard_url}?format=json")
        self.assertEqual(json_res.status_code, 200)
        payload = json.loads(json_res.content.decode("utf-8"))
        counts_by_key = {item["key"]: item["count"] for item in payload["rec_status_breakdown"]}
        self.assertEqual(payload["recommendation_count"], 2)
        self.assertEqual(counts_by_key["DRAFT"], 2)
        self.assertEqual(counts_by_key["ACTIVE"], 0)

        rec1.status = Recommendation.Status.PUBLISHED
        rec1.save(update_fields=["status"])
        updated_payload = json.loads(client.get(f"{dashboard_url}?format=json").content.decode("utf-8"))
        updated_counts = {item["key"]: item["count"] for item in updated_payload["rec_status_breakdown"]}
        self.assertEqual(updated_counts["DRAFT"], 1)
        self.assertEqual(updated_counts["PUBLISHED"], 1)

    def test_superadmin_and_analyst_global_activity_and_status_overview(self):
        from apps.audit.models import AdminAuditLog
        from apps.instruments.models import Exchange
        from apps.recommendations.models import Recommendation

        AdminAuditLog.objects.create(
            organization=self.org_alpha,
            actor=self.superadmin,
            action="SUPERADMIN_USER_CREATED",
            entity_type="User",
            entity_id="42",
        )
        nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        Recommendation.objects.create(
            organization=self.org_alpha,
            recommendation_code="ANL-1",
            title="Analyst Call",
            underlying_symbol="SBIN",
            exchange=nse,
            status=Recommendation.Status.ACTIVE,
            created_by=self.analyst,
        )
        Recommendation.objects.create(
            organization=self.org_alpha,
            recommendation_code="ADM-1",
            title="Admin Call",
            underlying_symbol="LT",
            exchange=nse,
            status=Recommendation.Status.ACTIVE,
            created_by=self.org_admin,
        )

        sa_client = Client()
        self._login_superadmin(sa_client)
        sa_dash_url = reverse("superadmin:dashboard")
        sa_html = sa_client.get(sa_dash_url).content.decode("utf-8")
        self.assertIn("Status Overview", sa_html)
        self.assertIn("wi-status-strip", sa_html)
        self.assertIn("wi-activity-feed", sa_html)
        self.assertIn("User Account Created", sa_html)
        self.assertNotIn("SUPERADMIN_USER_CREATED", sa_html)

        sa_json = json.loads(sa_client.get(f"{sa_dash_url}?format=json").content.decode("utf-8"))
        sa_keys = {item["key"] for item in sa_json["rec_status_breakdown"]}
        self.assertIn("ACTIVE_ORGS", sa_keys)
        self.assertIn("LIVE_CALLS", sa_keys)

        org_detail_html = sa_client.get(
            reverse("superadmin:org_detail", kwargs={"org_id": self.org_alpha.id})
        ).content.decode("utf-8")
        self.assertIn("wi-activity-feed", org_detail_html)
        self.assertIn("User Account Created", org_detail_html)

        an_client = Client()
        self._login_org_user(an_client, self.analyst)
        org_dash_url = reverse(
            "org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug}
        )
        an_json = json.loads(an_client.get(f"{org_dash_url}?format=json").content.decode("utf-8"))
        an_counts = {item["key"]: item["count"] for item in an_json["rec_status_breakdown"]}
        self.assertEqual(an_json["recommendation_count"], 1)
        self.assertEqual(an_counts["ACTIVE"], 1)

        ws_html = an_client.get(
            reverse("org_portal:researcher_workspace", kwargs={"organization_slug": self.org_alpha.slug})
        ).content.decode("utf-8")
        self.assertIn("wi-status-strip", ws_html)
        self.assertIn("wi-status-card", ws_html)
        self.assertIn("Recent Activity", ws_html)

        # Dynamic recommendation activities for Research Analyst (created, updated, published)
        AdminAuditLog.objects.create(
            organization=self.org_alpha,
            actor=self.analyst,
            action="ORG_PORTAL_RECOMMENDATION_CREATED",
            entity_type="Recommendation",
            entity_id="10",
            after_data={"title": "NIFTY Call"},
        )
        AdminAuditLog.objects.create(
            organization=self.org_alpha,
            actor=self.analyst,
            action="ORG_PORTAL_RECOMMENDATION_UPDATED",
            entity_type="Recommendation",
            entity_id="10",
            after_data={"title": "NIFTY Call"},
        )
        AdminAuditLog.objects.create(
            organization=self.org_alpha,
            actor=self.analyst,
            action="ORG_PORTAL_RECOMMENDATION_STATUS_PUBLISHED",
            entity_type="Recommendation",
            entity_id="10",
            after_data={"recommendation_code": "REC-10"},
        )
        an_dash_html = an_client.get(org_dash_url).content.decode("utf-8")
        self.assertIn("wi-activity-feed", an_dash_html)
        self.assertIn("Recommendation Created", an_dash_html)
        self.assertIn("Recommendation Updated", an_dash_html)
        self.assertIn("Recommendation Published", an_dash_html)
        # Newest first: Published appears before Updated, which appears before Created
        self.assertLess(
            an_dash_html.index("Recommendation Published"),
            an_dash_html.index("Recommendation Updated"),
        )
        self.assertLess(
            an_dash_html.index("Recommendation Updated"),
            an_dash_html.index("Recommendation Created"),
        )

    def test_research_analyst_directory_and_profile_data_and_isolation(self):
        from apps.audit.models import AdminAuditLog
        from apps.instruments.models import Exchange
        from apps.organizations.models import Organization
        from apps.recommendations.models import Recommendation

        nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        Recommendation.objects.create(
            organization=self.org_alpha,
            recommendation_code="EQ-ANL-1",
            title="Equity Research Call",
            underlying_symbol="TCS",
            exchange=nse,
            category=Recommendation.Category.EQUITY,
            status=Recommendation.Status.PUBLISHED,
            created_by=self.analyst,
        )
        AdminAuditLog.objects.create(
            organization=self.org_alpha,
            actor=self.analyst,
            action="ORG_PORTAL_RECOMMENDATION_CREATED",
            entity_type="Recommendation",
            entity_id="1",
            after_data={"title": "Equity Research Call"},
        )

        # Org Admin sees individual member cards for all roles in Organisation Workspace
        admin_client = Client()
        self._login_org_user(admin_client, self.org_admin)
        dash_url = reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug})
        dash_html = admin_client.get(dash_url).content.decode("utf-8")
        self.assertIn("Organisation Workspace", dash_html)
        from apps.organizations.templatetags.privacy_mask import mask_email
        for member in (self.analyst, self.support, self.org_member):
            self.assertNotIn(member.email, dash_html)
            self.assertIn(mask_email(member.email), dash_html)
        self.assertIn("Show sensitive data", dash_html)
        revealed = admin_client.get(f"{dash_url}?unhide=1")
        self.assertIn("no-store", revealed.headers["Cache-Control"])
        revealed_html = revealed.content.decode("utf-8")
        for member in (self.analyst, self.support, self.org_member):
            self.assertIn(member.email, revealed_html)
        self.assertIn("Equity", dash_html)
        self.assertIn("Support Responsibilities", dash_html)
        self.assertIn("Recommendation Created", dash_html)
        role_select_html = dash_html.split('name="member_role"', 1)[1].split("</select>", 1)[0]
        self.assertIn("Organization Admin", role_select_html)
        self.assertIn("Organization Member", role_select_html)
        self.assertIn("Support", role_select_html)
        self.assertIn("Research Analyst", role_select_html)
        self.assertNotIn("Super Admin", role_select_html)
        self.assertNotIn(">User<", role_select_html)
        self.assertNotIn(">Admin<", role_select_html)

        # Search & Role Filter on Organisation Workspace
        filtered_html = admin_client.get(f"{dash_url}?member_role=SUPPORT").content.decode("utf-8")
        self.assertIn(mask_email(self.support.email), filtered_html)
        self.assertNotIn(self.support.email, filtered_html)
        self.assertNotIn(mask_email(self.analyst.email), filtered_html)
        self.assertNotIn(self.analyst.email, filtered_html)
        revealed_filtered = admin_client.get(f"{dash_url}?member_role=SUPPORT&unhide=1").content.decode("utf-8")
        self.assertIn(self.support.email, revealed_filtered)
        self.assertNotIn(self.analyst.email, revealed_filtered)

        # Individual Member Profiles (Research Analyst vs Support)
        from apps.organizations.models import OrganizationMembership
        from apps.organizations.portal_utils import get_analyst_public_identifier

        an_mem = OrganizationMembership.objects.get(organization=self.org_alpha, user=self.analyst)
        sup_mem = OrganizationMembership.objects.get(organization=self.org_alpha, user=self.support)

        an_member_profile_url = reverse(
            "org_portal:member_detail",
            kwargs={"organization_slug": self.org_alpha.slug, "member_id": an_mem.id},
        )
        an_member_html = admin_client.get(an_member_profile_url).content.decode("utf-8")
        self.assertIn("Total Recommendations", an_member_html)
        self.assertIn("Recommendations &amp; Research History", an_member_html)
        self.assertIn("EQ-ANL-1", an_member_html)
        self.assertIn('id="member-activity"', an_member_html)

        sup_member_profile_url = reverse(
            "org_portal:member_detail",
            kwargs={"organization_slug": self.org_alpha.slug, "member_id": sup_mem.id},
        )
        sup_member_html = admin_client.get(sup_member_profile_url).content.decode("utf-8")
        self.assertIn("Role Responsibilities &amp; Workspace Permissions", sup_member_html)
        self.assertNotIn("Recommendations &amp; Research History", sup_member_html)

        # Public Analyst Profile URL still works and hides private email from anonymous visitors
        profile_url = reverse(
            "org_portal:analyst_profile",
            kwargs={
                "organization_slug": self.org_alpha.slug,
                "analyst_slug": get_analyst_public_identifier(an_mem),
            },
        )
        admin_profile_html = admin_client.get(profile_url).content.decode("utf-8")
        anon_profile_html = Client().get(profile_url).content.decode("utf-8")
        analyst_client = Client()
        self._login_org_user(analyst_client, self.analyst)
        analyst_profile_html = analyst_client.get(profile_url).content.decode("utf-8")
        support_client = Client()
        self._login_org_user(support_client, self.support)
        support_profile_html = support_client.get(profile_url).content.decode("utf-8")
        superadmin_client = Client()
        self._login_superadmin(superadmin_client)
        superadmin_profile_html = superadmin_client.get(profile_url).content.decode("utf-8")

        public_content_markers = (
            "Published Recommendations",
            "Published Research Articles",
            "Public Researcher Profile",
            "Analyst Tenure",
        )
        profile_bodies = [
            re.search(r"<main\b[^>]*>(.*?)</main>", html, re.S).group(1)
            for html in (
                anon_profile_html,
                admin_profile_html,
                analyst_profile_html,
                support_profile_html,
                superadmin_profile_html,
            )
        ]
        for body in profile_bodies:
            for marker in public_content_markers:
                self.assertIn(marker, body)
            self.assertNotIn(self.analyst.email, body)
            self.assertNotIn("Total Recommendations", body)
            self.assertNotIn("Draft Recommendations", body)
            self.assertNotIn("Member Details", body)
            self.assertNotIn("Edit Member", body)
            self.assertNotIn('id="recent-activity"', body)
            self.assertNotIn("Recommendation Created", body)
            self.assertNotIn(f"/o/{self.org_alpha.slug}/members/{an_mem.id}/", body)

        dashboard_url = reverse(
            "org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug}
        )
        self.assertIn(f'href="{dashboard_url}"', profile_bodies[2])
        self.assertNotIn("Enter Workspace", profile_bodies[1])
        self.assertNotIn("Enter Workspace", profile_bodies[3])
        self.assertNotIn("Enter Workspace", profile_bodies[4])
        self.assertIn("Enter Workspace", profile_bodies[0])

        # Multi-tenant isolation: Org Beta does not see Org Alpha's analyst or member detail
        org_beta, _ = Organization.objects.get_or_create(
            slug="beta-capital", defaults={"name": "Beta Capital", "is_active": True}
        )
        beta_dir_html = Client().get(
            reverse("org_portal:analyst_list", kwargs={"organization_slug": org_beta.slug})
        ).content.decode("utf-8")
        self.assertIn("No active Research Analysts found for Beta Capital.", beta_dir_html)
        self.assertNotIn(get_analyst_public_identifier(an_mem), beta_dir_html)
        cross_tenant_res = admin_client.get(
            reverse(
                "org_portal:member_detail",
                kwargs={"organization_slug": org_beta.slug, "member_id": an_mem.id},
            )
        )
        self.assertIn(cross_tenant_res.status_code, (403, 404))

    def test_global_sync_and_inactive_org_deletion(self):
        from apps.accounts.models import Role, User, UserRole
        from apps.audit.models import AdminAuditLog
        from apps.organizations import services as org_services
        from apps.organizations.models import Organization, OrganizationMembership

        # 1. Superadmin -> Django Admin: edit user & log audit
        sa_client = Client()
        self._login_superadmin(sa_client)
        edit_res = sa_client.post(
            reverse("superadmin:user_edit", kwargs={"user_id": self.support.id}),
            data={
                "first_name": "SupportUpdated",
                "last_name": "User",
                "is_active": "on",
                "is_verified": "on",
            },
            follow=True,
        )
        self.assertEqual(edit_res.status_code, 200)
        self.support.refresh_from_db()
        self.assertEqual(self.support.first_name, "SupportUpdated")
        self.assertTrue(
            AdminAuditLog.objects.filter(
                action="SUPERADMIN_USER_UPDATED",
                entity_id=str(self.support.id),
            ).exists()
        )

        # 2. Inactive organization delete option & backend enforcement
        inactive_org = Organization.objects.create(
            name="Inactive Delete Org",
            slug="inactive-delete-org",
            code="INACT01",
            is_active=False,
            is_platform_org=False,
            created_by=self.superadmin,
        )
        org_list_html = sa_client.get(reverse("superadmin:org_list")).content.decode("utf-8")
        for heading in (
            "ID",
            "Organization",
            "Slug",
            "Org Admin",
            "Members",
            "Status",
            "Created",
            "Actions",
        ):
            self.assertIn(f"<th>{heading}</th>", org_list_html)
        self.assertNotIn("Portal URL", org_list_html)
        self.assertNotIn("Copy URL", org_list_html)
        self.assertNotIn(">Visit<", org_list_html)
        for action in ("View", "Edit", "Members"):
            self.assertIn(f">{action}</a>", org_list_html)
        self.assertRegex(org_list_html, r">\s*Deactivate\s*</button>")
        del_inactive_org_url = reverse(
            "superadmin:org_delete", kwargs={"org_id": inactive_org.id}
        )
        del_active_org_url = reverse(
            "superadmin:org_delete", kwargs={"org_id": self.org_alpha.id}
        )
        self.assertIn(del_inactive_org_url, org_list_html)
        self.assertNotIn(del_active_org_url, org_list_html)

        # Backend blocks deleting active org
        sa_client.post(del_active_org_url, follow=True)
        self.assertTrue(Organization.objects.filter(id=self.org_alpha.id).exists())

        # Backend deletes inactive org cleanly and records audit log
        del_res = sa_client.post(del_inactive_org_url, follow=True)
        self.assertEqual(del_res.status_code, 200)
        self.assertFalse(Organization.objects.filter(id=inactive_org.id).exists())
        self.assertTrue(
            AdminAuditLog.objects.filter(
                action="ORGANIZATION_DELETED",
                entity_id=str(inactive_org.id),
            ).exists()
        )

        # 3. Django Admin -> Intuvane: create membership, change role, deactivate user
        new_user = User.objects.create_user(
            email="sync.e2e@alpha.com",
            password="Password123!",
            first_name="Sync",
            last_name="Member",
            is_verified=False,
            is_active=True,
        )
        analyst_role = org_services.ensure_default_role(Role.RoleName.RESEARCH_ANALYST)
        mem = OrganizationMembership.objects.create(
            organization=self.org_alpha,
            user=new_user,
            role=analyst_role,
            is_active=True,
        )
        new_user.refresh_from_db()
        self.assertTrue(new_user.is_staff)
        self.assertTrue(new_user.is_verified)
        self.assertTrue(new_user.groups.filter(name=Role.RoleName.RESEARCH_ANALYST).exists())
        self.assertTrue(UserRole.objects.filter(user=new_user, role=analyst_role).exists())

        # Change role from RESEARCH_ANALYST -> SUPPORT
        support_role = org_services.ensure_default_role(Role.RoleName.SUPPORT)
        mem.role = support_role
        mem.save()
        self.assertFalse(new_user.groups.filter(name=Role.RoleName.RESEARCH_ANALYST).exists())
        self.assertTrue(new_user.groups.filter(name=Role.RoleName.SUPPORT).exists())

        # Reflected in Intuvane Organisation Workspace
        org_admin_client = Client()
        self._login_org_user(org_admin_client, self.org_admin)
        dash_url = reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug})
        from apps.organizations.templatetags.privacy_mask import mask_email
        dashboard = org_admin_client.get(dash_url).content.decode("utf-8")
        self.assertIn(mask_email(new_user.email), dashboard)
        self.assertNotIn(new_user.email, dashboard)
        self.assertIn(new_user.email, org_admin_client.get(f"{dash_url}?unhide=1").content.decode("utf-8"))

        # Deactivating user in Django Admin immediately blocks active Intuvane session
        sync_client = Client()
        sync_client.force_login(new_user)
        self.assertEqual(sync_client.get(dash_url).status_code, 200)
        new_user.is_active = False
        new_user.save(update_fields=["is_active"])
        self.assertEqual(sync_client.get(dash_url, follow=False).status_code, 302)

        # 4. Django Admin views accessible with synced data
        self.assertEqual(sa_client.get("/django-admin/organizations/organization/").status_code, 200)
        self.assertEqual(sa_client.get("/django-admin/organizations/organizationmembership/").status_code, 200)
        self.assertEqual(sa_client.get("/django-admin/accounts/user/").status_code, 200)
        self.assertEqual(sa_client.get("/django-admin/recommendations/recommendation/").status_code, 200)

