"""Admin registrations for configuration models."""
from django.contrib import admin

from apps.configuration.models import (
    RiskDisclosure,
    SystemSetting,
    UserDisclosureAcceptance,
)
from apps.organizations.admin_mixins import TenantAdminMixin


@admin.register(SystemSetting)
class SystemSettingAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ["id", "organization", "setting_key", "updated_by", "updated_at"]
    list_filter = ["organization"]
    search_fields = ["setting_key", "organization__name", "organization__code"]


@admin.register(RiskDisclosure)
class RiskDisclosureAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ["id", "organization", "version", "title", "effective_from", "is_active"]
    list_filter = ["organization", "is_active"]
    search_fields = ["version", "title", "organization__name"]

    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return (
                "organization",
                "version",
                "title",
                "content",
                "document_reference",
                "effective_from",
                "created_at",
            )
        return ("created_at",)

    def has_delete_permission(self, request, obj=None):
        if obj is not None:
            return False
        return super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        from django.core.exceptions import PermissionDenied

        raise PermissionDenied("Risk disclosure history cannot be deleted.")


@admin.register(UserDisclosureAcceptance)
class UserDisclosureAcceptanceAdmin(admin.ModelAdmin):
    list_display = ["user", "disclosure", "accepted_at"]
    list_filter = ["disclosure", "accepted_at"]
    search_fields = ["user__email", "disclosure__version"]
    readonly_fields = ["user", "disclosure", "accepted_at", "acceptance_context"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
