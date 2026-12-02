"""Django admin configuration for Organizations and Memberships."""
from django import forms
from django.contrib import admin
from django.utils.html import format_html
from django.utils.text import slugify

from apps.accounts.models import Role
from apps.organizations.admin_mixins import (
    TenantAdminMixin,
    format_organization_admins,
    get_admin_staff_org_ids,
)
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import (
    _get_or_create_org_user,
    add_or_update_member,
    provision_default_brokers_for_organization,
)
from common.permissions import (
    ROLE_ADMIN,
    ROLE_RESEARCH_ANALYST,
    ROLE_SUPPORT,
    is_platform_super_admin,
)


class OrganizationMembershipInline(admin.TabularInline):
    model = OrganizationMembership
    fk_name = "organization"
    extra = 0
    autocomplete_fields = ["user", "role", "invited_by"]


class OrganizationAdminForm(forms.ModelForm):
    admin_email = forms.EmailField(
        required=False,
        label="Dedicated Admin Email",
        help_text="Existing user email or new admin email to assign/create as this organization's ADMIN.",
    )
    admin_first_name = forms.CharField(
        required=False,
        max_length=100,
        label="Admin First Name (for new user)",
    )
    admin_last_name = forms.CharField(
        required=False,
        max_length=100,
        label="Admin Last Name (for new user)",
    )
    admin_password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        label="Admin Password (required if creating a new user)",
    )

    class Meta:
        model = Organization
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        name = (cleaned.get("name") or "").strip()
        slug = (cleaned.get("slug") or "").strip()
        if not slug and name:
            cleaned["slug"] = slugify(name)[:80] or "org"

        admin_email = (cleaned.get("admin_email") or "").strip()
        admin_password = cleaned.get("admin_password") or ""
        if admin_email:
            from apps.accounts.models import User

            if not User.objects.filter(email__iexact=admin_email).exists() and not admin_password:
                self.add_error(
                    "admin_password",
                    "Enter a password to create the new Organization Admin user.",
                )
        return cleaned


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    form = OrganizationAdminForm
    list_display = [
        "id",
        "name",
        "code",
        "slug",
        "organization_admins",
        "is_platform_org",
        "is_active",
        "quick_links",
        "created_at",
    ]
    list_filter = ["is_platform_org", "is_active"]
    search_fields = ["name", "code", "slug", "contact_email", "memberships__user__email"]
    readonly_fields = ["created_at", "updated_at"]
    prepopulated_fields = {"slug": ("name",)}
    inlines = [OrganizationMembershipInline]

    fieldsets = (
        (
            "Organization Details",
            {
                "fields": (
                    "name",
                    "code",
                    "slug",
                    "contact_email",
                    "description",
                    "is_active",
                    "is_platform_org",
                    "settings",
                )
            },
        ),
        (
            "Dedicated Organization Admin Account (Optional Quick Provision)",
            {
                "fields": (
                    "admin_email",
                    "admin_first_name",
                    "admin_last_name",
                    "admin_password",
                ),
                "description": (
                    "Assign or create an Organization Admin for this organization. "
                    "They will automatically get Django Admin & Org Portal access and default Brokers."
                ),
            },
        ),
        ("Metadata", {"fields": ("created_by", "created_at", "updated_at")}),
    )

    @admin.display(description="Organization Admin(s)")
    def organization_admins(self, obj):
        return format_organization_admins(obj)

    @admin.display(description="Open Pages")
    def quick_links(self, obj):
        return format_html(
            '<a class="wi-badge wi-badge-blue text-decoration-none me-1" href="/django-admin/organizations/organization/{}/change/">Edit Org</a>'
            '<a class="wi-badge wi-badge-purple text-decoration-none" href="/django-admin/brokers/broker/?organization__id__exact={}">Brokers</a>',
            obj.id,
            obj.id,
        )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_platform_super_admin(request.user):
            return qs
        return qs.filter(id__in=get_admin_staff_org_ids(request.user))

    def has_module_permission(self, request):
        if is_platform_super_admin(request.user):
            return True
        return bool(get_admin_staff_org_ids(request.user))

    def has_view_permission(self, request, obj=None):
        if is_platform_super_admin(request.user):
            return True
        if obj is not None:
            return obj.id in get_admin_staff_org_ids(request.user)
        return bool(get_admin_staff_org_ids(request.user))

    def has_change_permission(self, request, obj=None):
        if is_platform_super_admin(request.user):
            return True
        if obj is not None:
            return obj.id in get_admin_staff_org_ids(request.user)
        return bool(get_admin_staff_org_ids(request.user))

    def has_add_permission(self, request):
        return is_platform_super_admin(request.user)

    def has_delete_permission(self, request, obj=None):
        return is_platform_super_admin(request.user)

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user
        if obj.code:
            obj.code = obj.code.strip().upper()
        super().save_model(request, obj, form, change)

        admin_email = (form.cleaned_data.get("admin_email") or "").strip()
        if admin_email:
            admin_user, _ = _get_or_create_org_user(
                email=admin_email,
                password=form.cleaned_data.get("admin_password") or "",
                first_name=form.cleaned_data.get("admin_first_name")
                or f"{obj.name} Admin",
                last_name=form.cleaned_data.get("admin_last_name") or "",
                is_staff=True,
            )
            add_or_update_member(
                organization=obj,
                user=admin_user,
                role_name=Role.RoleName.ORG_ADMIN,
                invited_by=request.user,
                is_active=True,
                is_default=not OrganizationMembership.objects.filter(
                    user=admin_user, is_default=True
                ).exists(),
            )

        if not obj.is_platform_org:
            provision_default_brokers_for_organization(obj)

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for inst in instances:
            if isinstance(inst, OrganizationMembership):
                if inst.role and inst.role.role_name in (
                    Role.RoleName.ORG_ADMIN,
                    ROLE_ADMIN,
                    ROLE_RESEARCH_ANALYST,
                    ROLE_SUPPORT,
                ):
                    changed = []
                    if not inst.user.is_staff:
                        inst.user.is_staff = True
                        changed.append("is_staff")
                    if not inst.user.is_verified:
                        inst.user.is_verified = True
                        changed.append("is_verified")
                    if changed:
                        inst.user.save(update_fields=[*changed, "updated_at"])
                if not inst.invited_by_id:
                    inst.invited_by = request.user
            inst.save()
            if isinstance(inst, OrganizationMembership) and inst.is_active and inst.role:
                from apps.organizations.portal_utils import (
                    ROLE_GROUP_DEFAULT_PERMISSIONS,
                    ensure_role_group,
                )

                if inst.role.role_name in ROLE_GROUP_DEFAULT_PERMISSIONS:
                    inst.user.groups.add(ensure_role_group(inst.role.role_name))
        formset.save_m2m()
        for deleted in formset.deleted_objects:
            deleted.delete()


@admin.register(OrganizationMembership)
class OrganizationMembershipAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = [
        "id",
        "organization",
        "user",
        "role",
        "is_active",
        "is_default",
        "created_at",
    ]
    list_filter = ["organization", "role", "is_active", "is_default"]
    search_fields = ["organization__name", "organization__code", "user__email"]
    autocomplete_fields = ["organization", "user", "role", "invited_by"]

    def save_model(self, request, obj, form, change):
        if obj.role and obj.role.role_name in (
            Role.RoleName.ORG_ADMIN,
            ROLE_ADMIN,
            ROLE_RESEARCH_ANALYST,
            ROLE_SUPPORT,
        ):
            changed = []
            if not obj.user.is_staff:
                obj.user.is_staff = True
                changed.append("is_staff")
            if not obj.user.is_verified:
                obj.user.is_verified = True
                changed.append("is_verified")
            if changed:
                obj.user.save(update_fields=[*changed, "updated_at"])
        if not obj.invited_by_id:
            obj.invited_by = request.user
        super().save_model(request, obj, form, change)
