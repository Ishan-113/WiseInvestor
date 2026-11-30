"""Role-Based Access Control (RBAC) and object-level DRF permissions."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

ROLE_ADMIN = "ADMIN"
ROLE_RESEARCH_ANALYST = "RESEARCH_ANALYST"
ROLE_SUPPORT = "SUPPORT"
ROLE_USER = "USER"

ALL_ROLES = (
    ROLE_ADMIN,
    ROLE_RESEARCH_ANALYST,
    ROLE_SUPPORT,
    ROLE_USER,
)


def get_user_roles(user) -> set[str]:
    """Return and cache the user's assigned role names on the user object."""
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
        role_names.add(ROLE_ADMIN)

    user._cached_role_names = role_names
    return role_names


def clear_user_role_cache(user) -> None:
    """Clear per-instance cached roles after role assignment/revocation."""
    if hasattr(user, "_cached_role_names"):
        delattr(user, "_cached_role_names")


def user_has_any_role(user, *allowed_roles: str) -> bool:
    """Return True if the authenticated user holds at least one allowed role."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(get_user_roles(user) & set(allowed_roles))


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


class HasRole(IsVerifiedUser):
    """Base permission requiring the verified user to possess one of `allowed_roles`."""

    allowed_roles: tuple[str, ...] = ()
    message = "You do not have the required role to perform this action."

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        roles = getattr(view, "allowed_roles", self.allowed_roles)
        return user_has_any_role(request.user, *roles)


class IsAdminRole(HasRole):
    """Restrict access strictly to ADMIN users."""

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
    Object-level permission allowing access to the resource owner or an ADMIN.
    Supports models with a `user_id`/`user` attribute or `User` instances directly.
    """

    message = "You do not have permission to access this resource."

    def has_object_permission(self, request, view, obj) -> bool:
        if user_has_any_role(request.user, ROLE_ADMIN):
            return True
        if hasattr(obj, "user_id"):
            return obj.user_id == request.user.id
        if hasattr(obj, "user"):
            return obj.user == request.user
        return obj == request.user


class IsOwnerReadOnlyOrAdmin(IsOwnerOrAdmin):
    """Allow read access to resource owners and full access to ADMIN."""

    def has_object_permission(self, request, view, obj) -> bool:
        if user_has_any_role(request.user, ROLE_ADMIN):
            return True
        if request.method in SAFE_METHODS:
            return super().has_object_permission(request, view, obj)
        return False
