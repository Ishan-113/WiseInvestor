"""SubscriptionPlan and UserSubscription models."""
from django.conf import settings
from django.db import models


class SubscriptionPlan(models.Model):
    class BillingCycle(models.TextChoices):
        MONTHLY = "MONTHLY", "Monthly"
        QUARTERLY = "QUARTERLY", "Quarterly"
        ANNUAL = "ANNUAL", "Annual"
        LIFETIME = "LIFETIME", "Lifetime"

    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="subscription_plans",
    )
    plan_name = models.CharField(max_length=120)
    plan_code = models.CharField(max_length=50, unique=True)
    billing_cycle = models.CharField(
        max_length=20, choices=BillingCycle.choices, default=BillingCycle.MONTHLY
    )
    price = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=8, default="INR")
    recommendation_access = models.BooleanField(default=True)
    research_access = models.BooleanField(default=True)
    alerts_access = models.BooleanField(default=True)
    max_broker_accounts = models.PositiveIntegerField(default=3)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "subscription_plans"
        ordering = ["price"]

    def __str__(self) -> str:
        return f"{self.plan_name} ({self.plan_code})"


class UserSubscription(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Payment"
        ACTIVE = "ACTIVE", "Active"
        EXPIRED = "EXPIRED", "Expired"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    subscription_plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="user_subscriptions",
    )
    start_date = models.DateTimeField()
    end_date = models.DateTimeField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    auto_renew = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_subscriptions"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user", "status", "end_date"],
                name="idx_usub_user_status_end",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user.email} -> {self.subscription_plan.plan_code} ({self.status})"
