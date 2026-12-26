"""Read-only, tenant-scoped admin registrations for audit logs."""
from django.contrib import admin

from apps.audit.models import AdminAuditLog, UserActivityLog
from apps.organizations.models import OrganizationMembership
from apps.organizations.portal_utils import user_has_any_perm
from common.permissions import ORG_STAFF_ROLES, is_platform_super_admin


class ReadOnlyAuditAdmin(admin.ModelAdmin):
    """Audit records are written by services, not by native admin."""

    actions = None

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AdminAuditLog)
class AdminAuditLogAdmin(ReadOnlyAuditAdmin):
    list_display = [
        "id",
        "organization",
        "actor",
        "action",
        "entity_type",
        "entity_id",
        "created_at",
    ]
    list_filter = [
        ("organization", admin.RelatedOnlyFieldListFilter),
        "action",
        "entity_type",
    ]
    search_fields = ["actor__email", "action", "entity_type", "entity_id"]

    def _allowed_organization_ids(self, request):
        if not getattr(request.user, "is_authenticated", False):
            return []
        memberships = OrganizationMembership.objects.filter(
            user=request.user,
            is_active=True,
            organization__is_active=True,
            role__role_name__in=ORG_STAFF_ROLES,
        ).select_related("organization", "role")
        return [
            membership.organization_id
            for membership in memberships
            if user_has_any_perm(
                request.user, ("audit.view_adminauditlog",), membership=membership
            )
        ]

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if is_platform_super_admin(request.user):
            return queryset
        return queryset.filter(organization_id__in=self._allowed_organization_ids(request))

    def has_view_permission(self, request, obj=None):
        if is_platform_super_admin(request.user):
            return True
        org_ids = self._allowed_organization_ids(request)
        return bool(org_ids) if obj is None else obj.organization_id in org_ids


@admin.register(UserActivityLog)
class UserActivityLogAdmin(ReadOnlyAuditAdmin):
    """Activity records have no event-level tenant provenance."""

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if self.has_view_permission(request) else queryset.none()

    def has_view_permission(self, request, obj=None):
        return is_platform_super_admin(request.user)
