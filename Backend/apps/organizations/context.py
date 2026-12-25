"""Request-level organization context resolution and tenant membership helpers."""
from apps.organizations.models import Organization, OrganizationMembership
from common.exceptions import NotFoundError, PermissionDeniedError, ValidationError

_UNSET = object()


def get_raw_organization_id(request) -> str | None:
    """Read explicit organization ID from `X-Organization-ID` header or `organization_id` param."""
    header_val = None
    if hasattr(request, "headers"):
        header_val = request.headers.get("X-Organization-ID")
    elif hasattr(request, "META"):
        header_val = request.META.get("HTTP_X_ORGANIZATION_ID")

    if header_val is not None and str(header_val).strip() != "":
        return str(header_val).strip()

    query_params = getattr(request, "query_params", None)
    if query_params is None:
        query_params = getattr(request, "GET", None)
    if query_params is not None:
        param_val = query_params.get("organization_id")
        if param_val is not None and str(param_val).strip() != "":
            return str(param_val).strip()

    return None


def has_explicit_organization_context(request) -> bool:
    """Return True when the request explicitly passes an organization ID."""
    return get_raw_organization_id(request) is not None


def resolve_organization_scope(request) -> tuple[Organization | None, bool]:
    """Return `(organization, include_unscoped)` for fail-closed tenant queries.

    - Explicitly selected org (`X-Organization-ID` or `?organization_id=`):
      returns `(org, False)` so foreign-org and legacy unscoped rows never leak.
    - Single active org (without explicit header): auto-resolves `(org, True)`.
    - Multiple active orgs (without explicit header): raises
      `ORGANIZATION_CONTEXT_REQUIRED` (fails closed).
    - Zero active orgs (standalone user): returns `(None, True)`.
    """
    organization = resolve_request_organization(
        request, required=False, auto_single=True
    )
    if organization is None and not has_explicit_organization_context(request):
        user = getattr(request, "user", None)
        if user and getattr(user, "is_authenticated", False):
            from common.permissions import get_global_user_roles, is_platform_super_admin

            global_staff = get_global_user_roles(user) & {
                "ADMIN",
                "RESEARCH_ANALYST",
                "SUPPORT",
            }
            tenant_identity = global_staff and (
                user.account_organization_id is not None
                or OrganizationMembership.objects.filter(user=user).exists()
            )
            if not is_platform_super_admin(user) and (not global_staff or tenant_identity):
                active_org_count = OrganizationMembership.objects.filter(
                    user=user, is_active=True, organization__is_active=True
                ).count()
                if active_org_count > 1:
                    raise ValidationError(
                        message=(
                            "Multiple organizations found for your account. Specify `X-Organization-ID` "
                            "header or `organization_id` query parameter."
                        ),
                        code="ORGANIZATION_CONTEXT_REQUIRED",
                    )
    include_unscoped = not has_explicit_organization_context(request)
    return organization, include_unscoped


def resolve_request_organization(
    request, *, required: bool = False, auto_single: bool = True
) -> Organization | None:
    """
    Resolve and authorize the active `Organization` for `request`.
    Caches `request.organization` and `request.organization_membership`.
    """
    from common.permissions import get_global_user_roles, is_platform_super_admin

    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False):
        request.organization = None
        request.organization_membership = None
        return None

    cached = getattr(request, "_resolved_organization", _UNSET)
    cached_auto_single = getattr(request, "_resolved_organization_auto_single", False)
    if cached is not _UNSET and (cached is not None or not auto_single or cached_auto_single):
        if required and cached is None:
            raise ValidationError(
                message=(
                    "Organization context is required. Provide `X-Organization-ID` header "
                    "or `organization_id` query parameter."
                ),
                code="ORGANIZATION_CONTEXT_REQUIRED",
            )
        return cached

    super_admin = is_platform_super_admin(user)
    raw_org_id = get_raw_organization_id(request)

    if raw_org_id is not None:
        try:
            org_id = int(raw_org_id)
            if org_id <= 0:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                message="Organization ID must be a positive integer.",
                code="INVALID_ORGANIZATION_ID",
            ) from exc

        org = Organization.objects.filter(id=org_id).first()
        if org is None:
            raise NotFoundError(
                message="Organization not found.",
                code="ORGANIZATION_NOT_FOUND",
            )

        membership = (
            OrganizationMembership.objects.select_related("role", "organization")
            .filter(organization=org, user=user, is_active=True)
            .first()
        )
        if not super_admin:
            if not org.is_active:
                raise PermissionDeniedError(
                    message="This organization is currently inactive.",
                    code="ORGANIZATION_INACTIVE",
                )
            if membership is None:
                raise PermissionDeniedError(
                    message="You do not belong to the requested organization.",
                    code="ORGANIZATION_ACCESS_DENIED",
                )

        request._resolved_organization = org
        request._resolved_organization_auto_single = auto_single
        request.organization = org
        request.organization_membership = membership
        return org

    if super_admin:
        request._resolved_organization = None
        request._resolved_organization_auto_single = auto_single
        request.organization = None
        request.organization_membership = None
        if required:
            raise ValidationError(
                message=(
                    "Organization context is required. Provide `X-Organization-ID` header "
                    "or `organization_id` query parameter."
                ),
                code="ORGANIZATION_CONTEXT_REQUIRED",
            )
        return None

    global_staff_roles = get_global_user_roles(user) & {
        "ADMIN",
        "RESEARCH_ANALYST",
        "SUPPORT",
    }
    memberships = list(
        OrganizationMembership.objects.select_related("role", "organization").filter(
            user=user, is_active=True, organization__is_active=True
        )
    )

    # Staff UserRole rows used to be mirrored from tenant memberships. Neither
    # revocation nor a downgrade may turn a tenant identity into platform staff.
    tenant_identity = (
        user.account_organization_id is not None
        or bool(memberships)
        or OrganizationMembership.objects.filter(user=user).exists()
    )
    scoped_staff = bool(global_staff_roles and tenant_identity)
    if auto_single:
        if len(memberships) == 1:
            membership = memberships[0]
            request._resolved_organization = membership.organization
            request._resolved_organization_auto_single = auto_single
            request.organization = membership.organization
            request.organization_membership = membership
            return membership.organization
        if len(memberships) > 1 and (required or scoped_staff):
            raise ValidationError(
                message=(
                    "Multiple organizations found for your account. Specify `X-Organization-ID` "
                    "header or `organization_id` query parameter."
                ),
                code="ORGANIZATION_CONTEXT_REQUIRED",
            )
        if not memberships and tenant_identity:
            raise PermissionDeniedError(
                message="No active organization membership is available for this account.",
                code="ORGANIZATION_ACCESS_DENIED",
            )

    request._resolved_organization = None
    request._resolved_organization_auto_single = auto_single
    request.organization = None
    request.organization_membership = None
    if required:
        raise ValidationError(
            message=(
                "Organization context is required. Provide `X-Organization-ID` header "
                "or `organization_id` query parameter."
            ),
            code="ORGANIZATION_CONTEXT_REQUIRED",
        )
    return None

