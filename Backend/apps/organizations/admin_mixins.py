"""Django Admin mixin for multi-tenant organization isolation in `/django-admin/`."""
from apps.organizations.models import Organization, OrganizationMembership
from common.permissions import ORG_ADMIN_ROLES, ORG_STAFF_ROLES, is_platform_super_admin


def get_admin_staff_org_ids(user) -> list[int]:
    """Return organization IDs where `user` holds an active staff role."""
    if not user or not getattr(user, "is_authenticated", False):
        return []
    return list(
        OrganizationMembership.objects.filter(
            user=user,
            is_active=True,
            organization__is_active=True,
            role__role_name__in=ORG_STAFF_ROLES,
        ).values_list("organization_id", flat=True)
    )


def get_org_admin_org_ids(user) -> list[int]:
    """Return organization IDs where `user` holds an active ORG_ADMIN/ADMIN role.

    This is intentionally narrower than `get_admin_staff_org_ids`: membership
    management must not be available to RESEARCH_ANALYST/SUPPORT staff members.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return []
    return list(
        OrganizationMembership.objects.filter(
            user=user,
            is_active=True,
            organization__is_active=True,
            role__role_name__in=ORG_ADMIN_ROLES,
        )
        .order_by("organization_id")
        .values_list("organization_id", flat=True)
        .distinct()
    )


def format_organization_admins(org) -> str:
    """Return a readable comma-separated list of active ORG_ADMIN/ADMIN emails for `org`."""
    if org is None:
        return "—"
    emails = list(
        OrganizationMembership.objects.filter(
            organization=org,
            is_active=True,
            role__role_name__in=ORG_ADMIN_ROLES,
        )
        .select_related("user")
        .values_list("user__email", flat=True)
    )
    return ", ".join(emails) if emails else "No admin assigned"


class TenantAdminMixin:
    """
    Scopes Django Admin modules, querysets, FK dropdowns, and object permissions to the
    logged-in staff user's organizations unless they are a Platform Super Admin.
    """

    organization_field = "organization"

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_platform_super_admin(request.user):
            return qs
        org_ids = get_admin_staff_org_ids(request.user)
        return qs.filter(**{f"{self.organization_field}_id__in": org_ids})

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == self.organization_field and not is_platform_super_admin(request.user):
            org_ids = get_admin_staff_org_ids(request.user)
            kwargs["queryset"] = Organization.objects.filter(id__in=org_ids, is_active=True)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not is_platform_super_admin(request.user) and not getattr(
            obj, f"{self.organization_field}_id", None
        ):
            org_ids = get_admin_staff_org_ids(request.user)
            if len(org_ids) == 1:
                setattr(obj, f"{self.organization_field}_id", org_ids[0])
        super().save_model(request, obj, form, change)

    def has_module_permission(self, request):
        if is_platform_super_admin(request.user):
            return True
        return bool(get_admin_staff_org_ids(request.user))

    def has_view_permission(self, request, obj=None):
        if is_platform_super_admin(request.user):
            return super().has_view_permission(request, obj=obj)
        if obj is not None:
            return getattr(obj, f"{self.organization_field}_id", None) in get_admin_staff_org_ids(
                request.user
            )
        return bool(get_admin_staff_org_ids(request.user))

    def has_add_permission(self, request):
        if is_platform_super_admin(request.user):
            return super().has_add_permission(request)
        return bool(get_admin_staff_org_ids(request.user))

    def has_change_permission(self, request, obj=None):
        if is_platform_super_admin(request.user):
            return super().has_change_permission(request, obj=obj)
        if obj is not None:
            return getattr(obj, f"{self.organization_field}_id", None) in get_admin_staff_org_ids(
                request.user
            )
        return bool(get_admin_staff_org_ids(request.user))

    def has_delete_permission(self, request, obj=None):
        if is_platform_super_admin(request.user):
            return super().has_delete_permission(request, obj=obj)
        if obj is not None:
            return getattr(obj, f"{self.organization_field}_id", None) in get_admin_staff_org_ids(
                request.user
            )
        return bool(get_admin_staff_org_ids(request.user))
