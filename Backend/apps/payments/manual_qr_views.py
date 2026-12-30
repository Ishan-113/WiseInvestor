"""Manual QR API. No public upload URLs and no payment initiation calls."""
import base64

from django.core.paginator import Paginator
from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from apps.accounts.services import resolve_auth_organization
from apps.payments import manual_qr
from apps.payments.models import ManualQRProof, SubscriptionPaymentRegister
from apps.payments.signup_checkout import PRICES, RANK
from common.exceptions import ConflictError, NotFoundError, ValidationError
from common.permissions import IsVerifiedUser
from common.utilities import success_response


def private_response(data):
    response = success_response(data=data)
    response["Cache-Control"] = "private, no-store"
    return response


def signup_membership(request, slug):
    from apps.subscriptions.views import _signup_membership
    return _signup_membership(request, slug)


def receipt(row):
    return {"tier":row.tier, "amount":str(row.amount), "currency":row.currency,
            "status":row.status, "reference":str(row.reference), "created_at":row.created_at.isoformat(),
            "demo":row.gateway == "DEMO", "gateway":row.gateway,
            "paid_at":row.paid_at.isoformat() if row.paid_at else None}


def onboarding_state(member):
    from apps.subscriptions.views import _onboarding_state
    return _onboarding_state(member)


def proof_status(proof, *, show_qr=False, investor=True):
    data = receipt(proof.checkout)
    data["status"] = manual_qr.display_status(proof.checkout)
    data["proof_submitted"] = proof.submitted_at is not None
    data["payee"] = proof.configuration.payee
    deadline = manual_qr.expires_at(proof.checkout)
    data["expires_at"] = deadline.isoformat()
    data["late"] = proof.late
    data["closed"] = proof.checkout.status == "EXPIRED"
    if investor:
        member = proof.checkout.membership
        manual_qr.require_customer(member, proof)
        data.update(current_tier=member.signup_plan, **onboarding_state(member))
    if show_qr and data["status"] == "PENDING":
        row = proof.checkout
        if (row.amount != PRICES.get(row.tier) or row.currency != "INR" or
                RANK[row.tier] <= RANK.get(member.signup_plan, 0) or
                member.subscription_payment_register.filter(status="LATE_REVIEW").exists()):
            raise ConflictError("Payment details changed. Contact support before sending funds.")
        data["qr_png_base64"] = base64.b64encode(proof.configuration.qr_image).decode("ascii")
    return data


class ManualQRStart(APIView):
    permission_classes = [IsVerifiedUser]

    def post(self, request):
        member = signup_membership(request, request.data.get("organization_slug"))
        return private_response(proof_status(manual_qr.start(member, request.data.get("tier")), show_qr=True))


def start_manual_checkout(member, tier):
    return proof_status(manual_qr.start(member, tier), show_qr=True)


class QRUploadView(APIView):
    permission_classes = [IsVerifiedUser]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == "POST" and int(request.META.get("CONTENT_LENGTH") or 0) > manual_qr.MAX_IMAGE + 16384:
            raise ValidationError("Upload a PNG or JPEG of at most 2 MiB.")


class ManualQRInvestorProof(QRUploadView):
    permission_classes = [IsVerifiedUser]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, reference):
        member = signup_membership(request, request.query_params.get("organization_slug"))
        proof = ManualQRProof.objects.filter(checkout__reference=reference, checkout__membership=member, customer=member.user,
                                             checkout__gateway=manual_qr.MODE).first()
        if not proof:
            raise NotFoundError("Checkout not found.")
        return private_response(proof_status(proof, show_qr=bool(manual_qr.configured(member.organization))))

    def post(self, request, reference):
        member = signup_membership(request, request.data.get("organization_slug"))
        proof = manual_qr.submit(member, reference, request.data.get("utr"), request.FILES.get("screenshot"),
                                 close=request.data.get("action") == "close_unpaid" and request.data.get("unpaid") is True)
        return private_response(proof_status(proof))


class ManualQRAdminConfiguration(QRUploadView):
    permission_classes = [IsVerifiedUser]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        org = resolve_auth_organization(request=request, organization_slug=request.data.get("organization_slug"), required=True)
        config = manual_qr.configure(request.user, org, request.data.get("payee"), request.FILES.get("qr"),
                                     request.data.get("verified") == "true")
        return private_response({"active": config.active, "id": config.pk, "payee": config.payee})

    def get(self, request):
        org = resolve_auth_organization(request=request, organization_slug=request.query_params.get("organization_slug"), required=True)
        manual_qr.require_admin(request.user, org)
        config = manual_qr.configured(org)
        return private_response({"active": bool(config), "payee": config.payee if config else ""})


def proof_image(user, org, reference):
    manual_qr.require_admin(user, org)
    manual_qr.limit(user, "image", 60)
    proof = ManualQRProof.objects.filter(checkout__reference=reference, checkout__gateway=manual_qr.MODE,
                                         checkout__membership__organization=org, configuration__organization=org).first()
    if not proof or not proof.screenshot:
        raise NotFoundError("Payment proof not found.")
    response = HttpResponse(bytes(proof.screenshot), content_type="image/png")
    response["Content-Disposition"] = 'inline; filename="payment-proof.png"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def review_payment(user, org, reference, data):
    return manual_qr.reconcile(user, org, reference, data.get("utr"), data.get("amount"),
                               data.get("payee"), data.get("statement_reference"), data.get("verified"),
                               action=data.get("action"), reason=data.get("reason"), currency=data.get("currency"))


def review_rows(org, history, page):
    statuses = ["CAPTURED", "CANCELLED"] if history else ["REVIEW_REQUIRED", "LATE_REVIEW"]
    rows = ManualQRProof.objects.filter(checkout__membership__organization=org,
                                        configuration__organization=org, checkout__gateway=manual_qr.MODE,
                                        checkout__status__in=statuses, submitted_at__isnull=False)
    rows = rows.select_related("checkout", "configuration").defer("screenshot", "configuration__qr_image")
    page = Paginator(rows.order_by("-reviewed_at", "-submitted_at", "-pk"), 25).get_page(page)
    return {
        "page": page.number,
        "pages": page.paginator.num_pages,
        "results": [{
            **proof_status(proof, investor=False), "utr": proof.utr, "account": proof.checkout.membership_id,
            "submitted_at": proof.submitted_at.isoformat(), "reviewed_by": proof.reviewed_by_id,
            "reviewed_at": proof.reviewed_at.isoformat() if proof.reviewed_at else None,
            "statement_reference": proof.reconciliation_reference, "reason": proof.resolution_reason,
        } for proof in page],
    }


class ManualQRAdminReview(APIView):
    permission_classes = [IsVerifiedUser]

    def get(self, request, reference):
        org = resolve_auth_organization(request=request, organization_slug=request.query_params.get("organization_slug"), required=True)
        return proof_image(request.user, org, reference)

    def post(self, request, reference):
        org = resolve_auth_organization(request=request, organization_slug=request.data.get("organization_slug"), required=True)
        proof = review_payment(request.user, org, reference, request.data)
        return private_response(proof_status(proof, investor=False))


class ManualQRAdminQueue(APIView):
    permission_classes = [IsVerifiedUser]

    def get(self, request):
        org = resolve_auth_organization(request=request, organization_slug=request.query_params.get("organization_slug"), required=True)
        manual_qr.require_admin(request.user, org)
        return private_response(review_rows(org, request.query_params.get("history") == "true", request.query_params.get("page", 1)))
