"""Comprehensive tests for Organisation Admin sidebar, permissions, multi-tenancy, and recommendation creation restriction."""
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import add_or_update_member
from apps.recommendations.models import Recommendation
from apps.recommendations.services import create_recommendation


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
)
class OrganisationAdminAccessAndPermissionsTests(TestCase):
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

        self.org_admin = User.objects.create_user(
            email="admin@alpha.test",
            password=self.password,
            first_name="Alpha",
            last_name="Admin",
            is_verified=True,
            is_active=True,
            is_staff=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=self.org_admin,
            role_name=Role.RoleName.ORG_ADMIN,
            is_active=True,
        )

        self.analyst = User.objects.create_user(
            email="analyst@alpha.test",
            password=self.password,
            first_name="Arjun",
            last_name="Mehta",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_alpha,
            user=self.analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            is_active=True,
        )

        self.nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE",
            defaults={"exchange_name": "National Stock Exchange", "is_active": True},
        )
        self.instrument = Instrument.objects.create(
            exchange=self.nse,
            trading_symbol="RELIANCE",
            underlying_symbol="RELIANCE",
            company_name="RELIANCE INDUSTRIES LTD",
            instrument_type=Instrument.InstrumentType.EQ,
            is_active=True,
        )

        self.alpha_rec = create_recommendation(
            created_by=self.analyst,
            organization=self.org_alpha,
            validated_data={
                "title": "Reliance Alpha Call",
                "strategy_type": "BULLISH",
                "category": "EQUITY",
                "underlying_symbol": "RELIANCE",
                "exchange": self.nse,
                "risk_level": "MEDIUM",
                "validity": "POSITIONAL",
                "visibility": "FREE",
                "status": "REVIEW",
            },
            legs_data=[
                {
                    "leg_number": 1,
                    "instrument": self.instrument,
                    "transaction_type": "BUY",
                    "product_type": "CNC",
                    "quantity_type": "UNITS",
                    "recommended_quantity": 10,
                    "entry_price_min": "2500.00",
                }
            ],
        )

    def _login_org_user(self, user: User) -> Client:
        client = Client()
        res = client.post(
            reverse("org_portal:login", kwargs={"organization_slug": self.org_alpha.slug}),
            {"email": user.email, "password": self.password},
            follow=True,
        )
        self.assertEqual(res.status_code, 200)
        return client

    def test_org_admin_sidebar_and_pages_open_cleanly(self):
        client = self._login_org_user(self.org_admin)
        dash_url = reverse("org_portal:dashboard", kwargs={"organization_slug": self.org_alpha.slug})
        dash_res = client.get(dash_url)
        self.assertEqual(dash_res.status_code, 200)
        html = dash_res.content.decode("utf-8")

        # Expected sidebar items
        for label in (
            "Dashboard",
            "User Management",
            "Research Analysts",
            "Role &amp; Permissions",
            "Organisation Settings",
            "Master",
            "Recommendations",
            "Research",
            "Reports &amp; Analytics",
            "Activity Logs",
            "Logout",
        ):
            self.assertIn(label, html)

        # Must NOT show Add/New Recommendation or Researcher Workspace
        self.assertNotIn("+ New Recommendation", html)
        self.assertNotIn("Researcher Workspace", html)

        # All permitted pages open with 200
        for url_name in (
            "org_portal:dashboard",
            "org_portal:user_list",
            "org_portal:member_list",
            "org_portal:roles_permissions",
            "org_portal:settings_list",
            "org_portal:profile",
            "org_portal:instrument_list",
            "org_portal:recommendation_list",
            "org_portal:research_list",
            "org_portal:reports",
            "org_portal:audit_list",
        ):
            res = client.get(reverse(url_name, kwargs={"organization_slug": self.org_alpha.slug}))
            self.assertEqual(res.status_code, 200, f"Failed opening {url_name}")

    def test_research_analysts_navigation_lists_only_tenant_analysts(self):
        client = self._login_org_user(self.org_admin)
        kwargs = {"organization_slug": self.org_alpha.slug}
        dashboard = client.get(reverse("org_portal:dashboard", kwargs=kwargs))
        nav = next(item for item in dashboard.context["org_nav_items"] if item["nav_key"] == "org_members")
        result = client.get(nav["url"])
        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            {member.user_id for member in result.context["page_obj"].object_list},
            {self.analyst.pk},
        )
        self.assertContains(result, "+ Add Research Analyst")
        create_url = reverse("org_portal:research_analyst_create", kwargs=kwargs)
        form = client.get(create_url).context["form"]
        self.assertEqual([key for key, label in form.fields["role_name"].choices],
                         [Role.RoleName.RESEARCH_ANALYST])
        invalid = client.post(create_url, {
            "email": "not-analyst@alpha.test", "first_name": "Admin",
            "role_name": Role.RoleName.ORG_ADMIN, "is_active": "on",
        })
        self.assertEqual(invalid.status_code, 200)
        self.assertFalse(User.objects.filter(email="not-analyst@alpha.test").exists())
        self.assertNotContains(client.get(create_url), "Module Permissions")
        existing = client.post(create_url, {
            "email": self.org_admin.email, "first_name": "Admin",
            "role_name": Role.RoleName.RESEARCH_ANALYST, "is_active": "on",
        })
        self.assertEqual(existing.status_code, 200)
        self.assertEqual(OrganizationMembership.objects.get(
            organization=self.org_alpha, user=self.org_admin).role.role_name,
            Role.RoleName.ORG_ADMIN)
        created = client.post(create_url, {
            "email": "fresh-analyst@alpha.test", "first_name": "Fresh",
            "role_name": Role.RoleName.RESEARCH_ANALYST, "is_active": "on",
            "password": self.password,
        })
        self.assertRedirects(created, nav["url"])
        fresh = OrganizationMembership.objects.get(organization=self.org_alpha, user__email="fresh-analyst@alpha.test")
        self.assertEqual(fresh.role.role_name, Role.RoleName.RESEARCH_ANALYST)
        self.assertEqual(client.get(reverse("org_portal:research_analyst_members",
            kwargs={"organization_slug": self.org_beta.slug})).status_code, 403)
        general = client.get(reverse("org_portal:member_list", kwargs=kwargs))
        self.assertEqual(
            {member.user_id for member in general.context["page_obj"].object_list},
            {self.org_admin.pk, self.analyst.pk, fresh.user_id},
        )

    def test_org_admin_cannot_create_recommendations_via_ui_or_api_but_analyst_can(self):
        admin_client = self._login_org_user(self.org_admin)

        # 1. List page hides + New Recommendation for Org Admin
        list_res = admin_client.get(
            reverse("org_portal:recommendation_list", kwargs={"organization_slug": self.org_alpha.slug})
        )
        self.assertEqual(list_res.status_code, 200)
        self.assertNotContains(list_res, "+ New Recommendation")

        # 2. Direct access to create URL is blocked (403)
        create_url = reverse(
            "org_portal:recommendation_create", kwargs={"organization_slug": self.org_alpha.slug}
        )
        self.assertEqual(admin_client.get(create_url).status_code, 403)
        self.assertEqual(admin_client.post(create_url, {"title": "Blocked"}).status_code, 403)

        # 3. Workbench APIs for creation are blocked for Org Admin (403)
        self.assertEqual(
            admin_client.get(
                reverse(
                    "org_portal:workbench_instrument_meta",
                    kwargs={"organization_slug": self.org_alpha.slug},
                )
            ).status_code,
            403,
        )

        # 4. DRF AdminRecommendationListCreateView POST rejects Org Admin (403)
        api_client = APIClient()
        api_client.force_authenticate(user=self.org_admin)
        api_res = api_client.post(
            reverse("admin_api:admin-recommendations-list"),
            {"title": "Admin Should Not Create"},
            format="json",
            HTTP_X_ORGANIZATION_SLUG=self.org_alpha.slug,
        )
        self.assertEqual(api_res.status_code, status.HTTP_403_FORBIDDEN)

        # 5. Org Admin CAN view, review, and publish existing org recommendations
        detail_res = admin_client.get(
            reverse(
                "org_portal:recommendation_detail",
                kwargs={"organization_slug": self.org_alpha.slug, "rec_id": self.alpha_rec.id},
            )
        )
        self.assertEqual(detail_res.status_code, 200)
        trans_res = admin_client.post(
            reverse(
                "org_portal:recommendation_transition",
                kwargs={"organization_slug": self.org_alpha.slug, "rec_id": self.alpha_rec.id},
            ),
            {"target_status": "PUBLISHED"},
            follow=False,
        )
        self.assertEqual(trans_res.status_code, 302)
        self.alpha_rec.refresh_from_db()
        self.assertEqual(self.alpha_rec.status, Recommendation.Status.PUBLISHED)

        # 6. Research Analyst CAN still access create URL and create recommendations
        analyst_client = self._login_org_user(self.analyst)
        self.assertEqual(analyst_client.get(create_url).status_code, 200)

    def test_org_admin_multi_tenant_and_superadmin_isolation(self):
        admin_client = self._login_org_user(self.org_admin)

        # Cannot access another organization's portal routes
        for url_name in (
            "org_portal:dashboard",
            "org_portal:member_list",
            "org_portal:roles_permissions",
            "org_portal:reports",
            "org_portal:recommendation_list",
            "org_portal:audit_list",
        ):
            res = admin_client.get(reverse(url_name, kwargs={"organization_slug": self.org_beta.slug}))
            self.assertEqual(res.status_code, 403, f"Cross-tenant leak on {url_name}")

        # Cannot access Superadmin routes
        sa_res = admin_client.get(reverse("superadmin:dashboard"), follow=False)
        self.assertIn(sa_res.status_code, (302, 403))

        # Cannot assign SUPER_ADMIN role in org member create
        create_member_res = admin_client.post(
            reverse("org_portal:member_create", kwargs={"organization_slug": self.org_alpha.slug}),
            {
                "email": "escalate@alpha.test",
                "first_name": "Escalate",
                "role_name": Role.RoleName.SUPER_ADMIN,
            },
        )
        self.assertEqual(create_member_res.status_code, 200)
        self.assertFalse(User.objects.filter(email="escalate@alpha.test").exists())

    def test_research_analyst_ui_consistency_across_all_organizations(self):
        org_gamma = Organization.objects.create(
            name="Gamma Securities",
            code="GAMMA01",
            slug="gamma-securities",
            contact_email="gamma@test.in",
            is_active=True,
        )
        beta_analyst = User.objects.create_user(
            email="analyst@beta.test",
            password=self.password,
            first_name="Beta",
            last_name="Analyst",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=self.org_beta,
            user=beta_analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            is_active=True,
        )
        gamma_analyst = User.objects.create_user(
            email="analyst@gamma.test",
            password=self.password,
            first_name="Gamma",
            last_name="Analyst",
            is_verified=True,
            is_active=True,
        )
        add_or_update_member(
            organization=org_gamma,
            user=gamma_analyst,
            role_name=Role.RoleName.RESEARCH_ANALYST,
            is_active=True,
        )

        for org, user in (
            (self.org_alpha, self.analyst),
            (self.org_beta, beta_analyst),
            (org_gamma, gamma_analyst),
        ):
            with self.subTest(org=org.slug):
                client = Client()
                login_res = client.post(
                    reverse("org_portal:login", kwargs={"organization_slug": org.slug}),
                    {"email": user.email, "password": self.password},
                    follow=False,
                )
                self.assertEqual(login_res.status_code, 302)
                self.assertEqual(
                    login_res.url,
                    reverse("org_portal:dashboard", kwargs={"organization_slug": org.slug}),
                )

                dash_html = client.get(
                    reverse("org_portal:dashboard", kwargs={"organization_slug": org.slug})
                ).content.decode("utf-8")
                self.assertIn('data-theme="dark"', dash_html)
                self.assertIn('<p class="wi-sidebar__title">WiseInvestor</p>', dash_html)
                self.assertNotIn("Status Overview", dash_html)
                self.assertIn("Recent Activity", dash_html)
                self.assertIn("Researcher Workspace", dash_html)
                self.assertNotIn("Recent Organization Activity", dash_html)

                create_html = client.get(
                    reverse("org_portal:recommendation_create", kwargs={"organization_slug": org.slug})
                ).content.decode("utf-8")
                self.assertIn("Strategy &amp; Order Builder", create_html)
                self.assertIn("data-search-url=", create_html)
                self.assertIn("data-leg-quote-bar", create_html)
                self.assertIn("/static/js/workbench.js", create_html)
