"""Django admin configuration for Organizations and Memberships."""
from django import forms
from django.contrib import admin
from django.contrib.auth.password_validation import validate_password
from django.contrib.admin.utils import get_deleted_objects as admin_get_deleted_objects
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.text import slugify

from apps.accounts.models import Role
from apps.audit.services import log_admin_action
from apps.brokers.models import Broker
from apps.organizations.admin_mixins import (
    format_organization_admins,
    get_admin_staff_org_ids,
    get_org_admin_org_ids,
)
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services import (
    _get_or_create_org_user,
    add_or_update_member,
    generate_organization_code,
    provision_default_brokers_for_organization,
)
from common.permissions import (
    ORG_ADMIN_ROLES,
    ROLE_ADMIN,
    ROLE_RESEARCH_ANALYST,
    ROLE_SUPPORT,
    is_platform_super_admin,
)
from common.utilities import get_client_ip


# Tenant admins may manage these organization-scoped roles. Platform-wide
# SUPER_ADMIN/ADMIN are deliberately excluded: assigning ADMIN would sync a
# global ADMIN UserRole and make the member a platform super admin.
TENANT_MEMBERSHIP_ROLES = (
    Role.RoleName.ORG_ADMIN,
    Role.RoleName.ORG_MEMBER,
    Role.RoleName.RESEARCH_ANALYST,
    Role.RoleName.SUPPORT,
    Role.RoleName.USER,
)


class OrganizationMembershipInlineForm(forms.ModelForm):
    """Inline form with duplicate protection for organization memberships."""

    class Meta:
        model = OrganizationMembership
        fields = "__all__"

    def clean(self):
        cleaned_data = super().clean()
        user = cleaned_data.get("user")
        organization = self.instance.organization
        if user is not None and organization is not None and organization.pk:
            duplicates = OrganizationMembership.objects.filter(
                organization=organization,
                user=user,
            )
            if self.instance.pk:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                raise forms.ValidationError(
                    "This user is already a member of the selected organization."
                )
        return cleaned_data


