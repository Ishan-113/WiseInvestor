"""Subscriptions app configuration and default plans seeding."""
from decimal import Decimal

from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed_default_plans(sender, **kwargs):
    from django.db import connection
    from apps.subscriptions.models import SubscriptionPlan

    if SubscriptionPlan._meta.db_table not in connection.introspection.table_names():
        return

    plans = [
        {
            "plan_name": "Free Starter",
            "plan_code": "FREE",
            "billing_cycle": SubscriptionPlan.BillingCycle.LIFETIME,
            "price": Decimal("0.00"),
            "currency": "INR",
            "recommendation_access": False,
            "research_access": False,
            "alerts_access": True,
            "max_broker_accounts": 9999,
            "is_active": True,
        },
        {
            "plan_name": "Pro Monthly",
            "plan_code": "PRO_MONTHLY",
            "billing_cycle": SubscriptionPlan.BillingCycle.MONTHLY,
            "price": Decimal("1499.00"),
            "currency": "INR",
            "recommendation_access": True,
            "research_access": True,
            "alerts_access": True,
            "max_broker_accounts": 5,
            "is_active": True,
        },
        {
            "plan_name": "Pro Annual",
            "plan_code": "PRO_ANNUAL",
            "billing_cycle": SubscriptionPlan.BillingCycle.ANNUAL,
            "price": Decimal("14999.00"),
            "currency": "INR",
            "recommendation_access": True,
            "research_access": True,
            "alerts_access": True,
            "max_broker_accounts": 10,
            "is_active": True,
        },
    ]
    for item in plans:
        SubscriptionPlan.objects.get_or_create(
            plan_code=item["plan_code"], defaults=item
        )


class SubscriptionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.subscriptions"
    verbose_name = "Subscriptions & Entitlements"

    def ready(self) -> None:
        post_migrate.connect(_seed_default_plans, sender=self)
