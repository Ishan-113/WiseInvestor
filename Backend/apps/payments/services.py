"""Idempotent payment webhook verification & subscription activation service."""
from datetime import datetime, timedelta, timezone

from django.db import IntegrityError, transaction

from apps.payments.models import Payment, PaymentWebhookEvent
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from common.exceptions import AuthenticationFailedError, ValidationError
from integrations.payments.base import PaymentGatewayFactory

_CYCLE_DAYS = {
    SubscriptionPlan.BillingCycle.MONTHLY: 30,
    SubscriptionPlan.BillingCycle.QUARTERLY: 90,
    SubscriptionPlan.BillingCycle.ANNUAL: 365,
    SubscriptionPlan.BillingCycle.LIFETIME: 36500,
}


def process_payment_webhook(
    *,
    gateway_code: str,
    raw_body: bytes,
    signature: str,
    payload: dict,
) -> tuple[PaymentWebhookEvent, bool]:
    """
    Verify webhook HMAC signature, enforce `(gateway, event_id)` idempotency,
    update Payment status, and activate UserSubscription atomically.
    Returns `(webhook_event, already_processed)`.
    """
    adapter = PaymentGatewayFactory.get_adapter(gateway_code)
    if not adapter.verify_webhook_signature(raw_body, signature):
        raise AuthenticationFailedError(
            message="Invalid payment webhook signature.",
            code="INVALID_WEBHOOK_SIGNATURE",
        )

    event_id = str(payload.get("event_id") or "").strip()
    event_type = str(payload.get("event_type") or "").strip()
    gateway_order_id = str(payload.get("gateway_order_id") or "").strip()
    gateway_payment_id = str(payload.get("gateway_payment_id") or "").strip()

    if not event_id or not event_type or not gateway_order_id:
        raise ValidationError(
            message="Webhook payload must include event_id, event_type, and gateway_order_id.",
            code="INVALID_WEBHOOK_PAYLOAD",
        )

    existing = PaymentWebhookEvent.objects.filter(
        gateway=adapter.gateway_code, event_id=event_id
    ).first()
    if existing is not None:
        return existing, True

    now = datetime.now(timezone.utc)
    try:
        with transaction.atomic():
            event = PaymentWebhookEvent.objects.create(
                gateway=adapter.gateway_code,
                event_id=event_id,
                event_type=event_type,
                payload=payload,
                processing_status=PaymentWebhookEvent.ProcessingStatus.RECEIVED,
            )

            payment = (
                Payment.objects.select_for_update()
                .select_related("subscription__subscription_plan")
                .filter(gateway_order_id=gateway_order_id, payment_gateway=adapter.gateway_code)
                .first()
            )
            if payment is None:
                event.processing_status = PaymentWebhookEvent.ProcessingStatus.IGNORED
                event.error_message = f"Payment not found for order {gateway_order_id}"
                event.processed_at = now
                event.save()
                return event, False

            if payment.payment_status in (Payment.Status.CAPTURED, Payment.Status.REFUNDED):
                event.processing_status = PaymentWebhookEvent.ProcessingStatus.IGNORED
            elif event_type in ("payment.captured", "payment.succeeded"):
                payment.payment_status = Payment.Status.CAPTURED
                payment.gateway_payment_id = gateway_payment_id
                payment.payment_date = now
                payment.save()

                sub = payment.subscription
                duration = timedelta(
                    days=_CYCLE_DAYS.get(sub.subscription_plan.billing_cycle, 30)
                )
                sub.start_date = now
                sub.end_date = now + duration
                sub.status = UserSubscription.Status.ACTIVE
                sub.save()
            elif event_type == "payment.failed":
                payment.payment_status = Payment.Status.FAILED
                payment.gateway_payment_id = gateway_payment_id
                payment.save()

            if event.processing_status == PaymentWebhookEvent.ProcessingStatus.RECEIVED:
                event.processing_status = PaymentWebhookEvent.ProcessingStatus.PROCESSED
            event.processed_at = now
            event.save()
            return event, False
    except IntegrityError:
        existing = PaymentWebhookEvent.objects.get(
            gateway=adapter.gateway_code, event_id=event_id
        )
        return existing, True