class OrganizationMembershipInline(admin.TabularInline):
    model = OrganizationMembership
    form = OrganizationMembershipInlineForm
    fk_name = "organization"
    extra = 0
    autocomplete_fields = ["user", "invited_by"]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "role" and not is_platform_super_admin(request.user):
            kwargs["queryset"] = Role.objects.filter(
                role_name__in=TENANT_MEMBERSHIP_ROLES
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_delete_permission(self, request, obj=None):
        # Tenant admins deactivate memberships instead of deleting them.
        return is_platform_super_admin(request.user) and super().has_delete_permission(
            request, obj
        )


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
        help_texts = {
            "code": "Unique organization identifier used in admin tools and API records. "
                    "Keep it stable; the slug is used in portal URLs.",
        }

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

            from apps.accounts.identity import find_identity
            existing = find_identity(organization=self.instance, email__iexact=admin_email) if self.instance.pk else None
            if existing is None and not admin_password:
                self.add_error(
                    "admin_password",
                    "Enter a password to create the new Organization Admin user.",
                )
        return cleaned


class OrganizationCreateAdminForm(OrganizationAdminForm):
    """Match the Super Admin portal's new-organization requirements."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["code"].required = False
        self.fields["code"].help_text += " Leave blank to generate a unique code automatically."
        self.fields["admin_email"].required = True
        self.fields["admin_password"].required = True
        self.fields["admin_password"].label = "Initial Admin Password"
        self.fields["admin_password"].help_text = "Required for creation. Existing accounts retain their current password."

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("code"):
            cleaned["code"] = generate_organization_code(cleaned.get("slug") or cleaned.get("name") or "ORG")
        else:
            cleaned["code"] = cleaned["code"].strip().upper()
        password = cleaned.get("admin_password")
        if password:
            try:
                validate_password(password)
            except ValidationError as exc:
                self.add_error("admin_password", exc)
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
    readonly_fields = [
        "organization_portal_link",
        "user_landing_page_link",
        "research_analysts_section",
        "created_at",
        "updated_at",
    ]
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

    def get_form(self, request, obj=None, change=False, **kwargs):
        if obj is None:
            kwargs["form"] = OrganizationCreateAdminForm
        return super().get_form(request, obj, change, **kwargs)

    def get_fieldsets(self, request, obj=None):
        if obj is None:
            return [
                ("Organization Details", {"fields": ("name", "code", "slug", "contact_email")}),
                ("Initial Organization Admin Setup", {
                    "fields": ("admin_email", "admin_password", "admin_first_name", "admin_last_name"),
                    "description": "Enter the admin's email and initial password. Existing accounts keep their existing password.",
                }),
                ("Additional Details", {"fields": ("description", "is_active", "is_platform_org", "settings")}),
                ("Metadata", {"fields": ("created_by", "created_at", "updated_at")}),
            ]
        base = list(super().get_fieldsets(request, obj))
        if obj is not None:
            portal_section = (
                "Portal & Research Analysts",
                {
                    "fields": (
                        "organization_portal_link",
                        "user_landing_page_link",
                        "research_analysts_section",
                    )
                },
            )
            return [base[0], portal_section, *base[1:]]
        return base

    @admin.display(description="Admin Workspace URL")
    def organization_portal_link(self, obj):
        if not obj or not obj.pk:
            return "Save organization to generate portal URL."
        portal_path = reverse("org_portal:landing", kwargs={"organization_slug": obj.slug})
        return format_html(
            '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">'
            '<input type="text" readonly value="{}" '
            'style="min-width:280px;padding:4px 8px;font-family:monospace;">'
            '<button type="button" class="button" '
            "onclick=\"var inp=this.previousElementSibling;var v=window.location.origin+inp.value;"
            "if(navigator.clipboard&&navigator.clipboard.writeText){{navigator.clipboard.writeText(v);}}"
            "else{{inp.select();document.execCommand('copy');}}\">Copy URL</button>"
            '<a class="button" href="{}" target="_blank" rel="noopener">Open Admin Workspace</a>'
            "</div>",
            portal_path,
            portal_path,
        )

    @admin.display(description="User landing page URL")
    def user_landing_page_link(self, obj):
        if not obj or not obj.pk:
            return "Save organization to generate public landing URL."
        if not obj.is_active or obj.is_platform_org:
            return "Public investor portal is unavailable."
        from apps.organizations.portal_utils import build_user_landing_url

        url = build_user_landing_url(None, obj)
        return format_html(
            '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">'
            '<input type="text" readonly value="{}" '
            'style="min-width:280px;padding:4px 8px;font-family:monospace;">'
            '<button type="button" class="button" '
            "onclick=\"var inp=this.previousElementSibling;if(navigator.clipboard&&navigator.clipboard.writeText){{navigator.clipboard.writeText(inp.value);}}"
            "else{{inp.select();document.execCommand('copy');}}\">Copy URL</button>"
            '<a class="button" href="{}" target="_blank" rel="noopener noreferrer">Open Portal</a>'
            "</div>",
            url,
            url,
        )

    @admin.display(description="Research Analysts")
    def research_analysts_section(self, obj):
        if not obj or not obj.pk:
            return "Save organization to manage Research Analysts."
        from apps.organizations.portal_utils import get_active_org_research_analysts

        analysts = get_active_org_research_analysts(obj)
        directory_path = reverse(
            "org_portal:analyst_list", kwargs={"organization_slug": obj.slug}
        )
        if not analysts:
            return format_html(
                '<span style="color:#64748b;">No active, verified Research Analysts in this organization.</span> '
                '<a href="{}" target="_blank" rel="noopener">Open Directory</a>',
                directory_path,
            )

        rows_html = format_html_join(
            "",
            '<tr>'
            '<td style="padding:6px 10px;font-weight:600;">{}</td>'
            '<td style="padding:6px 10px;">'
            '<input type="text" readonly value="{}" '
            'style="min-width:340px;padding:4px 8px;font-family:monospace;">'
            "</td>"
            '<td style="padding:6px 10px;white-space:nowrap;">'
            '<button type="button" class="button" '
            "onclick=\"var inp=this.parentElement.previousElementSibling.querySelector('input');"
            "var v=window.location.origin+inp.value;"
            "if(navigator.clipboard&&navigator.clipboard.writeText){{navigator.clipboard.writeText(v);}}"
            "else{{inp.select();document.execCommand('copy');}}\">Copy URL</button> "
            '<a class="button" href="{}" target="_blank" rel="noopener">Open Profile</a>'
            "</td>"
            "</tr>",
            (
                (a["display_name"], a["profile_path"], a["profile_path"])
                for a in analysts
            ),
        )
        return format_html(
            '<div style="margin-bottom:6px;">'
            '<a href="{}" target="_blank" rel="noopener">Open Organization Analysts Directory</a>'
            "</div>"
            '<table style="border-collapse:collapse;width:100%;">'
            '<thead><tr>'
            '<th style="text-align:left;padding:6px 10px;">Researcher</th>'
            '<th style="text-align:left;padding:6px 10px;">Public Profile URL</th>'
            '<th style="text-align:left;padding:6px 10px;">Actions</th>'
            "</tr></thead>"
            "<tbody>{}</tbody>"
            "</table>",
            directory_path,
            rows_html,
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
                organization=obj, email=admin_email,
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

    def _org_delete_snapshot(self, obj: Organization) -> dict:
        return {
            "id": obj.id,
            "name": obj.name,
            "code": obj.code,
            "slug": obj.slug,
            "is_platform_org": obj.is_platform_org,
            "broker_ids": list(
                Broker.objects.filter(organization_id=obj.id).values_list("id", flat=True)
            ),
            "member_count": OrganizationMembership.objects.filter(
                organization_id=obj.id
            ).count(),
        }

    def get_deleted_objects(self, objs, request):
        to_delete, model_count, perms_needed, protected = super().get_deleted_objects(
            objs, request
        )
        obj_list = list(objs)
        if obj_list:
            if OrganizationMembership.objects.filter(organization__in=obj_list).exists():
                to_delete.append("Exclusive member accounts will also be removed after successful deletion unless protected history requires retention. Shared and platform accounts are preserved.")
            org_brokers = list(Broker.objects.filter(organization__in=obj_list))
            if org_brokers:
                b_to_delete, b_model_count, b_perms_needed, b_protected = (
                    admin_get_deleted_objects(org_brokers, request, self.admin_site)
                )
                to_delete.extend(b_to_delete)
                for label, count in b_model_count.items():
                    model_count[label] = model_count.get(label, 0) + count
                perms_needed.update(b_perms_needed)
                protected.extend(b_protected)
        return to_delete, model_count, perms_needed, protected

    def delete_model(self, request, obj):
        snapshot = self._org_delete_snapshot(obj)
        with transaction.atomic():
            super().delete_model(request, obj)
            log_admin_action(
                actor=request.user,
                organization=None,
                action="DJANGO_ADMIN_ORGANIZATION_DELETED",
                entity_type="Organization",
                entity_id=str(snapshot["id"]),
                before_data=snapshot,
                ip_address=get_client_ip(request),
            )

    def delete_queryset(self, request, queryset):
        snapshots = [self._org_delete_snapshot(obj) for obj in queryset]
        with transaction.atomic():
            super().delete_queryset(request, queryset)
            ip_address = get_client_ip(request)
            for snapshot in snapshots:
                log_admin_action(
                    actor=request.user,
                    organization=None,
                    action="DJANGO_ADMIN_ORGANIZATION_DELETED",
                    entity_type="Organization",
                    entity_id=str(snapshot["id"]),
                    before_data=snapshot,
                    ip_address=ip_address,
                )

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for inst in instances:
            if isinstance(inst, OrganizationMembership):
                if not is_platform_super_admin(request.user):
                    if inst.organization_id != form.instance.id:
                        raise PermissionDenied(
                            "You can only manage memberships in your own organization."
                        )
                    if inst.pk:
                        previous = OrganizationMembership.objects.get(pk=inst.pk)
                        if (
                            previous.role_id is None
                            or previous.role.role_name not in TENANT_MEMBERSHIP_ROLES
                        ):
                            raise PermissionDenied(
                                "You cannot modify this membership."
                            )
                        if (
                            previous.role.role_name in ORG_ADMIN_ROLES
                            and previous.is_active
                            and (
                                not inst.is_active
                                or inst.role is None
                                or inst.role.role_name not in ORG_ADMIN_ROLES
                            )
                            and not _has_other_active_org_admin(
                                inst.organization_id, inst.pk
                            )
                        ):
                            raise PermissionDenied(
                                "Cannot remove or deactivate the last active "
                                "organization admin."
                            )
                    if (
                        inst.role
                        and inst.role.role_name not in TENANT_MEMBERSHIP_ROLES
                    ):
                        raise PermissionDenied("You cannot assign this role.")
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
            if not is_platform_super_admin(request.user):
                raise PermissionDenied("You cannot delete memberships.")
            deleted.delete()


def _has_other_active_org_admin(organization_id, exclude_pk) -> bool:
    """Return True when another active organization admin exists for the org."""
    return (
        OrganizationMembership.objects.filter(
            organization_id=organization_id,
            role__role_name__in=ORG_ADMIN_ROLES,
            is_active=True,
        )
        .exclude(pk=exclude_pk)
        .exists()
    )


class TenantOrganizationMembershipFilter(admin.SimpleListFilter):
    """Organization filter that only exposes organizations the actor may manage."""

    title = "organization"
    parameter_name = "organization"

    def lookups(self, request, model_admin):
        if is_platform_super_admin(request.user):
            organizations = Organization.objects.all()
        else:
            organizations = Organization.objects.filter(
                id__in=get_org_admin_org_ids(request.user)
            )
        return [
            (organization.id, str(organization))
            for organization in organizations.order_by("name", "id")
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if value and value.isdigit():
            return queryset.filter(organization_id=value)
        return queryset


class TenantMembershipRoleFilter(admin.SimpleListFilter):
    """Role filter that hides platform-only roles from tenant admins."""

    title = "role"
    parameter_name = "role"

    def lookups(self, request, model_admin):
        if is_platform_super_admin(request.user):
            roles = Role.objects.all()
        else:
            roles = Role.objects.filter(role_name__in=TENANT_MEMBERSHIP_ROLES)
        return [
            (role.id, role.role_name) for role in roles.order_by("role_name")
        ]

    def queryset(self, request, queryset):
        value = self.value()
        if value and value.isdigit():
            return queryset.filter(role_id=value)
        return queryset


class OrganizationMembershipAdminForm(forms.ModelForm):
    """Validate tenant boundaries before a membership is persisted."""

    class Meta:
        model = OrganizationMembership
        fields = "__all__"

    def __init__(self, *args, actor=None, **kwargs):
        self.actor = actor
        self.is_platform_admin = actor is None or is_platform_super_admin(actor)
        super().__init__(*args, **kwargs)
        if self.is_platform_admin:
            return
        self.fields["role"].queryset = Role.objects.filter(
            role_name__in=TENANT_MEMBERSHIP_ROLES
        )
        allowed_org_ids = get_org_admin_org_ids(actor)
        if self.instance.pk or len(allowed_org_ids) == 1:
            self.fields["organization"].disabled = True
            if not self.instance.pk and allowed_org_ids:
                self.initial["organization"] = allowed_org_ids[0]

    def _selected_organization(self, cleaned_data):
        organization = cleaned_data.get("organization")
        if organization is None and self.instance.pk:
            organization = self.instance.organization
        if (
            organization is None
            and not self.instance.pk
            and not self.is_platform_admin
        ):
            org_ids = get_org_admin_org_ids(self.actor)
            if len(org_ids) == 1:
                organization = Organization.objects.filter(pk=org_ids[0]).first()
        return organization

    def clean(self):
        cleaned_data = super().clean()
        organization = self._selected_organization(cleaned_data)
        user = cleaned_data.get("user")
        role = cleaned_data.get("role")

        if organization is not None and user is not None:
            duplicates = OrganizationMembership.objects.filter(
                organization=organization,
                user=user,
            )
            if self.instance.pk:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                raise forms.ValidationError(
                    "This user is already a member of the selected organization."
                )

        if self.is_platform_admin:
            return cleaned_data

        allowed_org_ids = set(get_org_admin_org_ids(self.actor))
        if organization is None:
            self.add_error(
                "organization",
                "Select one of the organizations you administer.",
            )
        elif organization.id not in allowed_org_ids:
            self.add_error(
                "organization",
                "You can only manage memberships in your own organization.",
            )

        if self.instance.pk:
            if (
                organization is not None
                and organization.id != self.instance.organization_id
            ):
                self.add_error(
                    "organization",
                    "You cannot change the organization of an existing membership.",
                )

            previous_role = self.instance.role
            new_is_active = cleaned_data.get("is_active", False)
            removing_admin = bool(
                previous_role
                and previous_role.role_name in ORG_ADMIN_ROLES
                and self.instance.is_active
                and (
                    not new_is_active
                    or role is None
                    or role.role_name not in ORG_ADMIN_ROLES
                )
            )
            if removing_admin and not _has_other_active_org_admin(
                self.instance.organization_id, self.instance.pk
            ):
                raise forms.ValidationError(
                    "Cannot remove or deactivate the last active organization admin."
                )

        if role is not None and role.role_name not in TENANT_MEMBERSHIP_ROLES:
            self.add_error("role", "You cannot assign this role.")
        return cleaned_data


@admin.register(OrganizationMembership)
class OrganizationMembershipAdmin(admin.ModelAdmin):
    form = OrganizationMembershipAdminForm
    list_display = [
        "id",
        "user_email",
        "user_name",
        "organization",
        "role",
        "signup_plan",
        "is_active",
        "is_default",
        "created_at",
    ]
    list_filter = [
        TenantOrganizationMembershipFilter,
        TenantMembershipRoleFilter,
        "is_active",
        "is_default",
    ]
    search_fields = [
        "user__email",
        "user__first_name",
        "user__last_name",
        "organization__name",
        "organization__code",
        "organization__slug",
    ]
    ordering = ("organization__name", "user__email")
    list_select_related = ("organization", "user", "role")
    autocomplete_fields = ["organization", "user", "invited_by"]
    readonly_fields = ["signup_plan", "created_at", "updated_at"]
    fieldsets = (
        ("Membership", {"fields": ("organization", "user", "role")}),
        ("Status", {"fields": ("is_active", "is_default", "invited_by", "signup_plan")}),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )

    @admin.display(description="User", ordering="user__email")
    def user_email(self, obj):
        return obj.user.email

    @admin.display(description="Name", ordering="user__first_name")
    def user_name(self, obj):
        return obj.user.full_name or "—"

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if is_platform_super_admin(request.user):
            return queryset
        return queryset.filter(
            organization_id__in=get_org_admin_org_ids(request.user),
            role__role_name__in=TENANT_MEMBERSHIP_ROLES,
        )

    def get_autocomplete_fields(self, request):
        fields = list(self.autocomplete_fields)
        if not is_platform_super_admin(request.user):
            fields = [field for field in fields if field != "organization"]
        return fields

    def get_form(self, request, obj=None, change=False, **kwargs):
        base_form = super().get_form(request, obj, change=change, **kwargs)
        actor = request.user

        class ActorScopedForm(base_form):
            def __init__(self, *args, **inner_kwargs):
                inner_kwargs["actor"] = actor
                super().__init__(*args, **inner_kwargs)

        return ActorScopedForm

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not is_platform_super_admin(request.user):
            if db_field.name == "organization":
                kwargs["queryset"] = Organization.objects.filter(
                    id__in=get_org_admin_org_ids(request.user),
                    is_active=True,
                )
            elif db_field.name == "role":
                kwargs["queryset"] = Role.objects.filter(
                    role_name__in=TENANT_MEMBERSHIP_ROLES
                )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        if not is_platform_super_admin(request.user):
            org_ids = get_org_admin_org_ids(request.user)
            if len(org_ids) == 1:
                initial.setdefault("organization", org_ids[0])
        return initial

    def has_module_permission(self, request):
        if is_platform_super_admin(request.user):
            return super().has_module_permission(request)
        return bool(
            get_org_admin_org_ids(request.user)
            and request.user.has_perm(
                "organizations.view_organizationmembership"
            )
        )

    def has_view_permission(self, request, obj=None):
        if is_platform_super_admin(request.user):
            return super().has_view_permission(request, obj=obj)
        if not request.user.has_perm("organizations.view_organizationmembership"):
            return False
        org_ids = set(get_org_admin_org_ids(request.user))
        if not org_ids:
            return False
        if obj is None:
            return True
        return (
            obj.organization_id in org_ids
            and obj.role_id is not None
            and obj.role.role_name in TENANT_MEMBERSHIP_ROLES
        )

    def has_add_permission(self, request):
        if is_platform_super_admin(request.user):
            return super().has_add_permission(request)
        return bool(
            get_org_admin_org_ids(request.user)
            and request.user.has_perm(
                "organizations.add_organizationmembership"
            )
        )

    def has_change_permission(self, request, obj=None):
        if is_platform_super_admin(request.user):
            return super().has_change_permission(request, obj=obj)
        if not request.user.has_perm("organizations.change_organizationmembership"):
            return False
        org_ids = set(get_org_admin_org_ids(request.user))
        if not org_ids:
            return False
        if obj is None:
            return True
        return (
            obj.organization_id in org_ids
            and obj.role_id is not None
            and obj.role.role_name in TENANT_MEMBERSHIP_ROLES
        )

    def has_delete_permission(self, request, obj=None):
        if is_platform_super_admin(request.user):
            return super().has_delete_permission(request, obj=obj)
        # Tenant admins deactivate memberships instead of deleting them.
        return False

    def save_model(self, request, obj, form, change):
        if not is_platform_super_admin(request.user):
            org_ids = set(get_org_admin_org_ids(request.user))
            if change:
                previous = OrganizationMembership.objects.select_related(
                    "role"
                ).get(pk=obj.pk)
                if previous.organization_id != obj.organization_id:
                    raise PermissionDenied(
                        "You cannot change the organization of an existing membership."
                    )
                if previous.role.role_name not in TENANT_MEMBERSHIP_ROLES:
                    raise PermissionDenied("You cannot modify this membership.")
            if obj.organization_id is None:
                if len(org_ids) == 1:
                    obj.organization_id = next(iter(org_ids))
                else:
                    raise PermissionDenied(
                        "Select one of the organizations you administer."
                    )
            if obj.organization_id not in org_ids:
                raise PermissionDenied(
                    "You can only manage memberships in your own organization."
                )
            if (
                not obj.role_id
                or obj.role.role_name not in TENANT_MEMBERSHIP_ROLES
            ):
                raise PermissionDenied("You cannot assign this role.")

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
