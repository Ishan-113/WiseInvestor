"""Template tags exposing Django Admin's registered app/model navigation and org admin filters."""
from django import template
from django.contrib import admin

from apps.organizations.admin_mixins import get_admin_staff_org_ids
from apps.organizations.models import Organization, OrganizationMembership
from common.permissions import ROLE_ADMIN, is_platform_super_admin

register = template.Library()


@register.simple_tag(takes_context=True)
def get_django_admin_apps(context):
    """Return the exact `admin.site.get_app_list(request)` for the current user."""
    request = context.get("request")
    if request is None or not getattr(request, "user", None) or not request.user.is_authenticated:
        return []
    return admin.site.get_app_list(request)


@register.simple_tag(takes_context=True)
def get_org_admin_filters(context):
    """Return active organization admin users + org codes for the Broker filter bar."""
    request = context.get("request")
    if request is None or not getattr(request, "user", None) or not request.user.is_authenticated:
        return []

    qs = OrganizationMembership.objects.filter(
        is_active=True,
        organization__is_active=True,
        role__role_name=ROLE_ADMIN,
    ).select_related("user", "organization")

    if not is_platform_super_admin(request.user):
        qs = qs.filter(organization_id__in=get_admin_staff_org_ids(request.user))

    grouped: dict[int, dict] = {}
    for mem in qs.order_by("user__email", "organization__code"):
        entry = grouped.setdefault(
            mem.user_id,
            {
                "user_id": str(mem.user_id),
                "email": mem.user.email,
                "orgs": [],
            },
        )
        if mem.organization.code not in entry["orgs"]:
            entry["orgs"].append(mem.organization.code)

    return [
        {
            "user_id": item["user_id"],
            "email": item["email"],
            "org_codes": ", ".join(item["orgs"]),
        }
        for item in grouped.values()
    ]


@register.simple_tag(takes_context=True)
def get_broker_org_admin_context(context):
    """Return organizations and their active ADMIN users for cascading Broker filter dropdowns."""
    request = context.get("request")
    if request is None or not getattr(request, "user", None) or not request.user.is_authenticated:
        return {
            "organizations": [],
            "visible_admins": [],
            "all_admins": [],
            "selected_org_id": "",
            "selected_org_code": "",
            "selected_admin_id": "",
        }

    org_qs = Organization.objects.filter(is_active=True).order_by("name", "id")
    if not is_platform_super_admin(request.user):
        org_qs = org_qs.filter(id__in=get_admin_staff_org_ids(request.user))

    selected_org_id = (request.GET.get("organization__id__exact") or "").strip()
    selected_admin_id = (request.GET.get("org_admin") or "").strip()

    memberships = (
        OrganizationMembership.objects.filter(
            is_active=True,
            organization__in=org_qs,
            role__role_name=ROLE_ADMIN,
        )
        .select_related("user", "organization")
        .order_by("user__email", "organization__code")
    )

    admins_by_org: dict[int, list[dict]] = {}
    grouped_all: dict[int, dict] = {}
    for mem in memberships:
        admins_by_org.setdefault(mem.organization_id, []).append(
            {
                "user_id": str(mem.user_id),
                "email": mem.user.email,
                "name": mem.user.full_name or mem.user.email,
                "org_codes": mem.organization.code,
            }
        )
        entry = grouped_all.setdefault(
            mem.user_id,
            {
                "user_id": str(mem.user_id),
                "email": mem.user.email,
                "name": mem.user.full_name or mem.user.email,
                "orgs": [],
            },
        )
        if mem.organization.code not in entry["orgs"]:
            entry["orgs"].append(mem.organization.code)

    organizations = []
    selected_org_code = ""
    visible_admins = None
    for org in org_qs:
        org_id_str = str(org.id)
        org_admins = admins_by_org.get(org.id, [])
        organizations.append(
            {
                "id": org_id_str,
                "name": org.name,
                "code": org.code,
                "admins": org_admins,
            }
        )
        if selected_org_id == org_id_str:
            selected_org_code = org.code
            visible_admins = org_admins

    all_admins = [
        {
            "user_id": item["user_id"],
            "email": item["email"],
            "name": item["name"],
            "org_codes": ", ".join(item["orgs"]),
        }
        for item in grouped_all.values()
    ]
    if visible_admins is None:
        visible_admins = all_admins

    return {
        "organizations": organizations,
        "visible_admins": visible_admins,
        "all_admins": all_admins,
        "selected_org_id": selected_org_id,
        "selected_org_code": selected_org_code,
        "selected_admin_id": selected_admin_id,
    }
