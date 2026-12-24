"""DRF API views for subscription plans and subscription checkout."""
from decimal import Decimal
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.accounts.services import resolve_auth_organization
from apps.organizations.ip_allocation import reserve_static_ip, clear_static_ip_request
from apps.organizations.models import OrganizationMembership, OrganizationEgressAssignment
from apps.payments.models import SubscriptionPaymentRegister
from apps.subscriptions import services
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from apps.subscriptions.serializers import (
    DemoSignupPaymentSerializer,
    SignupPlanSerializer,
    SubscribeSerializer,
    SubscriptionPlanSerializer,
    UserSubscriptionSerializer,
)
from common.exceptions import ConflictError, NotFoundError, PermissionDeniedError
from common.permissions import IsVerifiedUser
from common.utilities import success_response


class SubscriptionPlanListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Subscriptions"],
        summary="List active subscription plans",
        responses={200: SubscriptionPlanSerializer(many=True)},
    )
    def get(self, request):
        plans = SubscriptionPlan.objects.filter(is_active=True)
        return success_response(data=SubscriptionPlanSerializer(plans, many=True).data)


class MySubscriptionsView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Subscriptions"],
        summary="List authenticated user's subscriptions",
        responses={200: UserSubscriptionSerializer(many=True)},
    )
    def get(self, request):
        subs = UserSubscription.objects.filter(user=request.user).select_related(
            "subscription_plan"
        )
        return success_response(data=UserSubscriptionSerializer(subs, many=True).data)


class SubscribeView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Subscriptions"],
        summary="Create subscription checkout order",
        request=SubscribeSerializer,
    )
    def post(self, request):
        serializer = SubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        res = services.create_subscription_checkout(
            user=request.user,
            plan_code=data["plan_code"],
            gateway_code=data.get("gateway", "MOCK_PAY"),
        )
        return success_response(
            data={
                "subscription": UserSubscriptionSerializer(res["subscription"]).data,
                "checkout": res["checkout"],
            },
            message="Subscription checkout initiated."
            if res["checkout"]
            else "Subscription activated.",
            status_code=status.HTTP_201_CREATED,
        )


_DEMO_PRICES = {
    "SILVER": Decimal("500.00"),
    "GOLD": Decimal("1000.00"),
    "PLATINUM": Decimal("1500.00"),
}


def _signup_membership(request, slug, *, lock=False):
    org = resolve_auth_organization(request=request, organization_slug=slug, required=True)
    memberships = OrganizationMembership.objects
    if lock:
        memberships = memberships.select_for_update()
    membership = memberships.filter(user=request.user, organization=org, is_active=True).first()
    if membership is None:
        raise NotFoundError(message="Membership not found.", code="MEMBERSHIP_NOT_FOUND")
    if membership.role.role_name not in ("USER", "ORG_MEMBER"):
        raise PermissionDeniedError(message="Investor membership required.")
    return membership


def _require_pending_plan(membership):
    if membership.signup_plan not in (OrganizationMembership.SignupPlan.PENDING, OrganizationMembership.SignupPlan.FREE):
        raise ConflictError(
            message="There is no pending signup plan choice for this organization.",
            code="SIGNUP_PLAN_NOT_PENDING",
        )


def _onboarding_state(membership):
    from apps.recommendations.preferences import pending, broker_required
    return {"strategy_onboarding_required": pending(membership), "strategy_broker_required": broker_required(membership)}


def _receipt(record):
    return {
        "tier": record.tier,
        "amount": str(record.amount),
        "currency": record.currency,
        "status": record.status,
        "reference": str(record.reference),
        "created_at": record.created_at.isoformat(),
        "demo": True,
    }


