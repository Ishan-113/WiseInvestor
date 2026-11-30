"""Comprehensive test suite for multi-organization Admin API and Django Admin."""
from decimal import Decimal

from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.configuration.models import SystemSetting
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import add_or_update_member
from apps.recommendations.admin import RecommendationAdmin
from apps.recommendations.models import Recommendation
from apps.recommendations.services import create_recommendation


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
)
class MultiOrganizationAdminTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.super_admin = User.objects.create_user(
            email="superadmin@wiseinvestor.in",
            password="StrongPassword!123",
            first_name="Super",
            is_verified=True,
            is_active=True,
            is_superuser=True,
            is_staff=True,
        )
        assign_role(self.super_admin, Role.RoleName.ADMIN)

        self.alice = User.objects.create_user(
            email="alice@example.com",
            password="StrongPassword!123",
            first_name="Alice",
            is_verified=True,
            is_active=True,
            is_staff=True,
        )
        assign_role(self.alice, Role.RoleName.USER)

        self.bob = User.objects.create_user(
            email="bob@example.com",
            password="StrongPassword!123",
            first_name="Bob",
            is_verified=True,
            is_active=True,
        )
        assign_role(self.bob, Role.RoleName.USER)

        self.charlie = User.objects.create_user(
            email="charlie@example.com",
            password="StrongPassword!123",
            first_name="Charlie",
            is_verified=True,
            is_active=True,
        )
        assign_role(self.charlie, Role.RoleName.USER)

        self.nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        self.instrument = Instrument.objects.create(
            exchange=self.nse,
            instrument_token="NSE-RELIANCE",
            trading_symbol="RELIANCE",
            underlying_symbol="RELIANCE",
            instrument_type=Instrument.InstrumentType.EQ,
            segment="NSE-EQ",
            lot_size=1,
            tick_size=Decimal("0.0500"),
        )

    def _create_org_as_super_admin(self, name: str, code: str, admin_email: str) -> dict:
        self.client.force_authenticate(user=self.super_admin)
        res = self.client.post(
            reverse("admin_api:admin-organizations-list"),
            {
                "name": name,
                "code": code,
                "contact_email": admin_email,
                "admin_email": admin_email,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
        return res.data["data"]

    def _rec_payload(self, title: str) -> dict:
        return {
            "title": title,
            "strategy_type": "BULLISH",
            "category": "EQUITY",
            "underlying_symbol": "RELIANCE",
            "exchange": self.nse.id,
            "risk_level": "MEDIUM",
            "validity": "POSITIONAL",
            "visibility": "FREE",
            "status": "PUBLISHED",
            "legs": [
                {
                    "leg_number": 1,
                    "instrument": self.instrument.id,
                    "transaction_type": "BUY",
                    "product_type": "CNC",
                    "quantity_type": "LOTS",
                    "recommended_quantity": 10,
                    "entry_price_min": "2500.00",
                    "entry_price_max": "2520.00",
                    "target_price": "2700.00",
                    "stop_loss_price": "2400.00",
                }
            ],
        }

    def test_super_admin_creates_orgs_and_non_super_admin_cannot(self):
        self.client.force_authenticate(user=self.alice)
        forbidden = self.client.post(
            reverse("admin_api:admin-organizations-list"),
            {"name": "Rogue Org", "code": "ROGUE"},
            format="json",
        )
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        org_alpha = self._create_org_as_super_admin(
            "Alpha Advisory", "ALPHA", self.alice.email
        )
        org_beta = self._create_org_as_super_admin(
            "Beta Capital", "BETA", self.bob.email
        )
        self.assertNotEqual(org_alpha["id"], org_beta["id"])
        self.assertTrue(
            OrganizationMembership.objects.filter(
                organization_id=org_alpha["id"],
                user=self.alice,
                role__role_name=Role.RoleName.ADMIN,
                is_active=True,
            ).exists()
        )

    def test_cross_organization_isolation_and_per_org_roles(self):
        org_alpha = self._create_org_as_super_admin(
            "Alpha Advisory", "ALPHA", self.alice.email
        )
        org_beta = self._create_org_as_super_admin(
            "Beta Capital", "BETA", self.bob.email
        )
        alpha_id = org_alpha["id"]
        beta_id = org_beta["id"]

        # Bob (Org Admin of Beta) adds Alice as regular USER in Beta & Charlie as RESEARCH_ANALYST in Beta
        self.client.force_authenticate(user=self.bob)
        add_alice = self.client.post(
            reverse("admin_api:admin-organizations-members", kwargs={"org_id": beta_id}),
            {"email": self.alice.email, "role_name": Role.RoleName.USER},
            format="json",
        )
        self.assertEqual(add_alice.status_code, status.HTTP_201_CREATED)

        add_charlie = self.client.post(
            reverse("admin_api:admin-organizations-members", kwargs={"org_id": beta_id}),
            {"email": self.charlie.email, "role_name": Role.RoleName.RESEARCH_ANALYST},
            format="json",
        )
        self.assertEqual(add_charlie.status_code, status.HTTP_201_CREATED)

        # Alice is ADMIN in Alpha, USER in Beta:
        self.client.force_authenticate(user=self.alice)
        alpha_headers = {"HTTP_X_ORGANIZATION_ID": str(alpha_id)}
        beta_headers = {"HTTP_X_ORGANIZATION_ID": str(beta_id)}

        rec_alpha_res = self.client.post(
            reverse("admin_api:admin-recommendations-list"),
            self._rec_payload("Alpha Reliance Call"),
            format="json",
            **alpha_headers,
        )
        self.assertEqual(rec_alpha_res.status_code, status.HTTP_201_CREATED, rec_alpha_res.data)
        alpha_rec_id = rec_alpha_res.data["data"]["id"]
        self.assertEqual(rec_alpha_res.data["data"]["organization_id"], alpha_id)

        # Alice CANNOT act as Admin in Beta because her role in Beta is USER
        forbidden_beta = self.client.post(
            reverse("admin_api:admin-recommendations-list"),
            self._rec_payload("Should Fail In Beta"),
            format="json",
            **beta_headers,
        )
        self.assertEqual(forbidden_beta.status_code, status.HTTP_403_FORBIDDEN)

        # Charlie (RESEARCH_ANALYST in Beta) creates a recommendation & research article in Beta
        self.client.force_authenticate(user=self.charlie)
        rec_beta_res = self.client.post(
            reverse("admin_api:admin-recommendations-list"),
            self._rec_payload("Beta Reliance Call"),
            format="json",
        )
        self.assertEqual(rec_beta_res.status_code, status.HTTP_201_CREATED)
        beta_rec_id = rec_beta_res.data["data"]["id"]
        self.assertEqual(rec_beta_res.data["data"]["organization_id"], beta_id)

        research_beta = self.client.post(
            reverse("admin_api:admin-research-create"),
            {
                "title": "Beta Q4 Outlook",
                "summary": "Summary",
                "body": "Detailed report",
                "visibility": "FREE",
                "status": "PUBLISHED",
            },
            format="json",
        )
        self.assertEqual(research_beta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(research_beta.data["data"]["organization_id"], beta_id)

        # Alice (in Alpha) cannot view/update Beta's recommendation, research, users, or audit logs
        self.client.force_authenticate(user=self.alice)
        self.assertEqual(
            self.client.get(
                reverse("admin_api:admin-recommendations-detail", kwargs={"rec_id": beta_rec_id}),
                **alpha_headers,
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        alpha_rec_list = self.client.get(
            reverse("admin_api:admin-recommendations-list"), **alpha_headers
        )
        self.assertEqual(alpha_rec_list.status_code, status.HTTP_200_OK)
        self.assertEqual([r["id"] for r in alpha_rec_list.data["results"]], [alpha_rec_id])

        alpha_research_list = self.client.get(
            reverse("admin_api:admin-research-create"), **alpha_headers
        )
        self.assertEqual(alpha_research_list.data["results"], [])

        # System settings are isolated per organization with the same setting_key
        set_alpha = self.client.put(
            reverse("admin_api:admin-settings"),
            {"setting_key": "max_recommendation_legs", "setting_value": {"value": 4}},
            format="json",
            **alpha_headers,
        )
        self.assertEqual(set_alpha.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.bob)
        set_beta = self.client.put(
            reverse("admin_api:admin-settings"),
            {"setting_key": "max_recommendation_legs", "setting_value": {"value": 8}},
            format="json",
            **beta_headers,
        )
        self.assertEqual(set_beta.status_code, status.HTTP_200_OK)

        self.assertEqual(
            SystemSetting.objects.get(
                organization_id=alpha_id, setting_key="max_recommendation_legs"
            ).setting_value["value"],
            4,
        )
        self.assertEqual(
            SystemSetting.objects.get(
                organization_id=beta_id, setting_key="max_recommendation_legs"
            ).setting_value["value"],
            8,
        )

        # Audit logs are isolated per organization
        self.client.force_authenticate(user=self.alice)
        alpha_logs = self.client.get(
            reverse("admin_api:admin-audit-logs"), **alpha_headers
        )
        self.assertEqual(alpha_logs.status_code, status.HTTP_200_OK)
        self.assertTrue(
            all(entry["organization_id"] == alpha_id for entry in alpha_logs.data["results"])
        )
        self.assertTrue(len(alpha_logs.data["results"]) >= 2)

        # Org Admin cannot assign global platform roles
        esc_res = self.client.post(
            reverse("accounts:roles-assign"),
            {"user_id": self.alice.id, "role_name": Role.RoleName.ADMIN},
            format="json",
            **alpha_headers,
        )
        self.assertEqual(esc_res.status_code, status.HTTP_403_FORBIDDEN)

        # Org Admin cannot deactivate users outside their org
        toggle_other = self.client.post(
            reverse("admin_api:admin-users-toggle-active", kwargs={"user_id": self.charlie.id}),
            {"is_active": False},
            format="json",
            **alpha_headers,
        )
        self.assertEqual(toggle_other.status_code, status.HTTP_404_NOT_FOUND)

        # User list in Alpha only shows Alpha members
        alpha_users = self.client.get(reverse("admin_api:admin-users-list"), **alpha_headers)
        self.assertEqual([u["email"] for u in alpha_users.data["results"]], [self.alice.email])

    def test_multi_org_admin_requires_explicit_context_when_admin_of_multiple_orgs(self):
        org_alpha = self._create_org_as_super_admin(
            "Alpha Advisory", "ALPHA", self.alice.email
        )
        org_beta = self._create_org_as_super_admin(
            "Beta Capital", "BETA", self.alice.email
        )
        self.client.force_authenticate(user=self.alice)

        res = self.client.get(reverse("admin_api:admin-recommendations-list"))
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["error"]["code"], "ORGANIZATION_CONTEXT_REQUIRED")

        res_a = self.client.get(
            reverse("admin_api:admin-recommendations-list"),
            HTTP_X_ORGANIZATION_ID=str(org_alpha["id"]),
        )
        res_b = self.client.get(
            reverse("admin_api:admin-recommendations-list"),
            HTTP_X_ORGANIZATION_ID=str(org_beta["id"]),
        )
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        self.assertEqual(res_b.status_code, status.HTTP_200_OK)

        my_orgs = self.client.get(reverse("organizations:my-organizations"))
        self.assertEqual(my_orgs.status_code, status.HTTP_200_OK)
        self.assertEqual(len(my_orgs.data["data"]), 2)

        set_def = self.client.post(
            reverse(
                "organizations:set-default-organization",
                kwargs={"org_id": org_beta["id"]},
            )
        )
        self.assertEqual(set_def.status_code, status.HTTP_200_OK)
        self.assertTrue(set_def.data["data"]["is_default"])

        me_res = self.client.get(reverse("accounts:me"))
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(me_res.data["data"]["organizations"]), 2)

    def test_django_admin_page_scopes_by_organization(self):
        org_alpha = Organization.objects.create(
            name="Alpha Advisory", slug="alpha-advisory", code="ALPHA"
        )
        org_beta = Organization.objects.create(
            name="Beta Capital", slug="beta-capital", code="BETA"
        )
        add_or_update_member(
            organization=org_alpha, user=self.alice, role_name=Role.RoleName.ADMIN
        )

        rec_a = create_recommendation(
            created_by=self.alice,
            organization=org_alpha,
            validated_data={
                "title": "Alpha Admin Rec",
                "underlying_symbol": "RELIANCE",
                "exchange": self.nse,
            },
            legs_data=[
                {
                    "leg_number": 1,
                    "instrument": self.instrument,
                    "transaction_type": "BUY",
                    "product_type": "CNC",
                    "quantity_type": "LOTS",
                    "recommended_quantity": 1,
                }
            ],
        )
        rec_b = create_recommendation(
            created_by=self.bob,
            organization=org_beta,
            validated_data={
                "title": "Beta Admin Rec",
                "underlying_symbol": "RELIANCE",
                "exchange": self.nse,
            },
            legs_data=[
                {
                    "leg_number": 1,
                    "instrument": self.instrument,
                    "transaction_type": "BUY",
                    "product_type": "CNC",
                    "quantity_type": "LOTS",
                    "recommended_quantity": 1,
                }
            ],
        )

        rf = RequestFactory()
        model_admin = RecommendationAdmin(Recommendation, AdminSite())

        alice_req = rf.get("/django-admin/recommendations/recommendation/")
        alice_req.user = self.alice
        alice_qs = model_admin.get_queryset(alice_req)
        self.assertEqual(list(alice_qs.values_list("id", flat=True)), [rec_a.id])
        self.assertTrue(model_admin.has_change_permission(alice_req, rec_a))
        self.assertFalse(model_admin.has_change_permission(alice_req, rec_b))

        super_req = rf.get("/django-admin/recommendations/recommendation/")
        super_req.user = self.super_admin
        super_qs = model_admin.get_queryset(super_req)
        self.assertEqual(super_qs.count(), 2)

    def test_superadmin_ui_creates_org_with_dedicated_admin_and_isolates_portals(self):
        from django.test import Client

        web = Client()
        # SuperAdmin logs into /portal/login/ -> redirected to /superadmin/
        login_res = web.post(
            reverse("org_ui:portal-login"),
            {"email": self.super_admin.email, "password": "StrongPassword!123"},
        )
        self.assertEqual(login_res.status_code, 302)
        self.assertEqual(login_res.url, reverse("org_ui:superadmin-dashboard"))

        # SuperAdmin creates Gamma Org + brand-new dedicated admin account inline
        create_res = web.post(
            reverse("org_ui:superadmin-dashboard"),
            {
                "action": "create_org",
                "name": "Gamma Wealth",
                "code": "GAMMA",
                "contact_email": "contact@gamma.in",
                "admin_first_name": "Gamma",
                "admin_last_name": "Admin",
                "admin_email": "gamma.admin@gamma.in",
                "admin_password": "GammaStrongPass!123",
            },
        )
        gamma = Organization.objects.get(code="GAMMA")
        self.assertEqual(create_res.status_code, 302)
        self.assertEqual(
            create_res.url, reverse("org_ui:org-detail-ui", kwargs={"org_id": gamma.id})
        )

        # Dedicated admin account was created, verified, staff, and assigned ADMIN in Gamma
        gamma_admin = User.objects.get(email="gamma.admin@gamma.in")
        self.assertTrue(gamma_admin.is_verified)
        self.assertTrue(gamma_admin.is_active)
        self.assertTrue(gamma_admin.is_staff)
        self.assertFalse(gamma_admin.is_superuser)
        self.assertTrue(
            OrganizationMembership.objects.filter(
                organization=gamma,
                user=gamma_admin,
                role__role_name=Role.RoleName.ADMIN,
                is_active=True,
            ).exists()
        )

        # Create a second org (Delta) via API with inline admin creation
        self.client.force_authenticate(user=self.super_admin)
        delta_res = self.client.post(
            reverse("admin_api:admin-organizations-list"),
            {
                "name": "Delta Brokers",
                "code": "DELTA",
                "admin_email": "delta.admin@delta.in",
                "admin_password": "DeltaStrongPass!123",
            },
            format="json",
        )
        self.assertEqual(delta_res.status_code, status.HTTP_201_CREATED)
        delta_id = delta_res.data["data"]["id"]

        # Log in as Gamma's dedicated Org Admin in browser UI
        org_web = Client()
        org_login = org_web.post(
            reverse("org_ui:portal-login"),
            {"email": "gamma.admin@gamma.in", "password": "GammaStrongPass!123"},
        )
        self.assertEqual(org_login.status_code, 302)
        self.assertEqual(org_login.url, reverse("org_ui:org-portal-home"))

        # /org-admin/ redirects Gamma Admin straight to Gamma's detail UI
        portal_home = org_web.get(reverse("org_ui:org-portal-home"))
        self.assertEqual(portal_home.status_code, 302)
        self.assertEqual(
            portal_home.url, reverse("org_ui:org-detail-ui", kwargs={"org_id": gamma.id})
        )

        # Gamma Admin sees Gamma's detail UI
        gamma_page = org_web.get(
            reverse("org_ui:org-detail-ui", kwargs={"org_id": gamma.id})
        )
        self.assertEqual(gamma_page.status_code, 200)
        self.assertContains(gamma_page, "Gamma Wealth")

        # Gamma Admin CANNOT access SuperAdmin console (redirected) or Delta's detail UI (403)
        super_try = org_web.get(reverse("org_ui:superadmin-dashboard"))
        self.assertEqual(super_try.status_code, 302)
        self.assertEqual(super_try.url, reverse("org_ui:org-portal-home"))

        delta_try = org_web.get(
            reverse("org_ui:org-detail-ui", kwargs={"org_id": delta_id})
        )
        self.assertEqual(delta_try.status_code, 403)

    def test_django_admin_broker_shows_org_admin_and_scopes_permissions(self):
        from apps.brokers.admin import BrokerAdmin
        from apps.brokers.models import Broker

        org_one = self._create_org_as_super_admin("Org One", "ORG1", self.alice.email)
        org_two = self._create_org_as_super_admin("Org Two", "ORG2", self.bob.email)

        self.assertEqual(Broker.objects.filter(organization_id=org_one["id"]).count(), 5)
        self.assertEqual(Broker.objects.filter(organization_id=org_two["id"]).count(), 5)

        rf = RequestFactory()
        broker_admin = BrokerAdmin(Broker, AdminSite())

        # Bob is Org Two Admin: has module/add/view permissions and sees ONLY Org Two brokers
        self.bob.refresh_from_db()
        self.assertTrue(self.bob.is_staff)
        bob_req = rf.get("/django-admin/brokers/broker/")
        bob_req.user = self.bob
        self.assertTrue(broker_admin.has_module_permission(bob_req))
        self.assertTrue(broker_admin.has_add_permission(bob_req))
        self.assertTrue(broker_admin.has_view_permission(bob_req))

        bob_qs = broker_admin.get_queryset(bob_req)
        self.assertEqual(bob_qs.count(), 5)
        self.assertTrue(all(b.organization_id == org_two["id"] for b in bob_qs))

        # BrokerAdmin.organization_admins displays the org's admin email
        sample_broker = bob_qs.first()
        self.assertIn(self.bob.email, broker_admin.organization_admins(sample_broker))

        # Test side-by-side Organization & Admin dropdown menus + no right filter sidebar
        from django.test import Client

        super_web = Client()
        super_web.force_login(self.super_admin)
        all_res = super_web.get("/django-admin/brokers/broker/")
        self.assertEqual(all_res.status_code, 200)
        self.assertContains(all_res, 'id="brokerOrgDropdownBtn"')
        self.assertContains(all_res, 'id="brokerOrgDropdownMenu"')
        self.assertContains(all_res, 'id="brokerAdminDropdownBtn"')
        self.assertContains(all_res, 'id="brokerAdminDropdownMenu"')
        self.assertNotContains(all_res, 'id="changelist-filter"')
        self.assertContains(all_res, self.bob.email)
        self.assertContains(all_res, self.alice.email)

        org_only_res = super_web.get(
            f"/django-admin/brokers/broker/?organization__id__exact={org_two['id']}"
        )
        self.assertEqual(org_only_res.status_code, 200)
        self.assertContains(org_only_res, "ORG2")
        self.assertNotContains(org_only_res, f"/superadmin/organizations/{org_one['id']}/")
        org_only_html = org_only_res.content.decode()
        admin_menu_html = org_only_html.split('id="brokerAdminDropdownMenu"')[1].split("</div>")[0]
        self.assertIn(self.bob.email, admin_menu_html)
        self.assertNotIn(self.alice.email, admin_menu_html)

        filtered_res = super_web.get(
            f"/django-admin/brokers/broker/?organization__id__exact={org_two['id']}&org_admin={self.bob.id}"
        )
        self.assertEqual(filtered_res.status_code, 200)
        self.assertContains(filtered_res, "ORG2")
        self.assertNotContains(filtered_res, f"/superadmin/organizations/{org_one['id']}/")

