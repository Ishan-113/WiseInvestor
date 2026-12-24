"""DRF API views for subscription plans and subscription checkout."""
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.accounts.services import resolve_auth_organization
from apps.organizations.ip_allocation import reserve_static_ip, clear_static_ip_request
from apps.organizations.models import OrganizationMembership, OrganizationEgressAssignment
from apps.subscriptions import services
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from apps.subscriptions.serializers import (
    SignupPlanSerializer,
    SubscribeSerializer,
    SubscriptionPlanSerializer,
    UserSubscriptionSerializer,
)
from common.exceptions import ConflictError, NotFoundError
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


class SignupPlanView(APIView):
    """Record the signup-tier selection without invoking payment or entitlements."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Subscriptions"], request=SignupPlanSerializer)
    @transaction.atomic
    def post(self, request):
        serializer = SignupPlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        org = resolve_auth_organization(
            request=request, organization_slug=data["organization_slug"], required=True,
        )
        membership = OrganizationMembership.objects.select_for_update().filter(
            user=request.user, organization=org, is_active=True,
        ).first()
        if membership is None:
            raise NotFoundError(message="Membership not found.", code="MEMBERSHIP_NOT_FOUND")
        tier = data["tier"]
        from apps.recommendations.preferences import pending, broker_required
        from apps.recommendations.strategy_models import StrategyPreference
        if membership.signup_plan == tier:
            return success_response(data={"tier": tier, "strategy_onboarding_required": pending(membership), "strategy_broker_required": broker_required(membership)})
        if membership.signup_plan not in (OrganizationMembership.SignupPlan.PENDING, OrganizationMembership.SignupPlan.FREE):
            raise ConflictError(
                message="There is no pending signup plan choice for this organization.",
                code="SIGNUP_PLAN_NOT_PENDING",
            )
        if tier == OrganizationMembership.SignupPlan.FREE and OrganizationEgressAssignment.objects.filter(
            membership=membership, released_at__isnull=True,
        ).exists():
            raise ConflictError(
                message="An IP is already reserved for this membership. Ask your organization to release it before choosing Free.",
                code="STATIC_IP_ALREADY_ASSIGNED",
            )
        first_choice = membership.signup_plan == OrganizationMembership.SignupPlan.PENDING
        membership.signup_plan = tier
        membership.save(update_fields=["signup_plan", "updated_at"])
        if tier == OrganizationMembership.SignupPlan.FREE:
            clear_static_ip_request(membership.pk)
        else:
            reserve_static_ip(membership.pk)
        if first_choice:
            StrategyPreference.objects.get_or_create(membership=membership, defaults={"codes": [], "completed": False})
        return success_response(data={"tier": tier, "strategy_onboarding_required": pending(membership), "strategy_broker_required": broker_required(membership)}, message="Signup plan selected.")