class SignupPlanView(APIView):
    """Free is the default choice. Paid tiers require separate checkout."""
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Subscriptions"], request=SignupPlanSerializer)
    @transaction.atomic
    def post(self, request):
        serializer = SignupPlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        membership = _signup_membership(request, data["organization_slug"], lock=True)
        tier = data["tier"]
        if membership.signup_plan == tier:
            return success_response(data={"tier": tier, **_onboarding_state(membership)})
        _require_pending_plan(membership)
        if tier != OrganizationMembership.SignupPlan.FREE:
            raise ConflictError(
                message="Complete checkout before activating this tier. Demo checkout is available only in local development.",
                code="PAYMENT_REQUIRED",
            )
        if OrganizationEgressAssignment.objects.filter(membership=membership, released_at__isnull=True).exists():
            raise ConflictError(
                message="An IP is already reserved for this membership. Ask your organization to release it before choosing Free.",
                code="STATIC_IP_ALREADY_ASSIGNED",
            )
        membership.signup_plan = tier
        membership.save(update_fields=["signup_plan", "updated_at"])
        clear_static_ip_request(membership.pk)
        return success_response(data={"tier": tier, **_onboarding_state(membership)}, message="Free plan selected.")


class DemoSignupPaymentView(APIView):
    """Local-only, explicit simulated payment; no real payment adapter or charge."""
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Subscriptions"], request=DemoSignupPaymentSerializer)
    @transaction.atomic
    def post(self, request):
        mode = getattr(settings, "SETTINGS_MODULE", "")
        host = urlsplit("//" + request.get_host()).hostname
        allowed_hosts = {"127.0.0.1", "localhost", "::1"} | ({"testserver"} if mode == "config.settings.test" else set())
        if not (settings.DEBUG and mode in ("config.settings.dev", "config.settings.test") and host in allowed_hosts):
            raise PermissionDeniedError(
                message="Demo checkout is available only in local development; no real payment was collected.",
                code="DEMO_CHECKOUT_DISABLED",
            )
        serializer = DemoSignupPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        membership = _signup_membership(request, data["organization_slug"], lock=True)
        tier = data["tier"]
        if membership.signup_plan == tier:
            # Repeated confirmation returns the original receipt; a legacy paid
            # selection is not retrospectively made into a demo transaction.
            record = SubscriptionPaymentRegister.objects.filter(membership=membership, tier=tier).first()
            if record is None:
                raise ConflictError(message="This membership already has the selected plan.", code="SIGNUP_PLAN_NOT_PENDING")
            return success_response(data={**_receipt(record), **_onboarding_state(membership)})
        ranks = {"PENDING": 0, "": 0, "FREE": 1, "SILVER": 2, "GOLD": 3, "PLATINUM": 4}
        if ranks[tier] <= ranks.get(membership.signup_plan, 0):
            raise ConflictError(
                message="Choose a higher tier to upgrade your membership.",
                code="SUBSCRIPTION_DOWNGRADE_NOT_SUPPORTED",
            )
        first_paid = membership.signup_plan in ("PENDING", "FREE", "")
        record, _ = SubscriptionPaymentRegister.objects.get_or_create(
            membership=membership, tier=tier,
            defaults={"amount": _DEMO_PRICES[tier], "currency": "INR"},
        )
        membership.signup_plan = tier
        membership.save(update_fields=["signup_plan", "updated_at"])
        reserve_static_ip(membership.pk)
        if first_paid:
            from apps.recommendations.strategy_models import StrategyPreference
            StrategyPreference.objects.get_or_create(membership=membership, defaults={"codes": [], "completed": False})
        return success_response(data={**_receipt(record), **_onboarding_state(membership)}, message="Demo payment recorded. No money was charged.")


class MySignupPaymentsView(APIView):
    permission_classes = [IsVerifiedUser]

    def get(self, request):
        membership = _signup_membership(request, request.query_params.get("organization_slug"))
        records = SubscriptionPaymentRegister.objects.filter(membership=membership)
        response = success_response(data=[_receipt(record) for record in records])
        response["Cache-Control"] = "private, no-store"
        return response
