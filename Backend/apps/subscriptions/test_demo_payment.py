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
    skip_url = "/api/v1/subscriptions/signup-plan/skip-broker/"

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

    def test_demo_confirmation_creates_fixed_price_and_reserves_ip_once(self):
        first, second = self.pay(amount="0.01", currency="USD"), self.pay()
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(second.status_code, 200, second.data)
        record = self.register().objects.get(membership=self.member)
        self.assertEqual(record.tier, "GOLD")
        self.assertEqual(str(record.amount), "1000.00")
        self.assertEqual(record.currency, "INR")
        self.assertEqual(record.status, "DEMO_COMPLETED")
        self.assertEqual(first.data["data"]["reference"], second.data["data"]["reference"])
        self.assertEqual(self.register().objects.count(), 1)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "GOLD")
        self.assertEqual(OrganizationEgressAssignment.objects.filter(membership=self.member, endpoint=self.ip).count(), 1)

    def test_paid_skip_survives_a_fresh_login_and_does_not_unlock_orders(self):
        from unittest.mock import patch
        from django.urls import reverse
        from apps.accounts.services import issue_tokens_for_user
        from apps.brokers.models import Broker, UserBrokerAccount
        from apps.executions.models import TradeExecution
        from apps.instruments.models import Exchange
        from apps.recommendations.models import Recommendation

        def skip(slug):
            return self.client.post(self.skip_url, {"organization_slug": slug}, format="json")

        self.assertEqual(skip(self.org.slug).status_code, 409)
        self.assertEqual(self.pay().status_code, 200)
        self.assertEqual(skip(self.other.slug).status_code, 404)
        self.assertTrue(skip(self.org.slug).data["data"]["broker_onboarding_skipped"])
        self.assertEqual(skip(self.org.slug).status_code, 200)

        self.client.force_authenticate(user=None)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_tokens_for_user(self.user)['access']}")
        profile = self.client.get(reverse("accounts:me")).data["data"]
        [membership] = profile["organizations"]
        self.assertTrue(membership["broker_onboarding_skipped"])
        self.assertTrue(membership["strategy_onboarding_required"])
        self.assertTrue(membership["strategy_broker_required"])
        self.assertFalse(membership["signup_plan_required"])

        broker = Broker.objects.get(organization=None, broker_code="MOCK")
        account = UserBrokerAccount.objects.create(
            organization=self.org, user=self.user, broker=broker,
            status=UserBrokerAccount.Status.CONNECTED, is_connected=True,
        )
        exchange, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "NSE"},
        )
        rec = Recommendation.objects.create(
            organization=self.org, exchange=exchange, created_by=self.user,
            recommendation_code="LOCAL-SKIPPED", title="Fixture", status=Recommendation.Status.PUBLISHED,
        )
        headers = {"HTTP_X_ORGANIZATION_ID": str(self.org.pk)}
        with patch("apps.executions.tasks.submit_execution_orders_task.delay") as dispatch:
            result = self.client.post(reverse("recommendations:recommendation-execute", args=[rec.pk]), {
                "execution_mode": "ASSISTED", "user_broker_account_id": account.pk,
            }, format="json", **headers)
        self.assertEqual(result.status_code, 403)
        self.assertEqual(result.data["error"]["code"], "BROKER_VERIFICATION_REQUIRED")
        self.assertFalse(TradeExecution.objects.exists())
        dispatch.assert_not_called()

        live_catalog_broker = Broker.objects.get(organization=None, broker_code="ZERODHA")
        live_catalog_broker.is_active = True
        live_catalog_broker.save(update_fields=["is_active"])
        verified = UserBrokerAccount(
            organization=self.org, user=self.user, broker=live_catalog_broker,
        )
        verified.mark_connected(access_token="fixture-token", refresh_token=None, expires_at=None)
        verified.save()
        profile = self.client.get(reverse("accounts:me")).data["data"]
        [membership] = profile["organizations"]
        self.assertTrue(membership["strategy_onboarding_required"])
        self.assertFalse(membership["strategy_broker_required"])
        self.assertEqual(self.register().objects.count(), 1)

    def test_upgrade_preserves_ip_and_previous_receipt_blocks_downgrade(self):
        self.assertEqual(self.pay("GOLD").status_code, 200)
        current = OrganizationEgressAssignment.objects.get(membership=self.member)
        direct = self.client.post(self.select_url, dict(organization_slug=self.org.slug, tier="PLATINUM"), format="json")
        self.assertEqual(direct.status_code, 409)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "GOLD")
        first, repeated = self.pay("PLATINUM"), self.pay("PLATINUM")
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(repeated.data["data"]["reference"], first.data["data"]["reference"])
        self.assertEqual(first.data["data"]["amount"], "1500.00")
        self.assertEqual(self.pay("SILVER").status_code, 409)
        self.assertEqual(self.pay("GOLD").status_code, 409)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PLATINUM")
        self.assertEqual(self.register().objects.filter(membership=self.member).count(), 2)
        self.assertEqual(OrganizationEgressAssignment.objects.get(membership=self.member).pk, current.pk)

    def test_free_selection_creates_no_payment_and_no_ip(self):
        response = self.client.post(self.select_url, dict(organization_slug=self.org.slug, tier="FREE"), format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "FREE")
        self.assertFalse(OrganizationEgressAssignment.objects.exists())
        self.assertFalse(self.register().objects.exists())
        self.assertFalse(response.data["data"]["strategy_onboarding_required"])
        self.assertEqual(self.client.get("/api/v1/recommendations/strategy-preferences/", HTTP_X_ORGANIZATION_ID=str(self.org.pk)).status_code, 403)
        upgraded = self.pay()
        self.assertTrue(upgraded.data["data"]["strategy_onboarding_required"])
        self.assertTrue(upgraded.data["data"]["strategy_broker_required"])

    @override_settings(DEBUG=False)
    def test_demo_payment_disabled_outside_dev(self):
        response = self.pay()
        self.assertEqual(response.status_code, 403, response.data)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")

    def test_confirmation_rejects_cross_tenant(self):
        response = self.client.post(self.pay_url, dict(organization_slug=self.other.slug, tier="GOLD", confirmed=True), format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(response.status_code, 404, response.data)
        self.assertFalse(self.register().objects.exists())

    def test_history_is_scoped_to_the_current_member(self):
        self.assertEqual(self.pay().status_code, 200)
        other_member = OrganizationMembership.objects.create(user=self.user, organization=self.other, role=self.role, signup_plan="GOLD")
        self.register().objects.create(membership=other_member, tier="GOLD", amount="1000.00")
        url = "/api/v1/subscriptions/signup-plan/payments/"
        response = self.client.get(url, {"organization_slug": self.org.slug})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["data"]), 1)
        self.assertEqual(response.data["data"][0]["reference"], str(self.register().objects.get(membership=self.member).reference))

    def test_confirmation_is_required(self):
        response = self.client.post(self.pay_url, dict(organization_slug=self.org.slug, tier="GOLD", confirmed=False), format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(response.status_code, 400, response.data)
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
