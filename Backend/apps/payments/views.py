"""DRF API view for payment gateway webhook callbacks."""
import json

from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.payments.services import process_payment_webhook
from common.exceptions import ValidationError
from common.utilities import success_response


class PaymentWebhookView(APIView):
    """Idempotent payment gateway callback endpoint."""

    permission_classes = [AllowAny]

    @extend_schema(tags=["Payments"], summary="Handle payment gateway webhook callback")
    def post(self, request):
        raw_body = request.body
        try:
            payload = json.loads(raw_body.decode("utf-8")) if raw_body else request.data
        except Exception as exc:
            raise ValidationError("Invalid JSON webhook body.") from exc

        if not isinstance(payload, dict):
            raise ValidationError("Webhook body must be a JSON object.")
        gateway = request.headers.get("X-Payment-Gateway") or payload.get(
            "gateway", "MOCK_PAY"
        )
        if not isinstance(gateway, str):
            raise ValidationError("Payment gateway must be a string.")
        signature = request.headers.get("X-Webhook-Signature", "")

        event, duplicate = process_payment_webhook(
            gateway_code=gateway,
            raw_body=raw_body,
            signature=signature,
            payload=payload,
        )
        return success_response(
            data={
                "event_id": event.event_id,
                "processing_status": event.processing_status,
                "duplicate": duplicate,
            },
            message="Webhook already processed (idempotent)."
            if duplicate
            else "Webhook processed successfully.",
        )


class RazorpayWebhookView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from apps.payments.signup_checkout import checkout_mode, apply_webhook
        apply_webhook(request.body, request.headers.get("X-Razorpay-Signature", ""), checkout_mode(request))
        return success_response(data={"received": True})
