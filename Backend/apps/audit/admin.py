"""Admin registrations for audit logs."""
from django.contrib import admin

from apps.audit.models import AdminAuditLog, UserActivityLog
from apps.organizations.admin_mixins import TenantAdminMixin


@admin.register(AdminAuditLog)
class AdminAuditLogAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = [
        "id",
        "organization",
        "actor",
        "action",
        "entity_type",
        "entity_id",
        "created_at",
    ]
    list_filter = ["organization", "action", "entity_type"]
    search_fields = ["actor__email", "action", "entity_type", "entity_id"]


admin.site.register(UserActivityLog)
