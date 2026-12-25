"""Tenant billing lifecycle. Only a verified provider capture unlocks a paid tier."""
import hashlib
import json
from decimal import Decimal
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction, IntegrityError
from django.utils import timezone

from apps.organizations.models import OrganizationMembership
from apps.organizations.ip_allocation import reserve_static_ip
from apps.payments.models import PaymentWebhookEvent, SubscriptionPaymentRegister as Register
from common.exceptions import AuthenticationFailedError, ConflictError, PermissionDeniedError, ValidationError
from integrations.payments import razorpay

PRICES = {"SILVER": Decimal("500.00"), "GOLD": Decimal("1000.00"), "PLATINUM": Decimal("1500.00")}
RANK = {"PENDING": 0, "": 0, "FREE": 1, "SILVER": 2, "GOLD": 3, "PLATINUM": 4}
OPEN = (Register.Status.PENDING, Register.Status.REVIEW_REQUIRED)


def checkout_mode(request):
    mode = settings.PAYMENT_CHECKOUT_MODE
    local = settings.DEBUG and getattr(settings, "SETTINGS_MODULE", "") in ("config.settings.dev", "config.settings.test")
    host = urlsplit("//" + request.get_host()).hostname
    if mode == "DEMO" and local and host in ("127.0.0.1", "localhost", "::1", "testserver"):
        return mode
    return configured_provider_mode()


def configured_provider_mode():
    mode = settings.PAYMENT_CHECKOUT_MODE
    local = settings.DEBUG and getattr(settings, "SETTINGS_MODULE", "") in ("config.settings.dev", "config.settings.test")
    ready = all(getattr(settings, field, "") for field in (
        "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET", "RAZORPAY_ACCOUNT_ID"))
    if ready and mode == "RAZORPAY_TEST" and local and settings.RAZORPAY_KEY_ID.startswith("rzp_test_"):
        return mode
    if ready and mode == "RAZORPAY_LIVE" and not settings.DEBUG and settings.RAZORPAY_KEY_ID.startswith("rzp_live_"):
        return mode
    return "DISABLED"


def start_checkout(membership, tier, mode):
    if mode not in ("RAZORPAY_TEST", "RAZORPAY_LIVE"):
        raise PermissionDeniedError(message="Payment gateway is not configured.", code="CHECKOUT_DISABLED")
    try:
        with transaction.atomic():
            member = OrganizationMembership.objects.select_for_update().get(pk=membership.pk)
            if not member.is_active or not member.organization.is_active or not member.user.is_active or RANK[tier] <= RANK.get(member.signup_plan, 0):
                raise ConflictError("Choose a higher subscription tier.")
            active = Register.objects.filter(membership=member, status__in=OPEN).first()
            if active:
                if active.tier != tier or active.gateway != mode or not active.checkout_url:
                    raise ConflictError("An earlier checkout is awaiting payment or reconciliation. Contact support before creating another payment.")
                return active
            row = Register.objects.create(membership=member, tier=tier, gateway=mode, amount=PRICES[tier], status=Register.Status.PENDING)
    except IntegrityError:
        raise ConflictError("A checkout is already in progress. Please check its status.") from None
    try:
        link_id, url = razorpay.create_payment_link(row)
        Register.objects.filter(pk=row.pk).update(provider_link_id=link_id, checkout_url=url)
    except Exception:
        Register.objects.filter(pk=row.pk, status=Register.Status.PENDING).update(status=Register.Status.REVIEW_REQUIRED)
        raise
    row.refresh_from_db()
    return row


def activate_paid_member(member, tier):
    if not member.is_active or not member.organization.is_active or not member.user.is_active or RANK[tier] <= RANK.get(member.signup_plan, 0):
        return
    first_paid = member.signup_plan in ("PENDING", "FREE", "")
    member.signup_plan = tier
    member.save(update_fields=["signup_plan", "updated_at"])
    reserve_static_ip(member.pk)
    if first_paid:
        from apps.recommendations.strategy_models import StrategyPreference
        StrategyPreference.objects.get_or_create(membership=member, defaults={"codes": [], "completed": False})


def apply_webhook(raw, signature, mode):
    if mode not in ("RAZORPAY_TEST", "RAZORPAY_LIVE") or not razorpay.verify_signature(raw, signature):
        raise AuthenticationFailedError("Invalid payment webhook signature.")
    try:
        body = json.loads(raw)
    except (ValueError, TypeError):
        raise ValidationError("Invalid gateway event.") from None
    apply_provider_event(body, mode, hashlib.sha256(raw).hexdigest())


