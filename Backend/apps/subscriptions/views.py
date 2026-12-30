"""DRF API views for subscription plans and subscription checkout."""
from django.db import transaction
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.accounts.services import resolve_auth_organization
from apps.organizations.context import resolve_organization_scope
from apps.organizations.ip_allocation import clear_static_ip_request
from apps.organizations.models import OrganizationMembership, OrganizationEgressAssignment
from apps.payments import manual_qr
from apps.payments.models import SubscriptionPaymentRegister
from apps.payments.signup_checkout import PRICES, checkout_mode, start_checkout, reconcile_checkout, OPEN
from apps.subscriptions import services
from apps.subscriptions.models import UserSubscription
from apps.subscriptions.serializers import (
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
        "status": manual_qr.display_status(record) if record.gateway == manual_qr.MODE else record.status,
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
    """Retired endpoint. A client cannot activate paid access with a demo."""
    permission_classes = [IsVerifiedUser]

    def post(self, request):
        raise PermissionDeniedError(
            message="Payment setup pending. Your organization must configure its approved payment instructions.",
            code="PAYMENT_SETUP_PENDING",
        )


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
        mode = manual_qr.MODE if manual_qr.configured(membership.organization) else checkout_mode(request)
        if mode == "DEMO":
            mode = "DISABLED"
        data = {"mode": mode, "payment_setup_pending": mode == "DISABLED", "current_tier": membership.signup_plan,
                "prices": {key: str(value) for key, value in PRICES.items()}, **_onboarding_state(membership)}
        if manual_qr.configured(membership.organization):
            receipts = membership.subscription_payment_register.filter(
                gateway=manual_qr.MODE, manual_qr__customer=request.user,
                manual_qr__configuration__organization=membership.organization)
            row = (receipts.filter(status="LATE_REVIEW").first() or receipts.filter(status__in=(*OPEN, "LATE_REVIEW")).first()
                   or receipts.filter(tier=tier).exclude(status="EXPIRED").first())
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
        if manual_qr.configured(member.organization):
            from apps.payments.manual_qr_views import start_manual_checkout
            result = start_manual_checkout(member, data["tier"])
            return success_response(data={**result, "mode": manual_qr.MODE}, status_code=status.HTTP_200_OK)
        mode = checkout_mode(request)
        if mode == "DEMO":
            mode = "DISABLED"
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
        if mode == "DISABLED":
            raise ConflictError(
                message="Payment setup pending. Your organization must configure its approved payment instructions.",
                code="PAYMENT_SETUP_PENDING",
            )
        row = start_checkout(member, data["tier"], mode)
        response = success_response(data={**_receipt(row), "checkout_url": row.checkout_url, "mode": mode})
        response["Cache-Control"] = "private, no-store"
        return response
