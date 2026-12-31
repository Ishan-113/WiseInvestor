"""Deliberately separate manual UPI checkout; no provider calls."""
import hashlib
import io
import re
import warnings
from datetime import timedelta
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, OperationalError, connection, transaction
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from apps.audit.models import AdminAuditLog
from apps.organizations.models import Organization, OrganizationMembership
from apps.payments.models import MerchantQRConfiguration, ManualQRProof, SubscriptionPaymentRegister as Register
from apps.payments.signup_checkout import OPEN, PRICES, RANK, activate_paid_member
from common.exceptions import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from common.permissions import ORG_ADMIN_ROLES
from common.exceptions import RateLimitExceededError
from common.portal_login_throttle import _increment

MODE = "MANUAL_QR"
MANUAL_OPEN = (*OPEN, "LATE_REVIEW")
MAX_IMAGE = 2 * 1024 * 1024
MAX_PIXELS = 4_000_000


def sanitize_image(upload):
    if not upload or getattr(upload, "size", MAX_IMAGE + 1) > MAX_IMAGE:
        raise ValidationError("Provide a PNG or JPEG image under 2 MiB.")
    try:
        data = upload.read(MAX_IMAGE + 1)
        if len(data) > MAX_IMAGE:
            raise ValueError
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in ("PNG", "JPEG") or image.width * image.height > MAX_PIXELS:
                    raise ValueError
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                output = io.BytesIO()
                image.convert("RGB").save(output, format="PNG")
        if output.tell() > MAX_IMAGE:
            raise ValueError
        return output.getvalue()
    except (OSError, ValueError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValidationError("Invalid or oversized PNG/JPEG image.") from None


@contextmanager
def atomic_payment():
    try:
        with transaction.atomic():
            yield
    except OperationalError as error:
        if connection.vendor == "sqlite" and "locked" in str(error).lower():
            raise ConflictError("Checkout is busy. Refresh the status and retry.") from None
        raise


def limit(actor, operation, count):
    if _increment(f"manual-qr:{operation}:{actor.pk}", 60) > count:
        raise RateLimitExceededError(retry_after=60)


def expires_at(row):
    return row.created_at + timedelta(minutes=15)


def display_status(row):
    if row.status == Register.Status.LATE_REVIEW:
        return Register.Status.REVIEW_REQUIRED
    if row.status == Register.Status.PENDING and (
            timezone.now() >= expires_at(row) or not row.manual_qr.configuration.active):
        return Register.Status.EXPIRED
    return row.status


def require_admin(actor, org):
    if (settings.PAYMENT_CHECKOUT_MODE != MODE or not org.is_active or
            f"{org.pk}={actor.pk}" not in settings.MANUAL_QR_OWNERS or
            actor.account_organization_id not in (None, org.pk) or
            not OrganizationMembership.objects.filter(
                user=actor, user__is_active=True, user__is_verified=True, organization=org,
                is_active=True, role__role_name__in=ORG_ADMIN_ROLES).exists()):
        raise PermissionDeniedError("Designated billing admin required for this organization.")


def require_customer(member, proof=None):
    if (settings.PAYMENT_CHECKOUT_MODE != MODE or not member.is_active or
            not member.organization.is_active or not member.user.is_active or not member.user.is_verified or
            member.role.role_name not in ("USER", "ORG_MEMBER") or
            member.user.account_organization_id not in (None, member.organization_id) or
            (proof and (proof.customer_id != member.user_id or
                        proof.configuration.organization_id != member.organization_id))):
        raise PermissionDeniedError("Active investor membership and original account required.")


def record_audit(actor, org, action, entity_id, **data):
    AdminAuditLog.objects.create(organization=org, actor=actor, action=action,
                                 entity_type="manual_qr_payment", entity_id=str(entity_id), after_data=data)


def configured(org, *, include_image=True):
    if settings.PAYMENT_CHECKOUT_MODE != MODE:
        return None
    qs = MerchantQRConfiguration.objects.select_related("approved_by").filter(organization=org, active=True)
    if not include_image:
        qs = qs.defer("qr_image")
    config = qs.first()
    if config:
        try:
            require_admin(config.approved_by, org)
        except PermissionDeniedError:
            return None
    return config


@atomic_payment()
def configure(actor, org, payee, qr_upload, verified):
    require_admin(actor, org)
    limit(actor, "configure", 5)
    if verified is not True:
        raise ValidationError("Verify merchant beneficiary and QR with the actual approved banking records first.")
    if not isinstance(payee, str) or not payee.strip() or len(payee.strip()) > 120:
        raise ValidationError("Provide the independently verified beneficiary name.")
    qr = sanitize_image(qr_upload)
    Organization.objects.select_for_update().get(pk=org.pk)
    MerchantQRConfiguration.objects.filter(organization=org, active=True).update(active=False)
    config = MerchantQRConfiguration.objects.create(organization=org, payee=payee.strip(), qr_image=qr, approved_by=actor)
    record_audit(actor, org, "manual_qr_configured", config.pk)
    return config


@atomic_payment()
def start(member, tier):
    limit(member.user, "start", 10)
    if not isinstance(tier, str) or tier not in PRICES:
        raise ValidationError("Choose a paid tier.")
    Organization.objects.select_for_update().get(pk=member.organization_id)
    member = OrganizationMembership.objects.select_for_update().get(
        pk=member.pk, user_id=member.user_id, organization_id=member.organization_id)
    require_customer(member)
    config = configured(member.organization)
    if not config:
        raise PermissionDeniedError("Manual payment is not configured.")
    if RANK[tier] <= RANK.get(member.signup_plan, 0):
        raise ConflictError("Choose a higher subscription tier.")
    if Register.objects.filter(membership=member, gateway=MODE, status=Register.Status.LATE_REVIEW).exists():
        raise ConflictError("An earlier payment needs reconciliation. Do not pay again.")
    active = Register.objects.filter(membership=member, status__in=MANUAL_OPEN).first()
    if active:
        if active.tier != tier or active.gateway != MODE:
            raise ConflictError("Resolve earlier checkout before starting another.")
        proof = active.manual_qr
        require_customer(member, proof)
        return proof
    try:
        with transaction.atomic():
            row = Register.objects.create(membership=member, tier=tier, amount=PRICES[tier],
                                          gateway=MODE, status=Register.Status.PENDING)
            return ManualQRProof.objects.create(checkout=row, configuration=config, customer=member.user)
    except IntegrityError:
        raise ConflictError("A checkout is already in progress.") from None


@atomic_payment()
def submit(member, reference, utr, upload, *, close=False):
    if settings.PAYMENT_CHECKOUT_MODE != MODE:
        raise PermissionDeniedError("Manual payment submissions are disabled.")
    limit(member.user, "upload", 5)
    if not close and (not isinstance(utr, str) or not re.fullmatch(r"[0-9]{12}", utr.strip())):
        raise ValidationError("Provide the 12-digit UPI transaction reference.")
    member = OrganizationMembership.objects.select_for_update().get(
        pk=member.pk, user_id=member.user_id, organization_id=member.organization_id)
    require_customer(member)
    row = Register.objects.select_for_update().filter(reference=reference, gateway=MODE, membership=member).first()
    if not row:
        raise NotFoundError("Checkout not found.")
    proof = ManualQRProof.objects.select_for_update().get(checkout=row)
    require_customer(member, proof)
    if close:
        if display_status(row) != Register.Status.EXPIRED or proof.submitted_at or upload or utr:
            raise ConflictError("Only an expired unpaid request can be closed.")
        if row.status != Register.Status.EXPIRED:
            row.status = Register.Status.EXPIRED
            row.save(update_fields=["status"])
            record_audit(member.user, member.organization, "manual_qr_closed_unpaid", reference)
        return proof
    image = sanitize_image(upload)
    digest = hashlib.sha256(image).hexdigest()
    if proof.utr == utr.strip() and display_status(row) in (Register.Status.REVIEW_REQUIRED, Register.Status.LATE_REVIEW, Register.Status.CAPTURED):
        if proof.screenshot_digest != digest:
            raise ConflictError("This receipt already has different proof.")
        return proof
    if row.status not in (Register.Status.PENDING, Register.Status.EXPIRED):
        raise ConflictError("This checkout cannot accept another proof.")
    # A closed request can still receive funds while a replacement is open.
    late = row.status == Register.Status.EXPIRED or not proof.configuration.active
    if late and Register.objects.filter(membership=member, gateway=MODE, status=Register.Status.PENDING).exclude(pk=row.pk).exists():
        raise ConflictError("A replacement checkout is open. Contact billing before submitting late proof.")
    # A late payment against a closed reference must be reconciled before another attempt is issued.
    if late and Register.objects.filter(membership=member, gateway=MODE, status=Register.Status.LATE_REVIEW).exclude(pk=row.pk).exists():
        raise ConflictError("An earlier late payment is awaiting review. Do not pay again.")
    proof.utr, proof.screenshot, proof.submitted_at = utr.strip(), image, timezone.now()
    proof.late = proof.submitted_at >= expires_at(row) or late
    proof.screenshot_digest = digest
    try:
        proof.save(update_fields=["late", "screenshot_digest", "utr", "screenshot", "submitted_at"])
    except IntegrityError:
        raise ConflictError("Reference or image already submitted; contact billing support.") from None
    record_audit(member.user, member.organization, "manual_qr_submitted", reference, late=proof.late)
    row.status = Register.Status.LATE_REVIEW if proof.late else Register.Status.REVIEW_REQUIRED
    row.save(update_fields=["status"])
    return proof


@atomic_payment()
def reconcile(actor, org, reference, utr, amount, payee, statement_reference, verified,
              *, currency, action, reason):
    require_admin(actor, org)
    limit(actor, "review", 30)
    if action not in ("approve", "reject"):
        raise ValidationError("Unknown review action.")
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 240:
        raise ValidationError("A short decision reason is required.")
    reason = reason.strip()
    initial = Register.objects.filter(reference=reference, gateway=MODE, membership__organization=org).first()
    if not initial:
        raise NotFoundError("Checkout not found.")
    member = OrganizationMembership.objects.select_for_update().get(pk=initial.membership_id)
    row = Register.objects.select_for_update().get(pk=initial.pk)
    proof = ManualQRProof.objects.select_for_update().get(checkout=row)
    if (actor.pk == member.user_id or member.organization_id != org.pk or row.membership_id != member.pk
            or proof.configuration.organization_id != org.pk or proof.customer_id != member.user_id):
        raise PermissionDeniedError("A separate billing admin and original account are required.")
    # A repeated decision is safe even if a later tier change makes the original plan stale.
    if row.status in (Register.Status.CAPTURED, Register.Status.CANCELLED):
        if (row.status == (Register.Status.CAPTURED if action == "approve" else Register.Status.CANCELLED)
                and proof.resolution_reason == reason
                and (action != "approve" or proof.reconciliation_reference == str(statement_reference or "").strip().upper())):
            return proof
        raise ConflictError("This payment already has a final decision.")

    approved = action == "approve"
    after = Register.Status.CAPTURED if approved else Register.Status.CANCELLED
    if approved:
        try:
            amount = Decimal(str(amount))
        except (ValueError, InvalidOperation, TypeError):
            raise ValidationError("Enter the received amount.") from None
        if (verified is not True or not proof.utr or not proof.screenshot or utr != proof.utr
                or not amount.is_finite() or amount != row.amount or row.amount != PRICES.get(row.tier)
                or currency != "INR" or row.currency != currency or payee != proof.configuration.payee
                or not isinstance(statement_reference, str)
                or not re.fullmatch(r"[A-Za-z0-9./_-]{1,120}", statement_reference.strip())):
            raise ValidationError("Match the UTR, amount, currency and beneficiary against the receiving ledger.")
        statement_reference = statement_reference.strip().upper()
    if display_status(row) not in (Register.Status.REVIEW_REQUIRED, Register.Status.LATE_REVIEW):
        raise ConflictError("Proof pending manual review is required.")
    if approved:
        require_customer(member, proof)
        if RANK[row.tier] <= RANK.get(member.signup_plan, 0):
            raise ConflictError("Membership changed. Billing support must resolve the funds.")
        if proof.late and Register.objects.filter(membership=member, gateway=MODE, status=Register.Status.PENDING,
                                                  manual_qr__submitted_at__isnull=True).exists():
            raise ConflictError("A replacement checkout is open. Resolve it before approving late funds.")
        if proof.late and Register.objects.filter(membership=member, gateway=MODE, status=Register.Status.LATE_REVIEW).exclude(pk=row.pk).exists():
            raise ConflictError("Another late payment is awaiting review. Resolve it first.")
        proof.reconciliation_reference = statement_reference
        row.paid_at = timezone.now()
    proof.reviewed_by, proof.reviewed_at, proof.resolution_reason = actor, timezone.now(), reason
    try:
        proof.save(update_fields=["reviewed_by", "reviewed_at", "resolution_reason", "reconciliation_reference"])
    except IntegrityError:
        raise ConflictError("Ledger entry already reconciled.") from None
    row.status = after
    row.save(update_fields=["status", "paid_at"])
    if approved:
        activate_paid_member(member, row.tier)
    record_audit(actor, org, "manual_qr_reconciled" if approved else "manual_qr_reject", row.reference,
                 tier=row.tier, amount=str(row.amount), currency=row.currency, status=after, late=proof.late)
    return proof
