"""Django admin configuration for accounts and RBAC."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import Role, User, UserRole
from apps.organizations.models import OrganizationMembership
from common.permissions import is_platform_super_admin


class UserRoleInline(admin.TabularInline):
    model = UserRole
    fk_name = "user"
    extra = 0
    autocomplete_fields = ["role", "assigned_by"]

    def has_view_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_view_permission(
            request, obj
        )

    def has_add_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_add_permission(
            request, obj
        )

    def has_change_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_change_permission(
            request, obj
        )

    def has_delete_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_delete_permission(
            request, obj
        )


class OrganizationMembershipInline(admin.TabularInline):
    model = OrganizationMembership
    fk_name = "user"
    extra = 0
    fields = ["organization", "role", "is_active", "is_default", "invited_by"]
    autocomplete_fields = ["organization", "role", "invited_by"]

    def has_view_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_view_permission(
            request, obj
        )

    def has_add_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_add_permission(
            request, obj
        )

    def has_change_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_change_permission(
            request, obj
        )

    def has_delete_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_delete_permission(
            request, obj
        )


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ["-created_at"]
    list_display = [
        "id",
        "email",
        "first_name",
        "last_name",
        "rbac_roles",
        "organizations_summary",
        "auth_provider",
        "is_verified",
        "is_active",
        "is_staff",
        "created_at",
    ]
    list_filter = ["is_verified", "is_active", "is_staff", "auth_provider"]
    search_fields = ["email", "first_name", "last_name", "mobile"]
    readonly_fields = [
        "rbac_roles",
        "organizations_summary",
        "created_at",
        "updated_at",
        "last_login",
    ]
    inlines = [UserRoleInline, OrganizationMembershipInline]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .prefetch_related(
                "user_roles__role",
                "organization_memberships__organization",
                "organization_memberships__role",
            )
        )

    def get_list_display(self, request):
        display = list(super().get_list_display(request))
        if not is_platform_super_admin(request.user):
            display = [
                field
                for field in display
                if field not in {"rbac_roles", "organizations_summary"}
            ]
        return display

    def get_fieldsets(self, request, obj=None):
        if obj is None:
            return super().get_fieldsets(request, obj)
        if is_platform_super_admin(request.user):
            return self.fieldsets
        hidden = {"rbac_roles", "organizations_summary"}
        return tuple(
            (name, {**opts, "fields": tuple(f for f in opts["fields"] if f not in hidden)})
            for name, opts in self.fieldsets
        )

    @admin.display(description="Global Roles")
    def rbac_roles(self, obj):
        role_names = obj.get_role_names()
        return ", ".join(role_names) if role_names else "-"

    @admin.display(description="Organization Memberships")
    def organizations_summary(self, obj):
        memberships = list(obj.organization_memberships.all())
        if memberships:
            parts = []
            for m in memberships:
                status_label = "Active" if m.is_active else "Inactive"
                default_suffix = " (Default)" if m.is_default else ""
                parts.append(
                    f"{m.organization.name} ({m.organization.code}) — "
                    f"{m.role.role_name} [{status_label}]{default_suffix}"
                )
            return "; ".join(parts)
        if is_platform_super_admin(obj):
            return "Platform Super Admin (Global)"
        return "-"

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Personal Info",
            {"fields": ("first_name", "last_name", "mobile", "auth_provider", "google_sub")},
        ),
        (
            "Status & Permissions",
            {
                "fields": (
                    "rbac_roles",
                    "organizations_summary",
                    "is_verified",
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Timestamps", {"fields": ("last_login", "created_at", "updated_at")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "last_name",
                    "password1",
                    "password2",
                    "is_verified",
                    "is_active",
                    "is_staff",
                ),
            },
        ),
    )


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ["id", "role_name", "description", "created_at"]
    search_fields = ["role_name"]


@admin.register(UserRole)
class UserRoleAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "role", "assigned_by", "created_at"]
    list_filter = ["role"]
    search_fields = ["user__email", "role__role_name"]
    autocomplete_fields = ["user", "role", "assigned_by"]

    def has_module_permission(self, request):
        return is_platform_super_admin(request.user) and super().has_module_permission(
            request
        )

    def has_view_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_view_permission(
            request, obj
        )

    def has_add_permission(self, request):
        return is_platform_super_admin(request.user) and super().has_add_permission(
            request
        )

    def has_change_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_change_permission(
            request, obj
        )

    def has_delete_permission(self, request, obj=None):
        return is_platform_super_admin(request.user) and super().has_delete_permission(
            request, obj
        )