def apply_provider_event(body, mode, event_id):
    """Internal entry point after HMAC verification or authenticated provider reads."""
    try:
        if body.get("account_id") != settings.RAZORPAY_ACCOUNT_ID:
            raise ValueError
        kind = body["event"]
        if not isinstance(kind, str) or not kind:
            raise ValueError
        if kind not in ("payment_link.paid", "payment_link.cancelled", "payment_link.expired"):
            return
        link = body["payload"]["payment_link"]["entity"]
        link_id = link["id"]
        reference = link["reference_id"]
        if not isinstance(link_id, str) or not isinstance(reference, str):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValidationError("Invalid gateway event.") from None
    with transaction.atomic():
        initial = Register.objects.filter(provider_link_id=link_id, gateway=mode).first()
        if not initial:
            raise ValidationError("Unknown checkout reference.")
        # Same lock order as creation/activation; avoid cross-member or cross-mode payment claims.
        member = OrganizationMembership.objects.select_for_update().get(pk=initial.membership_id)
        row = Register.objects.select_for_update().get(pk=initial.pk)
        if PaymentWebhookEvent.objects.filter(gateway=mode, event_id=event_id).exists():
            return
        expected = int(row.amount * 100)
        if reference != row.reference.hex or link.get("currency") != row.currency or link.get("amount") != expected:
            raise ValidationError("Payment link does not match the registered checkout.")
        if kind == "payment_link.paid":
            payment_envelope = body["payload"].get("payment")
            if not isinstance(payment_envelope, dict):
                raise ValidationError("Invalid payment entity.")
            payment = payment_envelope.get("entity")
            if not isinstance(payment, dict):
                raise ValidationError("Invalid payment entity.")
            pid = payment.get("id")
            if (link.get("status") != "paid" or link.get("amount_paid") != expected or
                payment.get("status") != "captured" or payment.get("amount") != expected or
                payment.get("currency") != row.currency or payment.get("amount_refunded", 0) != 0 or not isinstance(pid, str) or
                not pid.startswith("pay_") or len(pid) > 120):
                raise ValidationError("Payment capture does not match the checkout.")
            if row.status == Register.Status.CAPTURED:
                if row.provider_payment_id != pid:
                    raise ValidationError("Payment identifier mismatch.")
                return
            if Register.objects.filter(provider_payment_id=pid).exclude(pk=row.pk).exists():
                raise ValidationError("Payment already belongs to another checkout.")
            row.provider_payment_id = pid
            row.status = Register.Status.CAPTURED
            row.paid_at = timezone.now()
            row.save(update_fields=["provider_payment_id", "status", "paid_at"])
            activate_paid_member(member, row.tier)
        elif row.status != Register.Status.CAPTURED:
            target = "cancelled" if kind.endswith("cancelled") else "expired"
            if link.get("status") != target or link.get("amount_paid", 0) != 0:
                raise ValidationError("Invalid cancellation or expiry event.")
            row.status = Register.Status.CANCELLED if target == "cancelled" else Register.Status.EXPIRED
            row.save(update_fields=["status"])
        PaymentWebhookEvent.objects.create(gateway=mode, event_id=event_id, event_type=kind,
            payload={"link_id": row.provider_link_id, "reference": row.reference.hex},
            processing_status=PaymentWebhookEvent.ProcessingStatus.PROCESSED, processed_at=timezone.now())


def reconcile_checkout(record, link_id):
    """Read an exact provider link and, if paid, its capture. Never create a charge."""
    mode = configured_provider_mode()
    if mode != record.gateway or mode not in ("RAZORPAY_TEST", "RAZORPAY_LIVE"):
        raise PermissionDeniedError("The matching payment gateway must be configured.")
    if record.status == Register.Status.CAPTURED:
        return record
    if record.provider_link_id and record.provider_link_id != link_id:
        raise ValidationError("The link ID cannot replace a registered payment link.")
    link = razorpay.fetch_payment_link(link_id)
    expected = int(record.amount * 100)
    if (link.get("id") != link_id or link.get("reference_id") != record.reference.hex or
        link.get("amount") != expected or link.get("currency") != record.currency):
        raise ValidationError("Provider link does not match this checkout.")
    state = link.get("status")
    if state not in ("created", "paid", "cancelled", "expired"):
        raise ValidationError("Payment link requires manual reconciliation.")
    if state == "paid":
        payments = link.get("payments")
        if not isinstance(payments, list) or any(not isinstance(payment, dict) for payment in payments):
            raise ValidationError("Invalid provider capture list.")
        captures = [payment for payment in payments if payment.get("status") == "captured"]
        if len(captures) != 1 or captures[0].get("amount") != expected:
            raise ValidationError("Cannot identify a single full capture.")
        payment = razorpay.fetch_payment(captures[0].get("payment_id"))
        if payment.get("id") != captures[0]["payment_id"] or payment.get("order_id") != link.get("order_id") or not payment.get("order_id") or payment.get("amount_refunded", 0) != 0:
            raise ValidationError("Payment capture does not match, or was refunded.")
    else:
        payment = {}
        if link.get("amount_paid", 0) != 0:
            raise ValidationError("Unsettled partial payment requires manual reconciliation.")
    with transaction.atomic():
        OrganizationMembership.objects.select_for_update().get(pk=record.membership_id)
        row = Register.objects.select_for_update().get(pk=record.pk)
        if row.status == Register.Status.CAPTURED:
            return row
        if row.provider_link_id and row.provider_link_id != link_id:
            raise ValidationError("Checkout link changed during reconciliation.")
        row.provider_link_id = link_id
        if state == "created":
            if not razorpay.valid_checkout_url(link.get("short_url", "")) or row.status not in OPEN:
                raise ValidationError("Cannot reopen this checkout.")
            row.checkout_url = link["short_url"]
            row.status = Register.Status.PENDING
        row.save(update_fields=["provider_link_id", "checkout_url", "status"])
        if state != "created":
            # Same capture validation and activation as the signed webhook. Only
            # data returned from an authenticated HTTPS provider read is passed.
            body = {"account_id":settings.RAZORPAY_ACCOUNT_ID, "event":f"payment_link.{state}", "payload":{
                "payment_link":{"entity":link}, "payment":{"entity":payment}}}
            event_id = hashlib.sha256(f"reconcile:{link_id}:{state}:{payment.get('id','')}".encode()).hexdigest()
            apply_provider_event(body, mode, event_id)
    row.refresh_from_db()
    return row
