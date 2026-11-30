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


admin.site.register(UserDisclosureAcceptance)
