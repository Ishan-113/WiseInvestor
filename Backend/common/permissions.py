"""Role-Based Access Control (RBAC) and multi-organization DRF permissions."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

ROLE_SUPER_ADMIN = "SUPER_ADMIN"
ROLE_ORG_ADMIN = "ORG_ADMIN"
ROLE_ORG_MEMBER = "ORG_MEMBER"
ROLE_ADMIN = "ADMIN"
ROLE_RESEARCH_ANALYST = "RESEARCH_ANALYST"
ROLE_SUPPORT = "SUPPORT"
ROLE_USER = "USER"

SUPER_ADMIN_ROLES = (ROLE_SUPER_ADMIN, ROLE_ADMIN)
ORG_ADMIN_ROLES = (ROLE_ORG_ADMIN, ROLE_ADMIN)
ORG_STAFF_ROLES = (ROLE_ORG_ADMIN, ROLE_ADMIN, ROLE_RESEARCH_ANALYST, ROLE_SUPPORT)
ORG_MEMBER_ROLES = (
    ROLE_ORG_MEMBER,
    ROLE_USER,
    ROLE_ORG_ADMIN,
    ROLE_ADMIN,
    ROLE_RESEARCH_ANALYST,
    ROLE_SUPPORT,
)

ALL_ROLES = (
    ROLE_SUPER_ADMIN,
    ROLE_ORG_ADMIN,
    ROLE_ORG_MEMBER,
    ROLE_ADMIN,
    ROLE_RESEARCH_ANALYST,
    ROLE_SUPPORT,
    ROLE_USER,
)


def expand_role_aliases(role_name: str) -> set[str]:
    """Expand role aliases so ORG_ADMIN/ADMIN and ORG_MEMBER/USER interoperate cleanly."""
    if role_name in ORG_ADMIN_ROLES:
        return set(ORG_ADMIN_ROLES)
    if role_name in (ROLE_ORG_MEMBER, ROLE_USER):
        return {ROLE_ORG_MEMBER, ROLE_USER}
    return {role_name}


def get_global_user_roles(user) -> set[str]:
    """Return and cache the user's global RBAC role names on the user object."""
    if not user or not getattr(user, "is_authenticated", False):
        return set()

    cached = getattr(user, "_cached_role_names", None)
    if cached is not None:
        return cached

    role_names = set(
        user.user_roles.select_related("role").values_list(
            "role__role_name", flat=True
        )
    )
    if getattr(user, "is_superuser", False):
        role_names.add(ROLE_SUPER_ADMIN)
        role_names.add(ROLE_ADMIN)

    user._cached_role_names = role_names
    return role_names


get_user_roles = get_global_user_roles


def is_platform_super_admin(user) -> bool:
    """Return True if `user` is a platform-wide superuser or holds global SUPER_ADMIN/ADMIN role."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(
        getattr(user, "is_superuser", False)
        or (set(SUPER_ADMIN_ROLES) & get_global_user_roles(user))
    )


def clear_user_role_cache(user) -> None:
    """Clear per-instance cached roles after role assignment/revocation."""
    if hasattr(user, "_cached_role_names"):
        delattr(user, "_cached_role_names")


def user_has_any_role(user, *allowed_roles: str) -> bool:
    """Return True if the authenticated user holds at least one allowed global role."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(get_global_user_roles(user) & set(allowed_roles))


class IsVerifiedUser(BasePermission):
    """Allow access only to active, verified authenticated users."""

    message = "Account must be active and verified to perform this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and getattr(user, "is_active", False)
            and getattr(user, "is_verified", False)
        )


class IsPlatformSuperAdmin(IsVerifiedUser):
    """Restrict access strictly to Platform Super Admins (global ADMIN / is_superuser)."""

    message = "Platform Super Admin privileges are required for this action."

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        return is_platform_super_admin(request.user)


class HasRole(IsVerifiedUser):
    """
    Require the verified user to possess one of `allowed_roles` either:
      1. As a Platform Super Admin (for endpoints allowing ADMIN),
      2. Within the active organization resolved via `X-Organization-ID` / `organization_id`, or
      3. Via a global `UserRole` when no organization context is active.
    """

    allowed_roles: tuple[str, ...] = ()
    message = "You do not have the required role to perform this action."

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False

        roles = set(getattr(view, "allowed_roles", self.allowed_roles))

        from apps.organizations.context import resolve_request_organization
        from apps.organizations.models import OrganizationMembership
        from common.exceptions import ValidationError

        org = resolve_request_organization(request, required=False, auto_single=True)

        if is_platform_super_admin(request.user) and (set(SUPER_ADMIN_ROLES) & roles):
            return True

        if org is not None:
            membership = getattr(request, "organization_membership", None)
            if membership is not None and (
                expand_role_aliases(membership.role.role_name) & roles
            ):
                return True
            return False

        # Membership synchronization historically mirrored staff roles into
        # UserRole. Never interpret those as platform grants for tenant users.
        if get_global_user_roles(request.user) & roles:
            tenant_identity = (
                request.user.account_organization_id is not None
                or OrganizationMembership.objects.filter(user=request.user).exists()
            )
            if not tenant_identity:
                return True

        expanded_required = set()
        for role in roles:
            expanded_required |= expand_role_aliases(role)

        has_multi_org_role = (
            OrganizationMembership.objects.filter(
                user=request.user,
                is_active=True,
                organization__is_active=True,
                role__role_name__in=expanded_required,
            ).count()
            > 1
        )
        if has_multi_org_role:
            raise ValidationError(
                message=(
                    "Multiple organizations found for your account. Specify `X-Organization-ID` "
                    "header or `organization_id` query parameter."
                ),
                code="ORGANIZATION_CONTEXT_REQUIRED",
            )

        return False


class IsAdminRole(HasRole):
    """Restrict access strictly to ADMIN users (Platform Super Admin or Org Admin)."""

    allowed_roles = (ROLE_ADMIN,)


class IsResearchAnalyst(HasRole):
    """Restrict access to RESEARCH_ANALYST or ADMIN users."""

    allowed_roles = (ROLE_ADMIN, ROLE_RESEARCH_ANALYST)


class IsSupportRole(HasRole):
    """Restrict access to SUPPORT or ADMIN users."""

    allowed_roles = (ROLE_ADMIN, ROLE_SUPPORT)


class IsAdminOrResearchAnalyst(HasRole):
    """Allow ADMIN and RESEARCH_ANALYST roles (e.g. recommendation management)."""

    allowed_roles = (ROLE_ADMIN, ROLE_RESEARCH_ANALYST)


class IsAdminOrSupport(HasRole):
    """Allow ADMIN and SUPPORT roles (e.g. user/order support monitoring)."""

    allowed_roles = (ROLE_ADMIN, ROLE_SUPPORT)


class IsOwnerOrAdmin(IsVerifiedUser):
    """
    Object-level permission allowing access to the resource owner or a Platform Super Admin.
    """

    message = "You do not have permission to access this resource."

    def has_object_permission(self, request, view, obj) -> bool:
        if is_platform_super_admin(request.user):
            return True
        if hasattr(obj, "user_id"):
            return obj.user_id == request.user.id
        if hasattr(obj, "user"):
            return obj.user == request.user
        return obj == request.user


class IsOwnerReadOnlyOrAdmin(IsOwnerOrAdmin):
    """Allow read access to resource owners and full access to Platform Super Admin."""

    def has_object_permission(self, request, view, obj) -> bool:
        if is_platform_super_admin(request.user):
            return True
        if request.method in SAFE_METHODS:
            return super().has_object_permission(request, view, obj)
        return False
