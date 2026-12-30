"""Comprehensive test suite for multi-organization Admin API and Django Admin."""
from decimal import Decimal
from apps.brokers.apps import DEFAULT_BROKER_CATALOG

from django.contrib.admin.sites import AdminSite
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role, ensure_default_role
from apps.configuration.models import SystemSetting
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import add_or_update_member
from apps.research.admin import RecommendationAdmin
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
                "admin_user_id": User.objects.get(email=admin_email).pk,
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
                role__role_name=Role.RoleName.ORG_ADMIN,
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
            {"user_id": self.alice.pk, "role_name": Role.RoleName.USER},
            format="json",
        )
        self.assertEqual(add_alice.status_code, status.HTTP_201_CREATED)

        add_charlie = self.client.post(
            reverse("admin_api:admin-organizations-members", kwargs={"org_id": beta_id}),
            {"user_id": self.charlie.pk, "role_name": Role.RoleName.RESEARCH_ANALYST},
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
        self.assertEqual(rec_alpha_res.status_code, status.HTTP_403_FORBIDDEN)
        # Seed Alpha through the authorized platform account, then restore Alice.
        self.client.force_authenticate(user=self.super_admin)
        rec_alpha_res = self.client.post(
            reverse("admin_api:admin-recommendations-list"),
            self._rec_payload("Alpha Reliance Call"), format="json", **alpha_headers,
        )
        self.client.force_authenticate(user=self.alice)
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
        self.assertFalse(self.alice.user_roles.filter(role__role_name=Role.RoleName.ADMIN).exists())
        alice_qs = model_admin.get_queryset(alice_req)
        self.assertEqual(list(alice_qs.values_list("id", flat=True)), [rec_a.id])
        self.assertTrue(model_admin.has_change_permission(alice_req, rec_a))
        self.assertFalse(model_admin.has_change_permission(alice_req, rec_b))

        super_req = rf.get("/django-admin/recommendations/recommendation/")
        super_req.user = self.super_admin
        super_qs = model_admin.get_queryset(super_req)
        self.assertEqual(super_qs.count(), 2)

    def test_superadmin_ui_creates_org_with_dedicated_admin_and_isolates_portals(self):
        # Unauthenticated root redirects to /superadmin/login/, which renders 200
        web = Client()
        root_res = web.get("/")
        self.assertEqual(root_res.status_code, 302)
        self.assertEqual(root_res.url, "/superadmin/login/")
        login_res = web.get("/superadmin/login/")
        self.assertEqual(login_res.status_code, 200)

        # SuperAdmin creates Gamma Org + brand-new dedicated admin account via API
        self.client.force_authenticate(user=self.super_admin)
        gamma_res = self.client.post(
            reverse("admin_api:admin-organizations-list"),
            {
                "name": "Gamma Wealth",
                "code": "GAMMA",
                "contact_email": "contact@gamma.in",
                "admin_first_name": "Gamma",
                "admin_last_name": "Admin",
                "admin_email": "gamma.admin@gamma.in",
                "admin_password": "GammaStrongPass!123",
            },
            format="json",
        )
        self.assertEqual(gamma_res.status_code, status.HTTP_201_CREATED)
        gamma = Organization.objects.get(code="GAMMA")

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
                role__role_name=Role.RoleName.ORG_ADMIN,
                is_active=True,
            ).exists()
        )

        # Create a second org (Delta) via API with inline admin creation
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

        # Gamma Admin logs in via JWT endpoint used by Flutter UI
        anon_client = APIClient()
        jwt_res = anon_client.post(
            reverse("accounts:login"),
            {"email": "gamma.admin@gamma.in", "password": "GammaStrongPass!123"},
            format="json",
        )
        self.assertEqual(jwt_res.status_code, status.HTTP_200_OK)
        self.assertNotIn("tokens", jwt_res.data["data"])
        self.assertIn("challenge", jwt_res.data["data"])

        # Gamma Admin accesses Gamma via API but CANNOT access SuperAdmin org creation or Delta
        self.client.force_authenticate(user=gamma_admin)
        gamma_api = self.client.get(
            reverse("admin_api:admin-organizations-detail", kwargs={"org_id": gamma.id})
        )
        self.assertEqual(gamma_api.status_code, status.HTTP_200_OK)
        self.assertEqual(gamma_api.data["data"]["name"], "Gamma Wealth")

        delta_api_try = self.client.get(
            reverse("admin_api:admin-organizations-detail", kwargs={"org_id": delta_id})
        )
        self.assertEqual(delta_api_try.status_code, status.HTTP_403_FORBIDDEN)

        create_org_try = self.client.post(
            reverse("admin_api:admin-organizations-list"),
            {"name": "Forbidden Org", "code": "FORB"},
            format="json",
        )
        self.assertEqual(create_org_try.status_code, status.HTTP_403_FORBIDDEN)

    def test_django_admin_broker_shows_org_admin_and_scopes_permissions(self):
        from apps.brokers.admin import BrokerAdmin
        from apps.brokers.models import Broker

        org_one = self._create_org_as_super_admin("Org One", "ORG1", self.alice.email)
        org_two = self._create_org_as_super_admin("Org Two", "ORG2", self.bob.email)

        self.assertEqual(Broker.objects.filter(organization_id=org_one["id"]).count(), len(DEFAULT_BROKER_CATALOG))
        self.assertEqual(Broker.objects.filter(organization_id=org_two["id"]).count(), len(DEFAULT_BROKER_CATALOG))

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
        self.assertEqual(bob_qs.count(), len(DEFAULT_BROKER_CATALOG))
        self.assertTrue(all(b.organization_id == org_two["id"] for b in bob_qs))

        # BrokerAdmin.organization_admins displays the org's admin email
        sample_broker = bob_qs.first()
        self.assertIn(self.bob.email, broker_admin.organization_admins(sample_broker))

        # Stock Django Admin changelist + OrganizationAdminUserFilter still filter cleanly
        super_web = Client()
        super_web.force_login(self.super_admin)
        all_res = super_web.get("/django-admin/brokers/broker/")
        self.assertEqual(all_res.status_code, 200)
        self.assertContains(all_res, self.bob.email)
        self.assertContains(all_res, self.alice.email)

        filtered_res = super_web.get(
            f"/django-admin/brokers/broker/?organization__id__exact={org_two['id']}&org_admin={self.bob.id}"
        )
        self.assertEqual(filtered_res.status_code, 200)
        self.assertContains(filtered_res, "ORG2")
        self.assertNotContains(
            filtered_res,
            f"/django-admin/organizations/organization/{org_one['id']}/change/",
        )


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
)
class MultiTenantDjangoPortalTests(TestCase):
    """End-to-end tests for Super Admin UI, dynamic `/o/<slug>/` links, and tenant isolation."""

    def setUp(self):
        for role_name in (
            Role.RoleName.ADMIN,
            Role.RoleName.RESEARCH_ANALYST,
            Role.RoleName.SUPPORT,
            Role.RoleName.USER,
        ):
            ensure_default_role(role_name)

        self.super_admin = User.objects.create_superuser(
            email="platform.root@wiseinvestor.in",
            password="RootPassword!123",
            first_name="Platform",
            last_name="Root",
        )

    def test_superadmin_login_ten_sections_and_logout(self):
        web = Client()
        self.assertEqual(web.get("/").url, "/superadmin/login/")
        self.assertEqual(web.get("/superadmin/").status_code, 302)

        # Invalid password rejected
        bad = web.post(
            reverse("superadmin:login"),
            {"email": "platform.root@wiseinvestor.in", "password": "WrongPassword"},
        )
        self.assertEqual(bad.status_code, 200)
        self.assertContains(bad, "Invalid email or password.")

        # Valid login opens dashboard and all 10 sidebar sections
        ok = web.post(
            reverse("superadmin:login"),
            {"email": "platform.root@wiseinvestor.in", "password": "RootPassword!123"},
        )
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(ok.url, "/superadmin/")
        self.assertEqual(web.get("/").url, "/superadmin/")

        for route_name in (
            "superadmin:dashboard",
            "superadmin:org_list",
            "superadmin:broker_list",
            "superadmin:user_list",
            "superadmin:instrument_list",
            "superadmin:subscription_list",
            "superadmin:recommendation_list",
            "superadmin:research_list",
            "superadmin:audit_list",
            "superadmin:settings_list",
        ):
            res = web.get(reverse(route_name))
            self.assertEqual(res.status_code, 200, f"Failed route {route_name}")

        out = web.post(reverse("superadmin:logout"))
        self.assertEqual(out.status_code, 302)
        self.assertEqual(web.get("/superadmin/").status_code, 302)

    def test_dynamic_org_link_workflow_and_cross_tenant_isolation(self):
        from django.core import mail
        from django.test import override_settings

        # 1. Super Admin must supply the initial password.
        super_web = Client()
        super_web.post(
            reverse("superadmin:login"),
            {"email": "platform.root@wiseinvestor.in", "password": "RootPassword!123"},
        )
        abc_data = {
            "name": "ABC Securities",
            "slug": "abcsecurities",
            "code": "ABCSEC",
            "contact_email": "ops@abcsecurities.in",
            "is_active": "on",
            "admin_email": "admin@abcsecurities.in",
            "admin_first_name": "ABC",
            "admin_last_name": "Admin",
        }
        rejected = super_web.post(reverse("superadmin:org_create"), abc_data)
        self.assertEqual(rejected.status_code, 200)
        self.assertIn("admin_password", rejected.context["form"].errors)
        self.assertFalse(Organization.objects.filter(slug="abcsecurities").exists())
        abc_create = super_web.post(reverse("superadmin:org_create"), {
            **abc_data, "admin_password": "AbcStrongPassword!123",
        })
        self.assertEqual(abc_create.status_code, 302)
        abc_org = Organization.objects.get(slug="abcsecurities")
        detail_res = super_web.get(reverse("superadmin:org_detail", kwargs={"org_id": abc_org.id}))
        self.assertContains(detail_res, "/o/abcsecurities/")
        with override_settings(PUBLIC_BASE_URL="https://portal.wiseinvestor.in"):
            prod_detail = super_web.get(reverse("superadmin:org_detail", kwargs={"org_id": abc_org.id}))
            self.assertContains(prod_detail, "https://portal.wiseinvestor.in/o/abcsecurities/")

        # Task 4: ABC Admin user appears in Users section with ORG_ADMIN role & ABC Securities org
        users_res = super_web.get(reverse("superadmin:user_list"))
        self.assertContains(users_res, "a***@a***.in")
        self.assertNotContains(users_res, "admin@abcsecurities.in")
        self.assertContains(users_res, "Show sensitive data")
        unhidden = super_web.get(reverse("superadmin:user_list"), {"unhide":"1"})
        self.assertContains(unhidden, "admin@abcsecurities.in")
        self.assertContains(unhidden, "Hide sensitive data")
        self.assertIn("no-store", unhidden["Cache-Control"])
        self.assertContains(users_res, "ORG_ADMIN")
        self.assertContains(users_res, "ABC Securities")
        self.assertTrue(User.objects.get(email="admin@abcsecurities.in").check_password("AbcStrongPassword!123"))

        super_web.post(
            reverse("superadmin:org_create"),
            {
                "name": "XYZ Brokers",
                "slug": "xyzbrokers",
                "code": "XYZBRK",
                "contact_email": "ops@xyzbrokers.in",
                "is_active": "on",
                "admin_email": "admin@xyzbrokers.in",
                "admin_first_name": "XYZ",
                "admin_password": "XyzStrongPassword!123",
            },
        )

        # 2. Fresh logged-out browser opens copied ABC & XYZ URLs -> shows org-branded login + forgot-password link
        abc_browser = Client()
        abc_landing = abc_browser.get("/o/abcsecurities/")
        self.assertEqual(abc_landing.status_code, 200)
        self.assertContains(abc_landing, "ABC Securities")
        self.assertContains(abc_landing, "/o/abcsecurities/forgot-password/")
        self.assertEqual(abc_browser.get("/o/abcsecurities/login/").status_code, 200)
        self.assertEqual(abc_browser.get("/o/abcsecurities/forgot-password/").status_code, 200)

        # Organization-scoped forgot-password: XYZ admin on ABC forgot-password sends ZERO mail
        outbox_before = len(mail.outbox)
        abc_browser.post(
            "/o/abcsecurities/forgot-password/",
            {"email": "admin@xyzbrokers.in"},
        )
        self.assertEqual(len(mail.outbox), outbox_before)

        # ABC admin on ABC forgot-password receives scoped setup/reset URL; cross-org token URL fails (400)
        abc_browser.post(
            "/o/abcsecurities/forgot-password/",
            {"email": "admin@abcsecurities.in"},
        )
        self.assertEqual(len(mail.outbox), outbox_before + 1)
        forgot_url = [line for line in mail.outbox[-1].body.splitlines() if "/o/abcsecurities/password-setup/" in line][0]
        forgot_path = forgot_url.split("://", 1)[1].split("/", 1)[1]
        xyz_tamper_path = forgot_path.replace("o/abcsecurities/", "o/xyzbrokers/")
        self.assertEqual(Client().get(f"/{xyz_tamper_path}").status_code, 200)
        self.assertContains(Client().get(f"/{xyz_tamper_path}"), "invalid or has expired")
        self.assertEqual(Client().post(f"/{xyz_tamper_path}", {"new_password1": "AbcNewPass!123", "new_password2": "AbcNewPass!123"}).status_code, 400)

        # Consuming ABC's reset URL updates password and invalidates reuse
        abc_reset = Client().post(
            f"/{forgot_path}",
            {"new_password1": "AbcUpdatedPassword!456", "new_password2": "AbcUpdatedPassword!456"},
        )
        self.assertEqual(abc_reset.status_code, 302)
        self.assertEqual(
            Client().post(
                f"/{forgot_path}",
                {"new_password1": "OtherPass!123", "new_password2": "OtherPass!123"},
            ).status_code,
            400,
        )

        # Invalid & inactive org handling
        self.assertEqual(abc_browser.get("/o/unknown-org/").status_code, 404)

        # XYZ Admin tries logging into ABC's portal -> rejected
        cross_login = abc_browser.post(
            "/o/abcsecurities/login/",
            {"email": "admin@xyzbrokers.in", "password": "XyzStrongPassword!123"},
        )
        self.assertEqual(cross_login.status_code, 200)
        self.assertContains(cross_login, "Invalid email or password.")

        # Task 6: API POST /api/v1/auth/login/ supports optional organization_slug & blocks cross-tenant
        api_client = APIClient()
        api_ok = api_client.post(
            reverse("accounts:login"),
            {
                "email": "admin@abcsecurities.in",
                "password": "AbcUpdatedPassword!456",
                "organization_slug": "abcsecurities",
            },
            format="json",
        )
        self.assertEqual(api_ok.status_code, status.HTTP_200_OK)
        self.assertNotIn("tokens", api_ok.data["data"])
        self.assertIn("challenge", api_ok.data["data"])
        api_cross = api_client.post(
            reverse("accounts:login"),
            {
                "email": "admin@xyzbrokers.in",
                "password": "XyzStrongPassword!123",
                "organization_slug": "abcsecurities",
            },
            format="json",
        )
        self.assertEqual(api_cross.status_code, status.HTTP_403_FORBIDDEN)

        # Grant ABC Admin database permissions for all org portal modules
        from django.contrib.auth.models import Permission
        from apps.organizations.portal_utils import ORG_PORTAL_PERMISSION_FILTER

        abc_admin_user = User.objects.get(email="admin@abcsecurities.in")
        abc_admin_user.user_permissions.add(*Permission.objects.filter(ORG_PORTAL_PERMISSION_FILTER))
        xyz_admin_user = User.objects.get(email="admin@xyzbrokers.in")
        xyz_admin_user.user_permissions.add(*Permission.objects.filter(ORG_PORTAL_PERMISSION_FILTER))

        # ABC Admin signs in -> redirected to /o/abcsecurities/dashboard/
        abc_login = abc_browser.post(
            "/o/abcsecurities/login/",
            {"email": "admin@abcsecurities.in", "password": "AbcUpdatedPassword!456"},
        )
        self.assertEqual(abc_login.status_code, 302)
        self.assertEqual(abc_login.url, "/o/abcsecurities/dashboard/")

        # ABC Admin cannot open Super Admin or XYZ Portal
        self.assertEqual(abc_browser.get("/superadmin/").status_code, 403)
        self.assertEqual(abc_browser.get("/o/xyzbrokers/dashboard/").status_code, 403)

        # ABC Admin creates an ORG_MEMBER via /o/abcsecurities/members/create/
        mem_create = abc_browser.post(
            "/o/abcsecurities/members/create/",
            {
                "email": "trader1@abcsecurities.in",
                "first_name": "Trader",
                "last_name": "One",
                "role_name": Role.RoleName.ORG_MEMBER,
                "is_active": "on",
                "password": "TraderPassword!123",
            },
        )
        self.assertEqual(mem_create.status_code, 302)
        abc_trader_mem = OrganizationMembership.objects.get(
            organization=abc_org, user__email="trader1@abcsecurities.in"
        )
        self.assertEqual(abc_trader_mem.role.role_name, Role.RoleName.ORG_MEMBER)

        # New member appears in Super Admin Users section linked to ABC Securities
        users_after = super_web.get(reverse("superadmin:user_list"))
        self.assertContains(users_after, "t***@a***.in")
        self.assertNotContains(users_after, "trader1@abcsecurities.in")
        self.assertContains(users_after, "ORG_MEMBER")

        # XYZ Admin cannot view or edit ABC member ID via URL tampering (IDOR test)
        xyz_browser = Client()
        xyz_browser.post(
            "/o/xyzbrokers/login/",
            {"email": "admin@xyzbrokers.in", "password": "XyzStrongPassword!123"},
        )
        self.assertEqual(
            xyz_browser.get(f"/o/xyzbrokers/members/{abc_trader_mem.id}/").status_code, 404
        )
        self.assertEqual(
            xyz_browser.post(f"/o/xyzbrokers/members/{abc_trader_mem.id}/edit/").status_code, 404
        )

        # Regular ABC ORG_MEMBER can view dashboard (200) but not admin routes (403)
        trader_browser = Client()
        t_login = trader_browser.post(
            "/o/abcsecurities/login/",
            {"email": "trader1@abcsecurities.in", "password": "TraderPassword!123"},
        )
        self.assertEqual(t_login.status_code, 302)
        self.assertEqual(trader_browser.get("/o/abcsecurities/dashboard/").status_code, 200)
        self.assertEqual(trader_browser.get("/o/abcsecurities/members/").status_code, 403)
        for admin_only_path in (
            "/o/abcsecurities/profile/",
            "/o/abcsecurities/users/",
            "/o/abcsecurities/brokers/",
            "/o/abcsecurities/instruments/",
            "/o/abcsecurities/subscriptions/",
            "/o/abcsecurities/recommendations/",
            "/o/abcsecurities/research/",
            "/o/abcsecurities/audit/",
            "/o/abcsecurities/settings/",
        ):
            self.assertEqual(trader_browser.get(admin_only_path).status_code, 403)

        # ABC Org Admin can access all upgraded sidebar pages with strict tenant isolation
        from apps.brokers.models import Broker
        from apps.configuration.models import SystemSetting

        xyz_org = Organization.objects.get(slug="xyzbrokers")
        xyz_broker = Broker.objects.filter(organization=xyz_org).first()
        self.assertIsNotNone(xyz_broker)
        SystemSetting.objects.create(
            organization=xyz_org,
            setting_key="xyz_secret_key",
            setting_value={"secret": True},
        )

        for route_name in (
            "org_portal:dashboard",
            "org_portal:profile",
            "org_portal:member_list",
            "org_portal:user_list",
            "org_portal:broker_list",
            "org_portal:instrument_list",
            "org_portal:subscription_list",
            "org_portal:recommendation_list",
            "org_portal:research_list",
            "org_portal:audit_list",
            "org_portal:settings_list",
        ):
            res = abc_browser.get(reverse(route_name, kwargs={"organization_slug": "abcsecurities"}))
            self.assertEqual(res.status_code, 200, f"Failed org route {route_name}")

        # Cross-tenant data isolation on settings, users, and broker toggle
        abc_settings_page = abc_browser.get("/o/abcsecurities/settings/")
        self.assertNotContains(abc_settings_page, "xyz_secret_key")
        abc_users_page = abc_browser.get("/o/abcsecurities/users/")
        self.assertContains(abc_users_page, "t***@a***.in")
        self.assertNotContains(abc_users_page, "trader1@abcsecurities.in")
        self.assertNotContains(abc_users_page, "admin@xyzbrokers.in")
        self.assertEqual(
            abc_browser.post(f"/o/abcsecurities/brokers/{xyz_broker.id}/toggle-active/").status_code,
            404,
        )

        # ABC Org Admin can update own profile and save tenant-scoped setting
        prof_res = abc_browser.post(
            "/o/abcsecurities/profile/",
            {
                "name": "ABC Securities Updated",
                "contact_email": "support@abcsecurities.in",
                "description": "Updated description",
            },
        )
        self.assertEqual(prof_res.status_code, 302)
        abc_org.refresh_from_db()
        self.assertEqual(abc_org.name, "ABC Securities Updated")

        setting_res = abc_browser.post(
            "/o/abcsecurities/settings/",
            {"setting_key": "abc_risk_cap", "setting_value": '{"max": 5}'},
        )
        self.assertEqual(setting_res.status_code, 302)
        self.assertTrue(
            SystemSetting.objects.filter(organization=abc_org, setting_key="abc_risk_cap").exists()
        )

        # Platform Super Admin can log into any org's admin portal without an explicit membership
        sa_org_browser = Client()
        sa_org_login = sa_org_browser.post(
            "/o/abcsecurities/login/",
            {"email": "platform.root@wiseinvestor.in", "password": "RootPassword!123"},
        )
        self.assertEqual(sa_org_login.status_code, 302)
        self.assertEqual(sa_org_login.url, "/o/abcsecurities/dashboard/")
        sa_dash = sa_org_browser.get("/o/abcsecurities/dashboard/")
        self.assertEqual(sa_dash.status_code, 200)
        self.assertContains(sa_dash, "SUPER_ADMIN")
        self.assertEqual(sa_org_browser.get("/o/abcsecurities/members/").status_code, 200)
        self.assertEqual(sa_org_browser.get("/o/abcsecurities/settings/").status_code, 200)

        # Deactivating ABC blocks further login & access
        abc_org.is_active = False
        abc_org.save(update_fields=["is_active", "updated_at"])
        self.assertEqual(Client().get("/o/abcsecurities/").status_code, 403)
        self.assertEqual(abc_browser.get("/o/abcsecurities/dashboard/").status_code, 403)

    def test_dynamic_permission_based_sidebar_and_access_control(self):
        from django.contrib.auth.models import Permission
        from apps.organizations.services import create_organization, add_or_update_member

        org = create_organization(
            name="Perm Test Org",
            code="PERMORG",
            slug="permorg",
            created_by=self.super_admin,
            admin_email="root@permorg.in",
            admin_password="PermRootPassword!123",
        )

        # Newly created Org Admin (root@permorg.in) works immediately via Visit link (/o/permorg/)
        visit_landing = Client().get("/o/permorg/")
        self.assertEqual(visit_landing.status_code, 200)
        root_client = Client()
        root_login = root_client.post(
            "/o/permorg/login/",
            {"email": "root@permorg.in", "password": "PermRootPassword!123"},
        )
        self.assertEqual(root_login.status_code, 302)
        self.assertEqual(root_login.url, "/o/permorg/dashboard/")
        self.assertEqual(root_client.get("/o/permorg/dashboard/").status_code, 200)
        self.assertEqual(root_client.get("/o/permorg/members/").status_code, 200)

        def _perm(app_label: str, codename: str) -> Permission:
            return Permission.objects.get(
                content_type__app_label=app_label, codename=codename
            )

        # Admin A: Dashboard, Users, and Brokers only (explicit per-user permissions)
        admin_a = User.objects.create_user(
            email="admin.a@permorg.in",
            password="AdminAPassword!123",
            first_name="Admin",
            last_name="A",
            is_verified=True,
            is_staff=True,
        )
        add_or_update_member(
            organization=org,
            user=admin_a,
            role_name=Role.RoleName.ORG_ADMIN,
            is_active=True,
        )
        admin_a.groups.clear()
        admin_a.user_permissions.add(
            _perm("organizations", "view_organization"),
            _perm("accounts", "view_user"),
            _perm("brokers", "view_broker"),
        )

        client_a = Client()
        res_a_login = client_a.post(
            "/o/permorg/login/",
            {"email": "admin.a@permorg.in", "password": "AdminAPassword!123"},
        )
        self.assertEqual(res_a_login.status_code, 302)
        self.assertEqual(res_a_login.url, "/o/permorg/dashboard/")

        dash_a = client_a.get("/o/permorg/dashboard/")
        self.assertEqual(dash_a.status_code, 200)
        self.assertContains(dash_a, "/o/permorg/dashboard/")
        self.assertContains(dash_a, "/o/permorg/users/")
        self.assertContains(dash_a, "/o/permorg/brokers/")
        self.assertNotContains(dash_a, "/o/permorg/research/")
        self.assertNotContains(dash_a, "/o/permorg/settings/")
        self.assertNotContains(dash_a, "/o/permorg/members/")
        self.assertEqual(client_a.get("/o/permorg/users/").status_code, 200)
        self.assertEqual(client_a.get("/o/permorg/brokers/").status_code, 200)
        self.assertEqual(client_a.get("/o/permorg/research/").status_code, 403)
        self.assertEqual(client_a.get("/o/permorg/settings/").status_code, 403)
        self.assertEqual(client_a.get("/o/permorg/members/").status_code, 403)

        # Admin B: Dashboard and Research only
        admin_b = User.objects.create_user(
            email="admin.b@permorg.in",
            password="AdminBPassword!123",
            first_name="Admin",
            last_name="B",
            is_verified=True,
            is_staff=True,
        )
        add_or_update_member(
            organization=org,
            user=admin_b,
            role_name=Role.RoleName.ORG_ADMIN,
            is_active=True,
        )
        admin_b.groups.clear()
        admin_b.user_permissions.add(
            _perm("organizations", "view_organization"),
            _perm("research", "view_researcharticle"),
        )
        client_b = Client()
        client_b.post(
            "/o/permorg/login/",
            {"email": "admin.b@permorg.in", "password": "AdminBPassword!123"},
        )
        dash_b = client_b.get("/o/permorg/dashboard/")
        self.assertEqual(dash_b.status_code, 200)
        self.assertContains(dash_b, "/o/permorg/research/")
        self.assertNotContains(dash_b, "/o/permorg/users/")
        self.assertNotContains(dash_b, "/o/permorg/brokers/")
        self.assertEqual(client_b.get("/o/permorg/research/").status_code, 200)
        self.assertEqual(client_b.get("/o/permorg/users/").status_code, 403)

        # Admin C: Only Add Admin (add_organizationmembership) permission
        admin_c = User.objects.create_user(
            email="admin.c@permorg.in",
            password="AdminCPassword!123",
            first_name="Admin",
            last_name="C",
            is_verified=True,
            is_staff=True,
        )
        add_or_update_member(
            organization=org,
            user=admin_c,
            role_name=Role.RoleName.ORG_ADMIN,
            is_active=True,
        )
        admin_c.groups.clear()
        admin_c.user_permissions.add(_perm("organizations", "add_organizationmembership"))
        client_c = Client()
        res_c_login = client_c.post(
            "/o/permorg/login/",
            {"email": "admin.c@permorg.in", "password": "AdminCPassword!123"},
        )
        self.assertEqual(res_c_login.status_code, 302)
        self.assertEqual(res_c_login.url, "/o/permorg/members/create/")
        create_c = client_c.get("/o/permorg/members/create/")
        self.assertEqual(create_c.status_code, 200)
        self.assertContains(create_c, "/o/permorg/members/create/")
        self.assertNotContains(create_c, "/o/permorg/dashboard/")
        self.assertNotContains(create_c, "/o/permorg/users/")
        self.assertEqual(client_c.get("/o/permorg/dashboard/").status_code, 403)
        self.assertEqual(client_c.get("/o/permorg/users/").status_code, 403)

        # Live permission update: granting Research to Admin C updates sidebar on next request
        admin_c.user_permissions.add(_perm("research", "view_researcharticle"))
        refreshed_c = client_c.get("/o/permorg/members/create/")
        self.assertContains(refreshed_c, "/o/permorg/research/")
        self.assertEqual(client_c.get("/o/permorg/research/").status_code, 200)


