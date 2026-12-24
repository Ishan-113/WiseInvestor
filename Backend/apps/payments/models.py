"""Payment and PaymentWebhookEvent models."""
import uuid

from django.conf import settings
from django.db import models


class Payment(models.Model):
    class Status(models.TextChoices):
        CREATED = "CREATED", "Created"
        PENDING = "PENDING", "Pending"
        CAPTURED = "CAPTURED", "Captured"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    subscription = models.ForeignKey(
        "subscriptions.UserSubscription",
        on_delete=models.PROTECT,
        related_name="payments",
    )
    payment_gateway = models.CharField(max_length=40, default="MOCK_PAY")
    gateway_order_id = models.CharField(max_length=120, unique=True)
    gateway_payment_id = models.CharField(max_length=120, blank=True, default="")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=8, default="INR")
    payment_status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.CREATED
    )
    payment_date = models.DateTimeField(null=True, blank=True)
    transaction_reference = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payments"
        ordering = ["-created_at"]


class PaymentWebhookEvent(models.Model):
    class ProcessingStatus(models.TextChoices):
        RECEIVED = "RECEIVED", "Received"
        PROCESSED = "PROCESSED", "Processed"
        FAILED = "FAILED", "Failed"
        IGNORED = "IGNORED", "Ignored"

    id = models.BigAutoField(primary_key=True)
    gateway = models.CharField(max_length=40)
    event_id = models.CharField(max_length=128)
    event_type = models.CharField(max_length=80)
    payload = models.JSONField(default=dict)
    received_at = models.DateTimeField(auto_now_add=True)
    processing_status = models.CharField(
        max_length=20,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.RECEIVED,
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True, default="")

    class Meta:
        db_table = "payment_webhook_events"
        ordering = ["-received_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["gateway", "event_id"],
                name="uq_payment_webhook_gw_event",
            )
        ]


class SubscriptionPaymentRegister(models.Model):
    """Immutable demo checkout history, anchored to one tenant membership.

    No real money, payment credentials, or Provider Payment record is involved.
    """

    class Status(models.TextChoices):
        DEMO_COMPLETED = "DEMO_COMPLETED", "Demo completed (no charge)"

    membership = models.ForeignKey(
        "organizations.OrganizationMembership",
        on_delete=models.CASCADE,
        related_name="subscription_payment_register",
    )
    tier = models.CharField(
        max_length=12, choices=[("SILVER", "Silver"), ("GOLD", "Gold"), ("PLATINUM", "Platinum")],
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=8, default="INR")
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DEMO_COMPLETED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "subscription_payment_register"
        verbose_name = "Subscription payment register"
        verbose_name_plural = "Subscription Payment Register"
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["membership", "tier"], name="uq_signup_demo_membership_tier"),
        ]

    def __str__(self):
        return f"Demo {self.reference} ({self.tier})"
