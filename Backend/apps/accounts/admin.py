"""Django admin configuration for accounts and RBAC."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import Role, User, UserRole
from apps.organizations.models import OrganizationMembership


class UserRoleInline(admin.TabularInline):
    model = UserRole
    fk_name = "user"
    extra = 0
    autocomplete_fields = ["role", "assigned_by"]


class OrganizationMembershipInline(admin.TabularInline):
    model = OrganizationMembership
    fk_name = "user"
    extra = 0
    autocomplete_fields = ["organization", "role", "invited_by"]


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ["-created_at"]
    list_display = [
        "id",
        "email",
        "first_name",
        "last_name",
        "organizations_summary",
        "auth_provider",
        "is_verified",
        "is_active",
        "is_staff",
        "created_at",
    ]
    list_filter = ["is_verified", "is_active", "is_staff", "auth_provider"]
    search_fields = ["email", "first_name", "last_name", "mobile"]
    readonly_fields = ["created_at", "updated_at", "last_login"]
    inlines = [UserRoleInline, OrganizationMembershipInline]

    @admin.display(description="Organizations & Roles")
    def organizations_summary(self, obj):
        memberships = obj.organization_memberships.select_related(
            "organization", "role"
        ).all()
        if memberships:
            return ", ".join(
                f"{m.organization.code}: {m.role.role_name}" for m in memberships
            )
        if obj.is_superuser:
            return "SUPER_ADMIN (Global)"
        return "—"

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
