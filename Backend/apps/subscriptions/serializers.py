"""Serializers for subscription plans and user subscriptions."""
from rest_framework import serializers

from apps.organizations.models import OrganizationMembership
from apps.subscriptions.models import SubscriptionPlan, UserSubscription


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )

    class Meta:
        model = SubscriptionPlan
        fields = [
            "id",
            "organization_id",
            "organization_code",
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


class SignupMembershipSerializer(serializers.Serializer):
    organization_slug = serializers.SlugField(max_length=80)


class SignupPlanSerializer(SignupMembershipSerializer):
    tier = serializers.ChoiceField(choices=[
        OrganizationMembership.SignupPlan.FREE,
        OrganizationMembership.SignupPlan.SILVER,
        OrganizationMembership.SignupPlan.GOLD,
        OrganizationMembership.SignupPlan.PLATINUM,
    ])


class DemoSignupPaymentSerializer(SignupPlanSerializer):
    tier = serializers.ChoiceField(choices=["SILVER", "GOLD", "PLATINUM"])
    confirmed = serializers.BooleanField(required=True)

    def validate_confirmed(self, value):
        if value is not True:
            raise serializers.ValidationError("Confirm the demo payment before continuing.")
        return value
