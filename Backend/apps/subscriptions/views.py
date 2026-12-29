"""DRF API views for subscription plans and subscription checkout."""
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.accounts.services import resolve_auth_organization
from apps.organizations.context import resolve_organization_scope
from apps.organizations.ip_allocation import clear_static_ip_request
from apps.organizations.models import OrganizationMembership, OrganizationEgressAssignment
from apps.payments.models import SubscriptionPaymentRegister
from apps.payments.signup_checkout import PRICES, checkout_mode, start_checkout, activate_paid_member, reconcile_checkout, OPEN
from apps.subscriptions import services
from apps.subscriptions.models import UserSubscription
from apps.subscriptions.serializers import (
    DemoSignupPaymentSerializer,
    SignupPlanSerializer,
    SubscribeSerializer,
    SubscriptionPlanSerializer,
    UserSubscriptionSerializer,
)
from common import api_schema as schema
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
        org, _ = resolve_organization_scope(request)
        plans = services.scoped_subscription_plans(getattr(org, "pk", None)).filter(is_active=True)
        return success_response(data=SubscriptionPlanSerializer(plans, many=True).data)


class MySubscriptionsView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Subscriptions"],
        summary="List authenticated user's subscriptions",
        responses={200: UserSubscriptionSerializer(many=True)},
    )
    def get(self, request):
        org, _ = resolve_organization_scope(request)
        subs = UserSubscription.objects.filter(user=request.user,
            subscription_plan__in=services.scoped_subscription_plans(getattr(org, "pk", None)),
        ).select_related("subscription_plan")
        return success_response(data=UserSubscriptionSerializer(subs, many=True).data)


class SubscribeView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Subscriptions"],
        summary="Create subscription checkout order",
        request=SubscribeSerializer,
        responses={201: schema.success("SubscriptionCheckout",
            subscription=UserSubscriptionSerializer(),
            checkout=serializers.DictField(allow_null=True))},
    )
    def post(self, request):
        serializer = SubscribeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        org, _ = resolve_organization_scope(request)
        res = services.create_subscription_checkout(
            user=request.user,
            plan_code=data["plan_code"],
            gateway_code=data.get("gateway", "MOCK_PAY"),
            organization_id=getattr(org, "pk", None),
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


_DEMO_PRICES = PRICES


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
        "demo": record.gateway == "DEMO",
        "gateway": record.gateway,
        "paid_at": record.paid_at.isoformat() if record.paid_at else None,
    }


class SignupPlanView(APIView):
    """Free is the default choice. Paid tiers require separate checkout."""
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Subscriptions"], request=SignupPlanSerializer,
        responses={200: schema.success("SignupPlan",
            tier=serializers.CharField(),
            strategy_onboarding_required=serializers.BooleanField(),
            strategy_broker_required=serializers.BooleanField())},
    )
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
        if SubscriptionPaymentRegister.objects.filter(membership=membership, status__in=OPEN).exists():
            raise ConflictError("An earlier payment is awaiting verification.")
        if tier != OrganizationMembership.SignupPlan.FREE:
            raise ConflictError(
                message="Complete verified checkout before activating this tier.",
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

    @extend_schema(
        tags=["Subscriptions"], request=DemoSignupPaymentSerializer,
        responses={200: schema.success("DemoPayment",
            tier=serializers.CharField(),
            amount=serializers.CharField(),
            currency=serializers.CharField(),
            status=serializers.CharField(),
            reference=serializers.CharField(),
            created_at=serializers.DateTimeField(),
            demo=serializers.BooleanField(),
            gateway=serializers.CharField(),
            paid_at=serializers.CharField(allow_null=True),
            strategy_onboarding_required=serializers.BooleanField(),
            strategy_broker_required=serializers.BooleanField())},
    )
    @transaction.atomic
    def post(self, request):
        mode = getattr(settings, "SETTINGS_MODULE", "")
        host = urlsplit("//" + request.get_host()).hostname
        allowed_hosts = {"127.0.0.1", "localhost", "::1"} | ({"testserver"} if mode == "config.settings.test" else set())
        if checkout_mode(request) != "DEMO" or not (settings.DEBUG and mode in ("config.settings.dev", "config.settings.test") and host in allowed_hosts):
            raise PermissionDeniedError(
                message="Demo checkout is available only in local development; no real payment was collected.",
                code="DEMO_CHECKOUT_DISABLED",
            )
        serializer = DemoSignupPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        membership = _signup_membership(request, data["organization_slug"], lock=True)
        tier = data["tier"]
        if SubscriptionPaymentRegister.objects.filter(membership=membership, status__in=OPEN).exists():
            raise ConflictError("An earlier payment is awaiting verification.")
        if membership.signup_plan == tier:
            # Repeated confirmation returns the original receipt; a legacy paid
            # selection is not retrospectively made into a demo transaction.
            record = SubscriptionPaymentRegister.objects.filter(membership=membership, tier=tier, gateway="DEMO").first()
            if record is None:
                raise ConflictError(message="This membership already has the selected plan.", code="SIGNUP_PLAN_NOT_PENDING")
            return success_response(data={**_receipt(record), **_onboarding_state(membership)})
        ranks = {"PENDING": 0, "": 0, "FREE": 1, "SILVER": 2, "GOLD": 3, "PLATINUM": 4}
        if ranks[tier] <= ranks.get(membership.signup_plan, 0):
            raise ConflictError(
                message="Choose a higher tier to upgrade your membership.",
                code="SUBSCRIPTION_DOWNGRADE_NOT_SUPPORTED",
            )
        record, _ = SubscriptionPaymentRegister.objects.get_or_create(
            membership=membership, tier=tier, gateway="DEMO",
            defaults={"amount": _DEMO_PRICES[tier], "currency": "INR"},
        )
        activate_paid_member(membership, tier)
        return success_response(data={**_receipt(record), **_onboarding_state(membership)}, message="Demo payment recorded. No money was charged.")


class MySignupPaymentsView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        responses={200: schema.success("SignupPayments", inline_serializer(name="SignupReceipt", fields={
            "tier": serializers.CharField(),
            "amount": serializers.CharField(),
            "currency": serializers.CharField(),
            "status": serializers.CharField(),
            "reference": serializers.CharField(),
            "created_at": serializers.DateTimeField(),
            "demo": serializers.BooleanField(),
            "gateway": serializers.CharField(),
            "paid_at": serializers.CharField(allow_null=True),
        }, many=True))},
    )
    def get(self, request):
        membership = _signup_membership(request, request.query_params.get("organization_slug"))
        records = SubscriptionPaymentRegister.objects.filter(membership=membership)
        response = success_response(data=[_receipt(record) for record in records])
        response["Cache-Control"] = "private, no-store"
        return response


