"""Admin registrations for broker models."""
from django.contrib import admin
from django.utils.html import format_html, format_html_join

from apps.brokers.models import (
    Broker,
    BrokerAuthSession,
    BrokerConnectionEvent,
    UserBrokerAccount,
)
from apps.organizations.admin_mixins import (
    TenantAdminMixin,
    get_admin_staff_org_ids,
)
from apps.organizations.models import OrganizationMembership
from common.permissions import ORG_ADMIN_ROLES, is_platform_super_admin


class OrganizationAdminUserFilter(admin.SimpleListFilter):
    """Dedicated filter bar listing Organization Admins for filtering brokers."""

    title = "Organization Admin"
    parameter_name = "org_admin"

    def lookups(self, request, model_admin):
        qs = OrganizationMembership.objects.filter(
            is_active=True,
            organization__is_active=True,
            role__role_name__in=ORG_ADMIN_ROLES,
        ).select_related("user", "organization")

        if not is_platform_super_admin(request.user):
            qs = qs.filter(organization_id__in=get_admin_staff_org_ids(request.user))

        selected_org_id = (request.GET.get("organization__id__exact") or "").strip()
        if selected_org_id.isdigit():
            qs = qs.filter(organization_id=int(selected_org_id))

        grouped: dict[int, tuple[str, list[str]]] = {}
        for mem in qs.order_by("user__email", "organization__code"):
            email, codes = grouped.get(mem.user_id, (mem.user.email, []))
            if mem.organization.code not in codes:
                codes.append(mem.organization.code)
            grouped[mem.user_id] = (email, codes)

        return [
            (str(uid), f"{email} ({', '.join(codes)})")
            for uid, (email, codes) in grouped.items()
        ]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(
                organization__memberships__user_id=self.value(),
                organization__memberships__role__role_name__in=ORG_ADMIN_ROLES,
                organization__memberships__is_active=True,
            ).distinct()
        return queryset


@admin.register(Broker)
class BrokerAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = [
        "id",
        "organization",
        "organization_admins",
        "broker_code",
        "broker_name",
        "connection_mode",
        "is_active",
        "is_public",
        "adapter_ready",
        "supports_orders",
        "supports_quotes",
        "org_portal_link",
    ]
    list_filter = [
        "organization",
        OrganizationAdminUserFilter,
        "connection_mode",
        "is_active",
        "is_public",
    ]
    search_fields = [
        "broker_code",
        "broker_name",
        "organization__name",
        "organization__code",
        "organization__memberships__user__email",
    ]
    autocomplete_fields = ["organization"]

    @admin.display(description="Organization Admin(s)")
    def organization_admins(self, obj):
        if obj.organization is None:
            return "—"
        admins = list(
            OrganizationMembership.objects.filter(
                organization=obj.organization,
                is_active=True,
                role__role_name__in=ORG_ADMIN_ROLES,
            )
            .select_related("user")
            .order_by("user__email")
        )
        if not admins:
            return "No admin assigned"
        return format_html_join(
            ", ",
            '<a href="?organization__id__exact={}&amp;org_admin={}" title="Filter brokers by {}">{}</a>',
            ((obj.organization_id, m.user_id, m.user.email, m.user.email) for m in admins),
        )

    @admin.display(description="Org Console")
    def org_portal_link(self, obj):
        if obj.organization_id is None:
            return "—"
        return format_html(
            '<a class="wi-badge wi-badge-blue text-decoration-none" href="/django-admin/organizations/organization/{}/change/">Open Org →</a>',
            obj.organization_id,
        )


@admin.register(UserBrokerAccount)
class UserBrokerAccountAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "user",
        "broker",
        "broker_client_id",
        "account_alias",
        "status",
        "is_primary",
        "sync_enabled",
        "last_sync_status",
        "last_authenticated_at",
    ]
    list_filter = [
        "broker",
        "status",
        "is_connected",
        "is_primary",
        "sync_enabled",
        "last_sync_status",
    ]
    search_fields = ["user__email", "broker_client_id", "account_alias"]
    readonly_fields = [
        "api_key_encrypted",
        "api_secret_encrypted",
        "credential_version",
        "credentials_configured_at",
        "access_token_encrypted",
        "refresh_token_encrypted",
        "status_changed_at",
        "last_error",
        "last_error_code",
        "last_sync_error",
    ]


@admin.register(BrokerConnectionEvent)
class BrokerConnectionEventAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "user",
        "user_broker_account",
        "organization",
        "event_type",
        "created_at",
    ]
    list_filter = ["event_type", "organization", "created_at"]
    search_fields = ["user__email", "user_broker_account__account_alias"]
    readonly_fields = [
        "user",
        "user_broker_account",
        "organization",
        "actor",
        "event_type",
        "detail",
        "ip_address",
        "created_at",
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BrokerAuthSession)
class BrokerAuthSessionAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "user_broker_account",
        "session_date",
        "authentication_status",
        "expires_at",
        "created_at",
    ]
    list_filter = ["authentication_status", "session_date"]
