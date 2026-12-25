"""Subscription entitlement checking and checkout initiation services."""
from datetime import datetime, timedelta, timezone

from django.db import transaction
from django.db.models import Q

from apps.payments.models import Payment
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from common.exceptions import NotFoundError, SubscriptionRequiredError
from common.permissions import ROLE_RESEARCH_ANALYST, is_platform_super_admin, user_has_any_role
from common.utilities import generate_reference_code
from integrations.payments.base import PaymentGatewayFactory

_CYCLE_DAYS = {
    SubscriptionPlan.BillingCycle.MONTHLY: 30,
    SubscriptionPlan.BillingCycle.QUARTERLY: 90,
    SubscriptionPlan.BillingCycle.ANNUAL: 365,
    SubscriptionPlan.BillingCycle.LIFETIME: 36500,
}


def user_has_entitlement(user, required_plan_code: str | None = None, *, organization_id=None) -> bool:
    """
    Return True if user holds an active, non-expired subscription granting
    premium recommendation access (or matches `required_plan_code`).
    """
    if is_platform_super_admin(user):
        return True
    if organization_id is None:
        if user_has_any_role(user, ROLE_RESEARCH_ANALYST):
            return True
    elif user.organization_memberships.filter(
        organization_id=organization_id, organization__is_active=True,
        is_active=True, role__role_name=ROLE_RESEARCH_ANALYST,
    ).exists():
        return True

    now = datetime.now(timezone.utc)
    qs = UserSubscription.objects.filter(
        user=user,
        status=UserSubscription.Status.ACTIVE,
        start_date__lte=now,
        end_date__gt=now,
        subscription_plan__recommendation_access=True,
    ).filter(
        Q(subscription_plan__organization_id=None)
        | Q(subscription_plan__organization_id=organization_id)
    )
    if required_plan_code:
        qs = qs.filter(subscription_plan__plan_code=required_plan_code)
    return qs.exists()


def ensure_user_entitlement(user, required_plan_code: str | None = None, *, organization_id=None) -> None:
    if not user_has_entitlement(user, required_plan_code=required_plan_code, organization_id=organization_id):
        raise SubscriptionRequiredError(
            message="An active subscription with required entitlement is needed (BR-011).",
            code="SUBSCRIPTION_REQUIRED",
        )


def create_subscription_checkout(
    *, user, plan_code: str, gateway_code: str = "MOCK_PAY", organization=None,
) -> dict:
    """
    Create a pending `UserSubscription`, a `Payment` record, and initiate a
    checkout order through the payment gateway adapter.
    """
    plan = SubscriptionPlan.objects.filter(
        Q(organization__isnull=True) | Q(organization=organization),
        plan_code__iexact=plan_code.strip(), is_active=True
    ).first()
    if plan is None:
        raise NotFoundError(
            message=f"Active subscription plan '{plan_code}' not found.",
            code="PLAN_NOT_FOUND",
        )

    now = datetime.now(timezone.utc)
    duration = timedelta(days=_CYCLE_DAYS.get(plan.billing_cycle, 30))

    if plan.price <= 0:
        with transaction.atomic():
            sub = UserSubscription.objects.create(
                user=user,
                subscription_plan=plan,
                start_date=now,
                end_date=now + duration,
                status=UserSubscription.Status.ACTIVE,
            )
        return {"subscription": sub, "payment": None, "checkout": None}

    gateway = PaymentGatewayFactory.get_adapter(gateway_code)
    receipt = generate_reference_code("SUB")
    gw_order = gateway.create_checkout_order(
        amount=plan.price,
        currency=plan.currency,
        receipt=receipt,
        notes={"user_id": user.id, "plan_code": plan.plan_code},
    )

    with transaction.atomic():
        sub = UserSubscription.objects.create(
            user=user,
            subscription_plan=plan,
            start_date=now,
            end_date=now + duration,
            status=UserSubscription.Status.PENDING,
        )
        payment = Payment.objects.create(
            user=user,
            subscription=sub,
            payment_gateway=gw_order.gateway,
            gateway_order_id=gw_order.gateway_order_id,
            amount=plan.price,
            currency=plan.currency,
            payment_status=Payment.Status.CREATED,
            transaction_reference=receipt,
        )

    return {"subscription": sub, "payment": payment, "checkout": gw_order.checkout_payload}