class CheckoutRequestSerializer(SignupPlanSerializer):
    tier = serializers.ChoiceField(choices=list(PRICES))
    check = serializers.BooleanField(required=False)


CHECKOUT = schema.success("SignupCheckout",
    mode=serializers.CharField(),
    current_tier=serializers.CharField(required=False),
    prices=serializers.DictField(required=False),
    checkout_url=serializers.CharField(required=False),
    tier=serializers.CharField(required=False),
    amount=serializers.CharField(required=False),
    currency=serializers.CharField(required=False),
    status=serializers.CharField(required=False),
    reference=serializers.CharField(required=False),
    created_at=serializers.DateTimeField(required=False),
    demo=serializers.BooleanField(required=False),
    gateway=serializers.CharField(required=False),
    paid_at=serializers.CharField(allow_null=True, required=False),
    strategy_onboarding_required=serializers.BooleanField(required=False),
    strategy_broker_required=serializers.BooleanField(required=False))


class SignupCheckoutView(APIView):
    """Authenticated checkout status and creation. Browser input never marks it paid."""
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        responses={200: CHECKOUT},
    )
    def get(self, request):
        membership = _signup_membership(request, request.query_params.get("organization_slug"))
        tier = request.query_params.get("tier")
        row = SubscriptionPaymentRegister.objects.filter(membership=membership, tier=tier).exclude(gateway="DEMO").first() if tier in PRICES else None
        data = {"mode": checkout_mode(request), "current_tier": membership.signup_plan,
                "prices": {key: str(value) for key, value in PRICES.items()}, **_onboarding_state(membership)}
        if row:
            data.update(_receipt(row))
            if row.status == SubscriptionPaymentRegister.Status.PENDING and row.gateway == data["mode"]:
                data["checkout_url"] = row.checkout_url
        response = success_response(data=data)
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(
        request=CheckoutRequestSerializer,
        responses={200: CHECKOUT},
    )
    def post(self, request):
        serializer = SignupPlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data["tier"] not in PRICES:
            raise ConflictError("Free does not require payment.")
        member = _signup_membership(request, data["organization_slug"])
        mode = checkout_mode(request)
        if request.data.get("check") is True:
            row = SubscriptionPaymentRegister.objects.filter(membership=member, tier=data["tier"], gateway=mode).first()
            if row and row.provider_link_id and row.status in OPEN:
                reconcile_checkout(row, row.provider_link_id)
            # Return exactly the same membership-verified status as the read endpoint.
            member.refresh_from_db()
            result = {"mode": mode, "current_tier": member.signup_plan, **_onboarding_state(member)}
            if row:
                row.refresh_from_db()
                result.update(_receipt(row))
                if row.status == SubscriptionPaymentRegister.Status.PENDING:
                    result["checkout_url"] = row.checkout_url
            response = success_response(data=result)
            response["Cache-Control"] = "private, no-store"
            return response
        row = start_checkout(member, data["tier"], mode)
        response = success_response(data={**_receipt(row), "checkout_url": row.checkout_url, "mode": mode})
        response["Cache-Control"] = "private, no-store"
        return response
