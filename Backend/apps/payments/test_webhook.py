import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.payments.models import Payment
from apps.subscriptions.models import SubscriptionPlan, UserSubscription


class PaymentWebhookTests(APITestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(email="payment@example.test")
        plan = SubscriptionPlan.objects.create(plan_code="WEBHOOK", price="500.00")
        self.subscription = UserSubscription.objects.create(
            user=user, subscription_plan=plan, start_date=timezone.now(),
            end_date=timezone.now(),
        )
        self.payment = Payment.objects.create(
            user=user, subscription=self.subscription, amount="500.00",
            gateway_order_id="order_fixture",
        )
        self.url = reverse("payments:payment-webhook")

    def deliver(self, payload):
        with patch(
            "integrations.payments.base.MockPaymentGatewayAdapter.verify_webhook_signature",
            return_value=True,
        ):
            return self.client.post(
                self.url, json.dumps(payload), content_type="application/json",
            )

    def test_rejects_non_object_body(self):
        self.assertEqual(self.deliver([]).status_code, 400)

    def test_rejects_non_string_gateway(self):
        self.assertEqual(self.deliver({"gateway": 5}).status_code, 400)

    def test_event_leaves_another_gateways_order_unchanged(self):
        self.payment.payment_gateway = "OTHER"
        self.payment.save(update_fields=["payment_gateway"])
        response = self.deliver({
            "event_id": "evt_other_gateway",
            "event_type": "payment.captured",
            "gateway_order_id": self.payment.gateway_order_id,
            "gateway_payment_id": "pay_fixture",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["processing_status"], "IGNORED")
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.payment_status, Payment.Status.CREATED)

    def test_captured_order_keeps_receipt_and_term_on_later_events(self):
        payload = {
            "event_id": "evt_first",
            "event_type": "payment.captured",
            "gateway_order_id": self.payment.gateway_order_id,
            "gateway_payment_id": "pay_captured",
        }
        self.assertEqual(self.deliver(payload).status_code, 200)
        self.subscription.refresh_from_db()
        original_term = (self.subscription.start_date, self.subscription.end_date)

        for event_id, kind in [("evt_second", "payment.succeeded"), ("evt_third", "payment.failed")]:
            self.assertEqual(self.deliver({
                **payload, "event_id": event_id, "event_type": kind,
                "gateway_payment_id": "pay_later",
            }).status_code, 200)
            self.payment.refresh_from_db()
            self.subscription.refresh_from_db()
            self.assertEqual(self.payment.payment_status, Payment.Status.CAPTURED)
            self.assertEqual(self.payment.gateway_payment_id, "pay_captured")
            self.assertEqual((self.subscription.start_date, self.subscription.end_date), original_term)