class OrganizationDeletionIntegrityTests(TestCase):
    """Regression tests ensuring organization deletion cleans tenant brokers safely."""

    def setUp(self):
        for role_name in (
            Role.RoleName.SUPER_ADMIN,
            Role.RoleName.ORG_ADMIN,
            Role.RoleName.ADMIN,
            Role.RoleName.USER,
        ):
            ensure_default_role(role_name)

        self.super_admin = User.objects.create_superuser(
            email="delete.root@wiseinvestor.in",
            password="RootPassword!123",
            first_name="Delete",
            last_name="Root",
        )

    def test_django_admin_delete_organization_with_brokers_preserves_global_and_other_orgs(
        self,
    ):
        from django.db import IntegrityError, transaction
        from apps.audit.models import AdminAuditLog
        from apps.audit.services import log_admin_action
        from apps.brokers.models import Broker
        from apps.organizations.services import create_organization

        global_before = list(
            Broker.objects.filter(organization__isnull=True)
            .order_by("id")
            .values_list("id", "broker_code")
        )
        self.assertEqual(len(global_before), len(DEFAULT_BROKER_CATALOG))

        org_one = create_organization(
            name="Delete Org One",
            code="DEL1",
            created_by=self.super_admin,
            admin_email="admin1@del1.in",
            admin_password="AdminPassword!123",
        )
        org_two = create_organization(
            name="Keep Org Two",
            code="KEEP2",
            created_by=self.super_admin,
            admin_email="admin2@keep2.in",
            admin_password="AdminPassword!123",
        )
        org_three = create_organization(
            name="Bulk Delete Org Three",
            code="DEL3",
            created_by=self.super_admin,
            admin_email="admin3@del3.in",
            admin_password="AdminPassword!123",
        )

        # Custom org-scoped broker & setting & pre-existing audit log on org_one
        Broker.objects.create(
            organization=org_one,
            broker_code="CUSTOM_ORG1",
            broker_name="Custom Broker Org 1",
        )
        SystemSetting.objects.create(
            organization=org_one,
            setting_key="max_recommendation_legs",
            setting_value={"value": 3},
        )
        existing_log = log_admin_action(
            actor=self.super_admin,
            organization=org_one,
            action="PRE_DELETE_EVENT",
            entity_type="Organization",
            entity_id=str(org_one.id),
        )

        self.assertEqual(Broker.objects.filter(organization=org_one).count(), len(DEFAULT_BROKER_CATALOG) + 1)
        self.assertEqual(Broker.objects.filter(organization=org_two).count(), len(DEFAULT_BROKER_CATALOG))
        self.assertEqual(Broker.objects.filter(organization=org_three).count(), len(DEFAULT_BROKER_CATALOG))

        admin_client = Client()
        admin_client.force_login(self.super_admin)

        # GET confirmation view lists org brokers to be deleted
        confirm_res = admin_client.get(
            f"/django-admin/organizations/organization/{org_one.id}/delete/"
        )
        self.assertEqual(confirm_res.status_code, 200)
        self.assertContains(confirm_res, "Custom Broker Org 1")

        # POST delete succeeds cleanly without IntegrityError
        del_res = admin_client.post(
            f"/django-admin/organizations/organization/{org_one.id}/delete/",
            {"post": "yes"},
        )
        self.assertEqual(del_res.status_code, 302)

        # org_one and all its owned brokers/memberships/settings are removed (no orphans)
        self.assertFalse(Organization.objects.filter(id=org_one.id).exists())
        self.assertFalse(Broker.objects.filter(organization_id=org_one.id).exists())
        self.assertFalse(Broker.objects.filter(broker_code="CUSTOM_ORG1").exists())
        self.assertFalse(
            OrganizationMembership.objects.filter(organization_id=org_one.id).exists()
        )
        self.assertFalse(
            SystemSetting.objects.filter(organization_id=org_one.id).exists()
        )

        self.assertFalse(User.objects.filter(email='admin1@del1.in').exists())
        self.assertTrue(User.objects.filter(email='admin2@keep2.in').exists())

        # Existing audit log is preserved (SET_NULL) and deletion audit entry is logged
        existing_log.refresh_from_db()
        self.assertIsNone(existing_log.organization)
        self.assertTrue(
            AdminAuditLog.objects.filter(
                action="DJANGO_ADMIN_ORGANIZATION_DELETED",
                entity_type="Organization",
                entity_id=str(org_one.id),
            ).exists()
        )

        # Global/shared brokers and org_two brokers are untouched; no duplicate globals
        self.assertEqual(
            list(
                Broker.objects.filter(organization__isnull=True)
                .order_by("id")
                .values_list("id", "broker_code")
            ),
            global_before,
        )
        self.assertEqual(Broker.objects.filter(organization=org_two).count(), len(DEFAULT_BROKER_CATALOG))

        # Bulk delete org_three via Django Admin action also succeeds cleanly
        bulk_res = admin_client.post(
            "/django-admin/organizations/organization/",
            {
                "action": "delete_selected",
                "_selected_action": [str(org_three.id)],
                "post": "yes",
            },
        )
        self.assertEqual(bulk_res.status_code, 302)
        self.assertFalse(Organization.objects.filter(id=org_three.id).exists())
        self.assertFalse(Broker.objects.filter(organization_id=org_three.id).exists())
        self.assertEqual(Broker.objects.filter(organization=org_two).count(), len(DEFAULT_BROKER_CATALOG))
        self.assertEqual(
            Broker.objects.filter(organization__isnull=True).count(),
            len(global_before),
        )

        # Unique constraints remain enforced (both global & per-org)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Broker.objects.create(
                    organization=None,
                    broker_code="MOCK",
                    broker_name="Duplicate Global Mock",
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Broker.objects.create(
                    organization=org_two,
                    broker_code="MOCK",
                    broker_name="Duplicate Org Mock",
                )

    def test_successful_tenant_delete_removes_only_exclusive_accounts(self):
        from apps.organizations.services import add_or_update_member
        old = Organization.objects.create(name="Old fixture", slug="oldfixture", code="OLDFIX")
        other = Organization.objects.create(name="Other fixture", slug="otherfixture", code="OTHERFIX")
        exclusive = User.objects.create_user(email="exclusive@fixture.test", is_verified=True)
        shared = User.objects.create_user(email="shared@fixture.test", is_verified=True)
        unrelated = User.objects.create_user(email="unrelated@fixture.test", is_verified=True)
        for user in (exclusive, shared, self.super_admin):
            add_or_update_member(organization=old, user=user, role_name=Role.RoleName.ORG_MEMBER, is_active=True)
        # Even an inactive membership elsewhere preserves the identity.
        add_or_update_member(organization=other, user=shared, role_name=Role.RoleName.ORG_MEMBER, is_active=False)
        old.delete()
        self.assertFalse(User.objects.filter(pk=exclusive.pk).exists())
        self.assertEqual(User.objects.filter(pk__in=[shared.pk, unrelated.pk, self.super_admin.pk]).count(), 3)

        last = User.objects.create_user(email="bulkexclusive@fixture.test", is_verified=True)
        add_or_update_member(organization=other, user=last, role_name=Role.RoleName.ORG_MEMBER, is_active=True)
        Organization.objects.filter(pk=other.pk).delete()
        self.assertFalse(User.objects.filter(pk__in=[shared.pk, last.pk]).exists())
        self.assertEqual(User.objects.filter(pk__in=[unrelated.pk, self.super_admin.pk]).count(), 2)

    def test_deletion_preserves_member_referenced_by_other_organization(self):
        from apps.organizations.services import add_or_update_member
        old = Organization.objects.create(name="Former fixture", slug="formerfixture", code="FORMFIX")
        author = User.objects.create_user(email="creator@fixture.test", is_verified=True)
        other = Organization.objects.create(name="Retained fixture", slug="retainedfixture", code="RETFIX", created_by=author)
        add_or_update_member(organization=old, user=author, role_name=Role.RoleName.ORG_MEMBER, is_active=True)
        old.delete()
        self.assertTrue(User.objects.filter(pk=author.pk).exists())
        other.refresh_from_db()
        self.assertEqual(other.created_by_id, author.pk)

    def test_programmatic_delete_and_queryset_delete_clean_up_org_brokers(self):
        from apps.brokers.models import Broker
        from apps.organizations.services import create_organization

        org_a = create_organization(
            name="Prog Org A",
            code="PRGA",
            created_by=self.super_admin,
        )
        org_b = create_organization(
            name="Prog Org B",
            code="PRGB",
            created_by=self.super_admin,
        )
        org_c = create_organization(
            name="Prog Org C",
            code="PRGC",
            created_by=self.super_admin,
        )

        org_a.delete()
        Organization.objects.filter(id=org_b.id).delete()

        self.assertFalse(Organization.objects.filter(id__in=[org_a.id, org_b.id]).exists())
        self.assertFalse(Broker.objects.filter(organization_id__in=[org_a.id, org_b.id]).exists())
        self.assertEqual(Broker.objects.filter(organization=org_c).count(), len(DEFAULT_BROKER_CATALOG))
        self.assertEqual(Broker.objects.filter(organization__isnull=True).count(), len(DEFAULT_BROKER_CATALOG))

    def test_organization_delete_rolls_back_when_protected_user_broker_account_exists(
        self,
    ):
        from django.db.models import ProtectedError
        from apps.brokers.models import Broker, UserBrokerAccount
        from apps.organizations.services import create_organization

        org_prot = create_organization(
            name="Protected Org",
            code="PROT",
            created_by=self.super_admin,
            admin_email="admin@prot.in",
            admin_password="AdminPassword!123",
        )
        SystemSetting.objects.create(
            organization=org_prot,
            setting_key="max_recommendation_legs",
            setting_value={"value": 4},
        )
        org_mock_broker = Broker.objects.get(organization=org_prot, broker_code="MOCK")
        UserBrokerAccount.objects.create(
            user=self.super_admin,
            broker=org_mock_broker,
            broker_client_id="CLIENT-PROT-1",
            account_alias="Protected Account",
        )

        admin_client = Client()
        admin_client.force_login(self.super_admin)

        # Django Admin delete view detects protected UserBrokerAccount and blocks delete
        confirm_res = admin_client.get(
            f"/django-admin/organizations/organization/{org_prot.id}/delete/"
        )
        self.assertEqual(confirm_res.status_code, 200)
        self.assertContains(confirm_res, "Cannot delete")
        self.assertContains(confirm_res, "Protected Account")

        blocked_post = admin_client.post(
            f"/django-admin/organizations/organization/{org_prot.id}/delete/",
            {"post": "yes"},
        )
        self.assertEqual(blocked_post.status_code, 200)
        self.assertTrue(Organization.objects.filter(id=org_prot.id).exists())

        # Programmatic delete raises ProtectedError and leaves zero partial deletions
        with self.assertRaises(ProtectedError):
            org_prot.delete()

        self.assertTrue(Organization.objects.filter(id=org_prot.id).exists())
        self.assertEqual(Broker.objects.filter(organization=org_prot).count(), len(DEFAULT_BROKER_CATALOG))
        self.assertEqual(
            OrganizationMembership.objects.filter(organization=org_prot).count(), 1
        )
        self.assertEqual(SystemSetting.objects.filter(organization=org_prot).count(), 1)
