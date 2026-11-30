"""Serializers for subscription plans and user subscriptions."""
from rest_framework import serializers

from apps.subscriptions.models import SubscriptionPlan, UserSubscription


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionPlan
        fields = [
            "id",
            "plan_name",
            "plan_code",
            "billing_cycle",
            "price",
            "currency",
            "recommendation_access",
            "research_access",
            "alerts_access",
            "max_broker_accounts",
            "is_active",
        ]


class UserSubscriptionSerializer(serializers.ModelSerializer):
    plan = SubscriptionPlanSerializer(source="subscription_plan", read_only=True)

    class Meta:
        model = UserSubscription
        fields = [
            "id",
            "plan",
            "start_date",
            "end_date",
            "status",
            "auto_renew",
            "created_at",
        ]


class SubscribeSerializer(serializers.Serializer):
    plan_code = serializers.CharField(max_length=50)
    gateway = serializers.CharField(max_length=32, default="MOCK_PAY", required=False)
