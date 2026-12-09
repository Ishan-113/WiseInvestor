import re

from django.db.models import Q
from django.utils import timezone

from apps.configuration.models import RiskDisclosure
from apps.information.models import (
    InformationFAQ,
    InformationPage,
    PublicationStatus,
    PublicAnnouncement,
)
from apps.organizations.models import Organization
from common.exceptions import NotFoundError, PermissionDeniedError, ValidationError

_SLUG_RE = re.compile(r"^[-a-zA-Z0-9_]+$")


def _get_query_params(request):
    params = getattr(request, "query_params", None)
    if params is None:
        params = getattr(request, "GET", None)
    return params or {}


def _get_header(request, header_name: str, meta_name: str) -> tuple[bool, str]:
    headers = getattr(request, "headers", None)
    if headers is not None and header_name in headers:
        return True, str(headers.get(header_name) or "").strip()
    meta = getattr(request, "META", None) or {}
    if meta_name in meta:
        return True, str(meta.get(meta_name) or "").strip()
    return False, ""


def resolve_public_organization(
    request, *, required: bool = False
) -> Organization | None:
    """
    Resolve and validate a public non-platform Organization from request query
    parameters (`organization_slug`, `organization_id`) or headers
    (`X-Organization-Slug`, `X-Organization-ID`).

    When no organization parameter or header is supplied and `required=False`,
    returns `None` so callers strictly query global (`organization__isnull=True`)
    records without exposing any tenant-specific content.
    """
    params = _get_query_params(request)
    has_id_param = "organization_id" in params
    has_slug_param = "organization_slug" in params
    has_id_header, header_id = _get_header(
        request, "X-Organization-ID", "HTTP_X_ORGANIZATION_ID"
    )
    has_slug_header, header_slug = _get_header(
        request, "X-Organization-Slug", "HTTP_X_ORGANIZATION_SLUG"
    )

    raw_id = (
        str(params.get("organization_id") or "").strip()
        if has_id_param
        else header_id
    )
    raw_slug = (
        str(params.get("organization_slug") or "").strip()
        if has_slug_param
        else header_slug
    )

    has_id = has_id_param or has_id_header
    has_slug = has_slug_param or has_slug_header

    if not has_id and not has_slug:
        if required:
            raise ValidationError(
                message="Organization selection is required.",
                code="ORGANIZATION_CONTEXT_REQUIRED",
            )
        return None

    org_id: int | None = None
    if has_id:
        if not raw_id:
            raise ValidationError(
                message="Organization ID cannot be empty.",
                code="INVALID_ORGANIZATION_ID",
            )
        try:
            org_id = int(raw_id)
            if org_id <= 0:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                message="Organization ID must be a positive integer.",
                code="INVALID_ORGANIZATION_ID",
            ) from exc

    org_slug: str | None = None
    if has_slug:
        if not raw_slug or not _SLUG_RE.match(raw_slug):
            raise ValidationError(
                message="Invalid organization slug.",
                code="INVALID_ORGANIZATION_SLUG",
            )
        org_slug = raw_slug

    if org_id is not None:
        org = Organization.objects.filter(id=org_id, is_platform_org=False).first()
        if org is None:
            raise NotFoundError(
                message="Organization not found.",
                code="ORGANIZATION_NOT_FOUND",
            )
        if org_slug is not None and org.slug != org_slug:
            raise ValidationError(
                message="Organization ID and slug do not match.",
                code="ORGANIZATION_MISMATCH",
            )
    else:
        org = Organization.objects.filter(
            slug=org_slug, is_platform_org=False
        ).first()
        if org is None:
            raise NotFoundError(
                message="Organization not found.",
                code="ORGANIZATION_NOT_FOUND",
            )

    if not org.is_active:
        raise PermissionDeniedError(
            message="This organization is currently inactive.",
            code="ORGANIZATION_INACTIVE",
        )

    return org


def _org_scope_filter(organization: Organization | None) -> dict:
    if organization is not None:
        return {"organization": organization}
    return {"organization__isnull": True}


def public_information_pages(organization: Organization | None = None):
    return InformationPage.objects.filter(
        status=PublicationStatus.PUBLISHED,
        is_current=True,
        published_at__lte=timezone.now(),
        **_org_scope_filter(organization),
    ).select_related("organization")


def public_faqs(organization: Organization | None = None):
    return InformationFAQ.objects.filter(
        status=PublicationStatus.PUBLISHED,
        published_at__lte=timezone.now(),
        **_org_scope_filter(organization),
    ).select_related("organization")


def public_announcements(organization: Organization | None = None):
    now = timezone.now()
    return (
        PublicAnnouncement.objects.filter(
            status=PublicationStatus.PUBLISHED,
            published_at__lte=now,
            **_org_scope_filter(organization),
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .select_related("organization")
    )


def public_risk_disclosures(organization: Organization | None = None):
    return (
        RiskDisclosure.objects.filter(
            is_active=True,
            effective_from__lte=timezone.localdate(),
            **_org_scope_filter(organization),
        )
        .select_related("organization")
        .order_by("-effective_from", "-id")
    )
