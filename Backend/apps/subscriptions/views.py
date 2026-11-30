"""DRF API views for subscription plans and subscription checkout."""
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.subscriptions import services
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from apps.subscriptions.serializers import (
    SubscribeSerializer,
    SubscriptionPlanSerializer,
    UserSubscriptionSerializer,
)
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
