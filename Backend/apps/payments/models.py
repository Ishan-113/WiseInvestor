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
    """Tenant-scoped checkout attempts and receipts; demo and provider records are distinct."""

    class Status(models.TextChoices):
        DEMO_COMPLETED = "DEMO_COMPLETED", "Demo completed (no charge)"
        PENDING = "PENDING", "Awaiting payment"
        REVIEW_REQUIRED = "REVIEW_REQUIRED", "Gateway reconciliation required"
        LATE_REVIEW = "LATE_REVIEW", "Late proof awaiting reconciliation"
        CAPTURED = "CAPTURED", "Payment verified"
        CANCELLED = "CANCELLED", "Cancelled"
        EXPIRED = "EXPIRED", "Expired"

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
    gateway = models.CharField(max_length=24, default="DEMO")
    provider_link_id = models.CharField(max_length=120, unique=True, null=True, blank=True)
    provider_payment_id = models.CharField(max_length=120, unique=True, null=True, blank=True)
    checkout_url = models.URLField(max_length=500, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "subscription_payment_register"
        verbose_name = "Subscription payment register"
        verbose_name_plural = "Subscription Payment Register"
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["membership", "tier"], condition=models.Q(gateway="DEMO"), name="uq_signup_demo_membership_tier"),
            models.UniqueConstraint(fields=["membership"], condition=models.Q(status__in=["PENDING", "REVIEW_REQUIRED", "LATE_REVIEW"]), name="uq_member_open_checkout"),
        ]

    def __str__(self):
        return f"{self.gateway} {self.reference} ({self.tier})"


class MerchantQRConfiguration(models.Model):
    """Immutable approved payment instructions; previous versions remain attached to receipts."""

    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    payee = models.CharField(max_length=120)
    qr_image = models.BinaryField(editable=False)
    active = models.BooleanField(default=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    approved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization"], condition=models.Q(active=True), name="uq_org_active_merchant_qr")]


class ManualQRProof(models.Model):
    """Private proof bytes, never a public media file. Approval requires independent reconciliation."""

    checkout = models.OneToOneField(SubscriptionPaymentRegister, on_delete=models.PROTECT, related_name="manual_qr")
    configuration = models.ForeignKey(MerchantQRConfiguration, on_delete=models.PROTECT)
    utr = models.CharField(max_length=12, unique=True, null=True, blank=True)
    screenshot = models.BinaryField(editable=False, null=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reconciliation_reference = models.CharField(max_length=120, unique=True, null=True)
    screenshot_digest = models.CharField(max_length=64, unique=True, null=True, editable=False)
    resolution_reason = models.CharField(max_length=240, blank=True)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    late = models.BooleanField(default=False)
