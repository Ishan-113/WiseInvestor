from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Role
from apps.organizations.models import Organization, OrganizationEgressAssignment, OrganizationEgressEndpoint, OrganizationMembership


@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev")
class DemoSubscriptionTests(APITestCase):
    select_url = "/api/v1/subscriptions/signup-plan/"
    pay_url = "/api/v1/subscriptions/signup-plan/demo-payment/"

    def setUp(self):
        self.org = Organization.objects.create(name="Alpha", slug="alpha", code="ALPHA")
        self.other = Organization.objects.create(name="Beta", slug="beta", code="BETA")
        self.role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)
        self.user = get_user_model().objects.create_user(email="demo@example.test", password="test-pass", is_verified=True)
        self.member = OrganizationMembership.objects.create(user=self.user, organization=self.org, role=self.role, signup_plan="PENDING")
        self.ip = OrganizationEgressEndpoint.objects.create(organization=self.org, public_ip="192.0.2.31", proxy_host="proxy.internal", proxy_port=443, secret_ref="fixture")
        self.client.force_authenticate(self.user)

    def pay(self, tier="GOLD", **extra):
        return self.client.post(self.pay_url, dict(organization_slug=self.org.slug, tier=tier, confirmed=True, **extra), format="json", HTTP_HOST="127.0.0.1")

    def register(self):
        return apps.get_model("payments", "SubscriptionPaymentRegister")

    def test_paid_selection_requires_payment_confirmation_first(self):
        response = self.client.post(self.select_url, dict(organization_slug=self.org.slug, tier="GOLD"), format="json")
        self.assertEqual(response.status_code, 409, response.data)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")
        self.assertFalse(OrganizationEgressAssignment.objects.exists())

    def test_demo_confirmation_never_creates_payment_or_entitlement(self):
        first, second = self.pay(amount="0.01", currency="USD"), self.pay()
        self.assertEqual(first.status_code, 403, first.data)
        self.assertEqual(second.status_code, 403, second.data)
        self.assertFalse(self.register().objects.exists())
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")
        self.assertFalse(OrganizationEgressAssignment.objects.exists())

    def test_paid_selection_stays_pending_without_organization_payment_setup(self):
        response = self.client.get("/api/v1/subscriptions/signup-plan/checkout/", {
            "organization_slug": self.org.slug, "tier": "GOLD",
        }, HTTP_HOST="127.0.0.1")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["data"]["mode"], "DISABLED")
        self.assertTrue(response.data["data"]["payment_setup_pending"])
        create = self.client.post("/api/v1/subscriptions/signup-plan/checkout/", {
            "organization_slug": self.org.slug, "tier": "GOLD",
        }, format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(create.status_code, 409, create.data)
        self.assertEqual(create.data["error"]["code"], "PAYMENT_SETUP_PENDING")
        self.assertFalse(self.register().objects.exists())
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")

        other_member = OrganizationMembership.objects.create(
            user=self.user, organization=self.other, role=self.role, signup_plan="PENDING",
        )
        other_status = self.client.get("/api/v1/subscriptions/signup-plan/checkout/", {
            "organization_slug": self.other.slug, "tier": "GOLD",
        }, HTTP_HOST="127.0.0.1")
        self.assertEqual(other_status.data["data"]["mode"], "DISABLED")
        self.assertTrue(other_status.data["data"]["payment_setup_pending"])
        self.assertEqual(self.pay_for_member(other_member).status_code, 403)

    def pay_for_member(self, member):
        return self.client.post(self.pay_url, {
            "organization_slug": member.organization.slug, "tier": "GOLD", "confirmed": True,
        }, format="json", HTTP_HOST="127.0.0.1")

    def test_free_selection_creates_no_payment_and_no_ip(self):
        response = self.client.post(self.select_url, dict(organization_slug=self.org.slug, tier="FREE"), format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "FREE")
        self.assertFalse(OrganizationEgressAssignment.objects.exists())
        self.assertFalse(self.register().objects.exists())
        self.assertFalse(response.data["data"]["strategy_onboarding_required"])
        self.assertEqual(self.client.get("/api/v1/recommendations/strategy-preferences/", HTTP_X_ORGANIZATION_ID=str(self.org.pk)).status_code, 403)
        self.assertEqual(self.pay().status_code, 403)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "FREE")

    @override_settings(DEBUG=False)
    def test_demo_payment_disabled_outside_dev(self):
        response = self.pay()
        self.assertEqual(response.status_code, 403, response.data)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")

    def test_confirmation_rejects_cross_tenant(self):
        response = self.client.post(self.pay_url, dict(organization_slug=self.other.slug, tier="GOLD", confirmed=True), format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(self.register().objects.exists())

    def test_history_is_scoped_to_the_current_member(self):
        first = self.register().objects.create(membership=self.member, tier="GOLD", amount="1000.00", gateway="DEMO")
        other_member = OrganizationMembership.objects.create(user=self.user, organization=self.other, role=self.role, signup_plan="GOLD")
        self.register().objects.create(membership=other_member, tier="GOLD", amount="1000.00")
        url = "/api/v1/subscriptions/signup-plan/payments/"
        response = self.client.get(url, {"organization_slug": self.org.slug})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["data"]), 1)
        self.assertEqual(response.data["data"][0]["reference"], str(first.reference))

    def test_confirmation_is_required(self):
        response = self.client.post(self.pay_url, dict(organization_slug=self.org.slug, tier="GOLD", confirmed=False), format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(response.status_code, 403, response.data)
        self.assertFalse(self.register().objects.exists())

    def test_free_member_cannot_fetch_or_submit_strategy_data(self):
        self.member.signup_plan = "FREE"
        self.member.save(update_fields=["signup_plan"])
        headers = dict(HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        for path in ("paper/", "strategy-signals/", "v55-ledger/", "strategy-performance/", "v55-operations/"):
            with self.subTest(path=path):
                response = self.client.get("/api/v1/recommendations/" + path, **headers)
                self.assertEqual(response.status_code, 403, response.data)
        response = self.client.post("/api/v1/recommendations/paper/", {"id": 1}, format="json", **headers)
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(self.client.get("/api/v1/recommendations/", **headers).status_code, 200)


    def test_free_cannot_open_strategy_generated_recommendation_directly(self):
        from apps.instruments.models import Exchange
        from apps.recommendations.models import Recommendation

        self.member.signup_plan = "FREE"
        self.member.save(update_fields=["signup_plan"])
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name":"NSE"})
        def recommendation(code):
            return Recommendation.objects.create(
                organization=self.org, recommendation_code=code, title=code,
                underlying_symbol="DEMO", exchange=exchange, created_by=self.user,
                status=Recommendation.Status.PUBLISHED,
            )
        ordinary, v55 = recommendation("NORMAL-TEST"), recommendation("V55-SIGNAL-902")
        headers = dict(HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        result = self.client.get("/api/v1/recommendations/", **headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual({row["recommendation_code"] for row in result.data["results"]}, {"NORMAL-TEST"})
        self.assertEqual(self.client.get(f"/api/v1/recommendations/{ordinary.pk}/", **headers).status_code, 200)
        for action in ("", "?preview=v55-size", "?preview=kite-exits"):
            self.assertEqual(self.client.get(f"/api/v1/recommendations/{v55.pk}/" + action, **headers).status_code, 404)
        self.assertEqual(self.client.post(f"/api/v1/recommendations/{v55.pk}/execute/", {}, format="json", **headers).status_code, 404)

    def test_organization_payment_register_does_not_render_other_tenant(self):
        from django.test import Client
        from django.urls import reverse

        first = self.register().objects.create(membership=self.member, tier="SILVER", amount="500.00")
        other = OrganizationMembership.objects.create(user=self.user, organization=self.other, role=self.role)
        foreign = self.register().objects.create(membership=other, tier="PLATINUM", amount="1500.00")
        admin = get_user_model().objects.create_superuser(email="platform@example.test", password="fixture-pass", is_verified=True)
        browser = Client()
        browser.force_login(admin)
        response = browser.get(reverse("org_portal:subscription_list", kwargs={"organization_slug": self.org.slug}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Subscription Payment Register")
        self.assertContains(response, "/o/alpha/subscriptions/#payment-register")
        self.assertContains(response, str(first.reference))
        self.assertNotContains(response, str(foreign.reference))
        self.assertNotContains(response, self.user.email)
