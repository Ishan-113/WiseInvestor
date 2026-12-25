import hashlib
import hmac
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Role
from apps.organizations.models import Organization, OrganizationMembership, OrganizationEgressAssignment
from apps.payments.models import SubscriptionPaymentRegister

@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.test", PAYMENT_CHECKOUT_MODE="RAZORPAY_TEST", RAZORPAY_KEY_ID="rzp_test_fixture", RAZORPAY_KEY_SECRET="fixture", RAZORPAY_WEBHOOK_SECRET="fixture-signing-key", RAZORPAY_ACCOUNT_ID="acc_fixture")
class CheckoutTests(APITestCase):
    url = "/api/v1/subscriptions/signup-plan/checkout/"
    webhook = "/api/v1/payments/razorpay/webhook/"

    def setUp(self):
        org = Organization.objects.create(name="Alpha", slug="alpha", code="ALPHA")
        role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)
        user = get_user_model().objects.create_user(email="fixture@example.test", password="fixture-password", is_verified=True)
        self.member = OrganizationMembership.objects.create(user=user, organization=org, role=role, signup_plan="PENDING")
        self.client.force_authenticate(user)

    def start(self):
        return self.client.post(self.url, {"organization_slug":"alpha", "tier":"GOLD", "amount":1}, format="json")

    @override_settings(PAYMENT_CHECKOUT_MODE="DISABLED")
    def test_unconfigured_checkout_does_not_activate(self):
        self.assertEqual(self.start().status_code, 403)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")
        self.assertFalse(SubscriptionPaymentRegister.objects.exists())

    def test_checkout_requires_signed_exact_capture(self):
        with patch("integrations.payments.razorpay.requests.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.side_effect = lambda: {"id":"plink_fixture", "short_url":"https://rzp.io/i/fixture", "amount":100000, "currency":"INR", "reference_id":post.call_args.kwargs["json"]["reference_id"], "status":"created"}
            first = self.start()
            self.assertEqual(first.status_code, 200, first.data)
            self.assertEqual(self.start().status_code, 200)
            self.assertEqual(post.call_count, 1)
            self.assertEqual(post.call_args.kwargs["json"]["amount"], 100000)
        row = SubscriptionPaymentRegister.objects.get(membership=self.member)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")
        payload = {"account_id":"acc_fixture", "event":"payment_link.paid", "payload":{"payment_link":{"entity":{"id":"plink_fixture","reference_id":row.reference.hex,"status":"paid","amount":100000,"amount_paid":100000,"currency":"INR"}},"payment":{"entity":{"id":"pay_fixture","status":"captured","amount":100000,"currency":"INR"}}}}
        def deliver():
            raw = json.dumps(payload).encode()
            signature = hmac.new(b"fixture-signing-key", raw, hashlib.sha256).hexdigest()
            return self.client.post(self.webhook, raw, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=signature)
        self.assertEqual(self.client.post(self.webhook, json.dumps(payload), content_type="application/json").status_code, 401)
        payment_entity = payload["payload"]["payment"]
        payload["payload"]["payment"] = ["invalid-envelope"]
        self.assertEqual(deliver().status_code, 400)
        payload["payload"]["payment"] = payment_entity
        payload["payload"]["payment"]["entity"]["amount"] = 1
        self.assertEqual(deliver().status_code, 400)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")
        payload["payload"]["payment"]["entity"]["amount"] = 100000
        self.assertEqual(deliver().status_code, 200)
        self.assertEqual(deliver().status_code, 200)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "GOLD")
        self.assertEqual(SubscriptionPaymentRegister.objects.get(pk=row.pk).status, "CAPTURED")
        status = self.client.get(self.url, {"organization_slug":"alpha","tier":"GOLD"})
        self.assertEqual(status.data["data"]["status"], "CAPTURED")
        skipped = self.client.post(
            "/api/v1/subscriptions/signup-plan/skip-broker/", {"organization_slug": "alpha"}, format="json",
        )
        self.assertEqual(skipped.status_code, 200)
        self.assertTrue(skipped.data["data"]["broker_onboarding_skipped"])


    def test_demo_cannot_bypass_hosted_gateway(self):
        response = self.client.post("/api/v1/subscriptions/signup-plan/demo-payment/",
            {"organization_slug":"alpha", "tier":"GOLD", "confirmed":True}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(SubscriptionPaymentRegister.objects.exists())

    def test_cross_tenant_checkout_cannot_create_payment(self):
        Organization.objects.create(name="Beta", slug="beta", code="BETA")
        with patch("integrations.payments.razorpay.requests.post") as post:
            response = self.client.post(self.url, {"organization_slug":"beta", "tier":"GOLD"}, format="json")
        self.assertEqual(response.status_code, 404)
        post.assert_not_called()

    def test_uncertain_gateway_creation_cannot_issue_duplicate_link(self):
        import requests
        with patch("integrations.payments.razorpay.requests.post", side_effect=requests.Timeout) as post:
            self.assertEqual(self.start().status_code, 502)
            self.assertEqual(self.start().status_code, 409)
            self.assertEqual(post.call_count, 1)
        self.assertEqual(SubscriptionPaymentRegister.objects.get().status, "REVIEW_REQUIRED")
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")

    @override_settings(RAZORPAY_KEY_SECRET="")
    def test_missing_credentials_disables_gateway(self):
        self.assertEqual(self.start().status_code, 403)
        self.assertFalse(SubscriptionPaymentRegister.objects.exists())


    def test_superadmin_setup_does_not_reveal_secrets(self):
        from django.test import Client
        client = Client()
        self.assertEqual(client.get("/superadmin/payment-gateway/").status_code, 302)
        user = get_user_model().objects.create_superuser(email="owner@example.test", password="fixture-password", is_verified=True)
        client.force_login(user)
        response = client.get("/superadmin/payment-gateway/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "RAZORPAY_KEY_SECRET")
        self.assertNotContains(response, "fixture-signing-key")
        self.assertNotContains(response, "rzp_test_fixture")


    def test_authenticated_status_reconciles_missing_webhook_without_charging(self):
        row = SubscriptionPaymentRegister.objects.create(membership=self.member, tier="GOLD", amount="1000",
            gateway="RAZORPAY_TEST", status="PENDING", provider_link_id="plink_fixture", checkout_url="https://rzp.io/i/fixture")
        link = {"id":"plink_fixture","reference_id":row.reference.hex,"amount":100000,"amount_paid":100000,"currency":"INR","status":"paid",
                "order_id":"order_fixture","payments":[{"status":"captured","amount":100000,"payment_id":"pay_fixture"}]}
        capture = {"id":"pay_fixture","amount":100000,"currency":"INR","status":"captured","order_id":"order_fixture","amount_refunded":0}
        with patch("integrations.payments.razorpay.requests.get") as get, patch("integrations.payments.razorpay.requests.post") as post:
            get.return_value.status_code = 200
            get.return_value.json.side_effect = [link, capture]
            result = self.client.post(self.url, {"organization_slug":"alpha","tier":"GOLD","check":True}, format="json")
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(result.data["data"]["status"], "CAPTURED")
            post.assert_not_called()
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "GOLD")

    def test_acknowledges_unhandled_provider_event(self):
        raw = json.dumps({"account_id": "acc_fixture", "event": "payment.authorized"}).encode()
        signature = hmac.new(b"fixture-signing-key", raw, hashlib.sha256).hexdigest()
        response = self.client.post(
            self.webhook, raw, content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature,
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(SubscriptionPaymentRegister.objects.exists())

    def test_reconciliation_rejects_malformed_provider_fields_without_enabling_plan(self):
        row = SubscriptionPaymentRegister.objects.create(
            membership=self.member, tier="GOLD", amount="1000", gateway="RAZORPAY_TEST",
            status="PENDING", provider_link_id="plink_fixture",
        )
        link = {
            "id": row.provider_link_id, "reference_id": row.reference.hex,
            "amount": 100000, "currency": "INR",
        }
        for malformed in (
            {"status": "paid", "payments": ["invalid-entry"]},
            {"status": "created", "short_url": "https://rzp.io:invalid/fixture"},
        ):
            with self.subTest(provider_status=malformed["status"]), patch(
                "integrations.payments.razorpay.requests.get",
            ) as get, patch("integrations.payments.razorpay.requests.post") as post:
                get.return_value.status_code = 200
                get.return_value.json.return_value = {**link, **malformed}
                response = self.client.post(
                    self.url, {"organization_slug": "alpha", "tier": "GOLD", "check": True},
                    format="json",
                )
                self.assertEqual(response.status_code, 400)
                get.assert_called_once()
                post.assert_not_called()
            row.refresh_from_db()
            self.assertEqual(row.status, "PENDING")
            self.assertFalse(row.checkout_url)
            self.member.refresh_from_db()
            self.assertEqual(self.member.signup_plan, "PENDING")
