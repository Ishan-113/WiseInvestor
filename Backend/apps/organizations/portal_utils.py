"""Shared utilities and security mixins for Super Admin and tenant portals."""
import hashlib
import logging
from urllib.parse import unquote, urlencode, urlparse

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_encode
from django.utils.text import slugify

from apps.accounts.models import Role
from apps.organizations.models import Organization, OrganizationMembership
from common.permissions import ORG_ADMIN_ROLES, is_platform_super_admin

# Single source of truth for Organisation Portal sidebar & module permissions.
# Each entry maps a sidebar item to existing Django `auth_permission` codenames.
ORG_PORTAL_MENU: tuple[dict, ...] = (
    {
        "nav_key": "org_dashboard",
        "label": "Dashboard",
        "url_name": "org_portal:dashboard",
        "permissions": ("organizations.view_organization",),
        "icon": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    },
    {
        "nav_key": "org_users",
        "label": "User Management",
        "url_name": "org_portal:user_list",
        "permissions": ("accounts.view_user",),
        "icon": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    },
    {
        "nav_key": "org_members",
        "label": "Research Analysts",
        "url_name": "org_portal:research_analyst_members",
        "fallback_create_url_name": "org_portal:member_create",
        "permissions": (
            "organizations.view_organizationmembership",
            "organizations.add_organizationmembership",
            "organizations.change_organizationmembership",
        ),
        "icon": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    },
    {
        "nav_key": "org_roles",
        "label": "Role & Permissions",
        "url_name": "org_portal:roles_permissions",
        "permissions": (
            "organizations.view_organizationmembership",
            "organizations.change_organizationmembership",
        ),
        "icon": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    },
    {
        "nav_key": "org_settings",
        "label": "Organisation Settings",
        "url_name": "org_portal:settings_list",
        "permissions": (
            "configuration.view_systemsetting",
            "configuration.change_systemsetting",
            "configuration.add_systemsetting",
        ),
        "icon": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    },
    {
        "nav_key": "org_customise_landing",
        "label": "Customise landing page",
        "url_name": "org_portal:customise_landing",
        "permissions": ("organizations.change_organization",),
        "icon": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M7 14h5m-5 3h9"/>',
    },
    {
        "nav_key": "org_information",
        "label": "Information",
        "url_name": "org_portal:information",
        "permissions": (
            "information.view_informationpage",
            "information.add_informationpage",
            "information.change_informationpage",
            "information.view_informationfaq",
            "information.add_informationfaq",
            "information.change_informationfaq",
            "information.view_publicannouncement",
            "information.add_publicannouncement",
            "information.change_publicannouncement",
            "configuration.view_riskdisclosure",
            "configuration.add_riskdisclosure",
            "configuration.change_riskdisclosure",
        ),
        "icon": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    },
    {
        "nav_key": "org_brokers",
        "label": "Brokers",
        "url_name": "org_portal:broker_list",
        "permissions": ("brokers.view_broker",),
        "icon": '<path d="M3 9h18L12 3zM5 11v8m7-8v8m7-8v8M3 21h18"/>',
    },
    {
        "nav_key": "org_instruments",
        "label": "Master",
        "url_name": "org_portal:instrument_list",
        "permissions": ("instruments.view_instrument",),
        "icon": '<path d="M9 5v4"/><rect x="7" y="9" width="4" height="6" rx="1"/><path d="M9 15v4"/><path d="M17 3v2"/><rect x="15" y="5" width="4" height="9" rx="1"/><path d="M17 14v5"/>',
    },
    {
        "nav_key": "org_subscriptions",
        "label": "Subscriptions",
        "url_name": "org_portal:subscription_list",
        "permissions": (
            "subscriptions.view_subscriptionplan",
            "subscriptions.view_usersubscription",
        ),
        "icon": '<path d="M6 3h12l4 6-10 13L2 9z"/>',
    },
    {
        "nav_key": "org_subscription_payments",
        "label": "Subscription Payment Register",
        "url_name": "org_portal:subscription_list",
        "fragment": "#payment-register",
        "permissions": ("subscriptions.view_subscriptionplan", "subscriptions.view_usersubscription"),
        "icon": '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    },
    {
        "nav_key": "org_recommendations",
        "label": "Recommendations",
        "url_name": "org_portal:recommendation_list",
        "permissions": (
            "recommendations.view_recommendation",
            "recommendations.add_recommendation",
            "recommendations.change_recommendation",
        ),
        "icon": '<path d="M3 3v18h18"/><path d="m19 9-5 5-4-4-3 3"/>',
    },
    {
        "nav_key": "org_strategies",
        "label": "Strategies",
        "url_name": "org_portal:strategy_desk",
        "permissions": ("recommendations.add_recommendation",),
        "icon": '<path d="M3 18L9 12l4 4 8-10M15 6h6v6"/>',
    },
    {
        "nav_key": "org_analyst_kite",
        "label": "Kite Connect",
        "url_name": "org_portal:analyst_kite_sessions",
        "permissions": ("recommendations.add_recommendation",),
        "icon": '<path d="m14 4 6 6-8 8-6-6zM10 16l-6 4"/>',
    },
    {
        "nav_key": "org_strategy_desk",
        "label": "Strategy assignments",
        "url_name": "org_portal:strategy_desk",
        "permissions": ("recommendations.add_recommendation", "organizations.change_organizationmembership"),
        "icon": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 12h10M12 7v10"/>',
    },
    {
        "nav_key": "org_research",
        "label": "Research",
        "url_name": "org_portal:research_list",
        "permissions": ("research.view_researcharticle",),
        "icon": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/>',
    },
    {
        "nav_key": "org_analysts",
        "label": "Research Analysts",
        "url_name": "org_portal:analyst_list",
        "permissions": (
            "organizations.view_organization",
            "recommendations.view_recommendation",
            "recommendations.add_recommendation",
            "research.view_researcharticle",
        ),
        "icon": '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    },
    {
        "nav_key": "org_reports",
        "label": "Reports & Analytics",
        "url_name": "org_portal:reports",
        "permissions": (
            "organizations.view_organizationmembership",
            "audit.view_adminauditlog",
        ),
        "icon": '<path d="M18 20V10"/><path d="M12 20V4"/><path d="M6 20v-6"/>',
    },
    {
        "nav_key": "org_audit",
        "label": "Activity Logs",
        "url_name": "org_portal:audit_list",
        "permissions": ("audit.view_adminauditlog",),
        "icon": '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    },
)

ORG_PORTAL_PERMISSION_FILTER = (
    Q(content_type__app_label="organizations", codename__in=[
        "view_organization",
        "change_organization",
        "view_organizationmembership",
        "add_organizationmembership",
        "change_organizationmembership",
    ])
    | Q(content_type__app_label="accounts", codename__in=["view_user"])
    | Q(content_type__app_label="brokers", codename__in=["view_broker", "change_broker"])
    | Q(content_type__app_label="instruments", codename__in=["view_instrument"])
    | Q(content_type__app_label="subscriptions", codename__in=["view_subscriptionplan", "view_usersubscription"])
    | Q(content_type__app_label="recommendations", codename__in=[
        "view_recommendation",
        "add_recommendation",
        "change_recommendation",
    ])
    | Q(content_type__app_label="research", codename__in=["view_researcharticle"])
    | Q(content_type__app_label="information", codename__in=[
        "view_informationpage",
        "add_informationpage",
        "change_informationpage",
        "view_informationfaq",
        "add_informationfaq",
        "change_informationfaq",
        "view_publicannouncement",
        "add_publicannouncement",
        "change_publicannouncement",
    ])
    | Q(content_type__app_label="audit", codename__in=["view_adminauditlog"])
    | Q(content_type__app_label="configuration", codename__in=[
        "view_systemsetting",
        "add_systemsetting",
        "change_systemsetting",
        "view_riskdisclosure",
        "add_riskdisclosure",
        "change_riskdisclosure",
    ])
)


def _role_allowed_perm_strings(role_name: str) -> set[str]:
    return {
        f"{app_label}.{codename}"
        for app_label, codename in ROLE_GROUP_DEFAULT_PERMISSIONS.get(role_name, ())
    }


def user_has_any_perm(
    user,
    perms: tuple[str, ...] | list[str],
    *,
    membership: OrganizationMembership | None = None,
) -> bool:
    """
    Return True if `user` is a Platform Super Admin or holds at least one DB permission
    in `perms` that is also permitted by their active `membership.role` when scoped to an org.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if is_platform_super_admin(user):
        return True
    if membership is not None:
        if not membership.is_active or not membership.organization.is_active:
            return False
        role_allowed = _role_allowed_perm_strings(membership.role.role_name)
        if not perms:
            return True
        return any(p in role_allowed and user.has_perm(p) for p in perms)
    if not perms:
        return True
    return any(user.has_perm(p) for p in perms)


def build_org_nav_items(
    user,
    organization: Organization,
    *,
    membership: OrganizationMembership | None = None,
) -> list[dict]:
    """Build the dynamic sidebar navigation list from `user`'s role-scoped DB permissions."""
    if (
        membership is None
        and user
        and getattr(user, "is_authenticated", False)
        and not is_platform_super_admin(user)
    ):
        membership = (
            OrganizationMembership.objects.select_related("role", "organization")
            .filter(organization=organization, user=user, is_active=True)
            .first()
        )
    items: list[dict] = []
    for entry in ORG_PORTAL_MENU:
        if entry["nav_key"] in ("org_customise_landing", "org_subscription_payments") and (
            organization.is_platform_org
            or (not is_platform_super_admin(user) and (
                membership is None or membership.role.role_name not in ORG_ADMIN_ROLES
            ))
        ):
            continue
        if entry["nav_key"] == "org_strategies" and (
            membership is None or membership.role.role_name != Role.RoleName.RESEARCH_ANALYST
        ):
            continue
        if entry["nav_key"] == "org_analyst_kite" and (
            is_platform_super_admin(user)
            or membership is None or membership.role.role_name != Role.RoleName.RESEARCH_ANALYST
        ):
            continue
        if entry["nav_key"] == "org_strategy_desk" and (
            membership is None or membership.role.role_name not in (Role.RoleName.RESEARCH_ANALYST, Role.RoleName.ORG_ADMIN, Role.RoleName.ADMIN)
        ):
            continue
        if not user_has_any_perm(user, entry["permissions"], membership=membership):
            continue
        url_name = entry["url_name"]
        if (
            entry["nav_key"] == "org_members"
            and "fallback_create_url_name" in entry
            and not user_has_any_perm(
                user, ("organizations.view_organizationmembership",), membership=membership
            )
            and user_has_any_perm(
                user, ("organizations.add_organizationmembership",), membership=membership
            )
        ):
            url_name = entry["fallback_create_url_name"]
        items.append(
            {
                "nav_key": entry["nav_key"],
                "label": entry["label"],
                "url": reverse(url_name, kwargs={"organization_slug": organization.slug}) + entry.get("fragment", ""),
                "icon": entry["icon"],
            }
        )
    return items


def get_first_permitted_org_url(user, organization: Organization) -> str:
    """Return the first permitted module URL for `user` after login, or dashboard as fallback."""
    membership = None
    if (
        user
        and getattr(user, "is_authenticated", False)
        and not is_platform_super_admin(user)
    ):
        membership = (
            OrganizationMembership.objects.select_related("role", "organization")
            .filter(organization=organization, user=user, is_active=True)
            .first()
        )
        if (
            membership is not None
            and membership.role.role_name == Role.RoleName.RESEARCH_ANALYST
            and user_has_any_perm(
                user,
                ("organizations.view_organization",),
                membership=membership,
            )
        ):
            return reverse(
                "org_portal:dashboard",
                kwargs={"organization_slug": organization.slug},
            )

    items = build_org_nav_items(user, organization, membership=membership)
    if items:
        return items[0]["url"]
    return reverse("org_portal:dashboard", kwargs={"organization_slug": organization.slug})


def is_safe_org_redirect(request, organization: Organization, raw_next: str) -> bool:
    """
    Validate that `raw_next` is a safe same-origin relative path strictly inside
    `/o/<organization.slug>/`, rejecting external URLs, protocol-relative URLs,
    backslashes, and encoded or unencoded dot-segment traversal.
    """
    if not raw_next:
        return False
    candidate = raw_next.strip()
    if any(ord(ch) < 32 for ch in candidate) or "\\" in candidate:
        return False
    if not url_has_allowed_host_and_scheme(
        url=candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return False
    parsed = urlparse(candidate)
    if parsed.scheme or parsed.netloc:
        return False
    expected_prefix = f"/o/{organization.slug}/"
    once_decoded = unquote(parsed.path)
    twice_decoded = unquote(once_decoded)
    for variant in (parsed.path, once_decoded, twice_decoded):
        if "\\" in variant or not variant.startswith(expected_prefix):
            return False
        segments = [seg for seg in variant.split("/") if seg != ""]
        if any(seg in (".", "..") for seg in segments):
            return False
    return True


def get_analyst_public_tag(membership: OrganizationMembership) -> str:
    """Deterministic 8-char opaque tag derived from organization & membership ID."""
    return hashlib.sha256(
        f"{settings.SECRET_KEY}:analyst:{membership.organization_id}:{membership.id}".encode(
            "utf-8"
        )
    ).hexdigest()[:8]


def get_analyst_public_identifier(membership: OrganizationMembership) -> str:
    """Stable, shareable, URL-safe researcher profile identifier without exposing DB PKs."""
    base = slugify(membership.user.full_name) or "research-analyst"
    return f"{base}-{get_analyst_public_tag(membership)}"


def resolve_analyst_by_identifier(
    organization: Organization, identifier: str
) -> OrganizationMembership | None:
    """
    Resolve an active, verified `RESEARCH_ANALYST` membership inside `organization`
    from its public URL identifier. Returns None if invalid or outside `organization`.
    """
    cleaned = (identifier or "").strip().lower()
    if not cleaned:
        return None
    analysts = list(
        OrganizationMembership.objects.select_related("user", "role", "organization")
        .filter(
            organization=organization,
            is_active=True,
            role__role_name=Role.RoleName.RESEARCH_ANALYST,
            user__is_active=True,
            user__is_verified=True,
        )
        .order_by("id")
    )
    for m in analysts:
        if get_analyst_public_identifier(m) == cleaned:
            return m
    # Fallback match on trailing opaque tag in case display name was updated
    if "-" in cleaned:
        tail = cleaned.rsplit("-", 1)[-1]
        for m in analysts:
            if get_analyst_public_tag(m) == tail:
                return m
    return None


def is_active_verified_research_analyst(membership: OrganizationMembership | None) -> bool:
    """Return True if `membership` represents an active, verified Research Analyst."""
    return bool(
        membership is not None
        and membership.is_active
        and membership.role is not None
        and membership.role.role_name == Role.RoleName.RESEARCH_ANALYST
        and membership.user is not None
        and membership.user.is_active
        and membership.user.is_verified
    )


def build_analyst_profile_urls(
    membership: OrganizationMembership,
    organization: Organization | None = None,
    request=None,
) -> tuple[str, str, str]:
    """Return `(analyst_slug, profile_path, full_profile_url)` using `/o/<org_slug>/analysts/<analyst_slug>/`."""
    org = organization or membership.organization
    analyst_slug = get_analyst_public_identifier(membership)
    profile_path = reverse(
        "org_portal:analyst_profile",
        kwargs={"organization_slug": org.slug, "analyst_slug": analyst_slug},
    )
    full_url = f"{build_portal_base_url(request)}{profile_path}"
    return analyst_slug, profile_path, full_url


def get_active_org_research_analysts(
    organization: Organization,
    request=None,
) -> list[dict]:
    """
    Return all active, verified Research Analysts in `organization` with their
    real recommendation counts, specialization, latest activity, and profile URLs.
    """
    from apps.audit.models import AdminAuditLog
    from apps.recommendations.models import Recommendation

    memberships = list(
        OrganizationMembership.objects.select_related("user", "role", "organization")
        .filter(
            organization=organization,
            is_active=True,
            role__role_name=Role.RoleName.RESEARCH_ANALYST,
            user__is_active=True,
            user__is_verified=True,
        )
        .order_by("user__first_name", "user__last_name", "id")
    )
    if not memberships:
        return []

    user_ids = [m.user_id for m in memberships]
    category_labels = dict(Recommendation.Category.choices)
    rec_rows = (
        Recommendation.objects.filter(
            organization=organization,
            created_by_id__in=user_ids,
        )
        .order_by()
        .values_list("created_by_id", "category", "status")
    )
    rec_counts: dict[int, int] = {}
    published_counts: dict[int, int] = {}
    categories_by_user: dict[int, list[str]] = {}
    published_statuses = {
        Recommendation.Status.PUBLISHED,
        Recommendation.Status.ACTIVE,
    }
    for uid, cat, st in rec_rows:
        rec_counts[uid] = rec_counts.get(uid, 0) + 1
        if st in published_statuses:
            published_counts[uid] = published_counts.get(uid, 0) + 1
        label = category_labels.get(cat, cat)
        if label:
            bucket = categories_by_user.setdefault(uid, [])
            if label not in bucket:
                bucket.append(label)

    latest_log_by_user: dict[int, dict] = {}
    logs_qs = (
        AdminAuditLog.objects.filter(
            organization=organization,
            actor_id__in=user_ids,
        )
        .select_related("actor", "organization")
        .order_by("-created_at")
    )
    for log in logs_qs:
        if log.actor_id not in latest_log_by_user:
            latest_log_by_user[log.actor_id] = format_org_activity_log(log)
            if len(latest_log_by_user) == len(user_ids):
                break

    rows: list[dict] = []
    for m in memberships:
        analyst_slug, profile_path, profile_url = build_analyst_profile_urls(
            m, organization=organization, request=request
        )
        cats = categories_by_user.get(m.user_id, [])
        rows.append(
            {
                "membership_id": m.id,
                "user_id": m.user_id,
                "display_name": m.user.full_name or "Research Analyst",
                "email": m.user.email,
                "designation": m.role.get_role_name_display() or "Research Analyst",
                "specialization": ", ".join(cats) if cats else "General Research",
                "total_rec_count": rec_counts.get(m.user_id, 0),
                "published_rec_count": published_counts.get(m.user_id, 0),
                "recent_activity": latest_log_by_user.get(m.user_id),
                "joined_at": m.created_at,
                "analyst_slug": analyst_slug,
                "profile_path": profile_path,
                "profile_url": profile_url,
            }
        )
    return rows


def attach_analyst_profile_urls(
    memberships,
    organization: Organization,
    request=None,
) -> None:
    """Attach `analyst_profile_path` and `analyst_profile_url` on active, verified analyst memberships."""
    for m in memberships:
        if is_active_verified_research_analyst(m):
            _, profile_path, profile_url = build_analyst_profile_urls(
                m, organization=organization, request=request
            )
            m.analyst_profile_path = profile_path
            m.analyst_profile_url = profile_url
        else:
            m.analyst_profile_path = ""
            m.analyst_profile_url = ""


ROLE_GROUP_DEFAULT_PERMISSIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "ORG_ADMIN": (
        ("organizations", "view_organization"),
        ("organizations", "change_organization"),
        ("organizations", "view_organizationmembership"),
        ("organizations", "add_organizationmembership"),
        ("organizations", "change_organizationmembership"),
        ("accounts", "view_user"),
        ("brokers", "view_broker"),
        ("brokers", "change_broker"),
        ("instruments", "view_instrument"),
        ("subscriptions", "view_subscriptionplan"),
        ("subscriptions", "view_usersubscription"),
        ("recommendations", "view_recommendation"),
        ("recommendations", "change_recommendation"),
        ("research", "view_researcharticle"),
        ("audit", "view_adminauditlog"),
        ("configuration", "view_systemsetting"),
        ("configuration", "add_systemsetting"),
        ("configuration", "change_systemsetting"),
        ("configuration", "view_riskdisclosure"),
        ("configuration", "add_riskdisclosure"),
        ("configuration", "change_riskdisclosure"),
        ("information", "view_informationpage"),
        ("information", "add_informationpage"),
        ("information", "change_informationpage"),
        ("information", "view_informationfaq"),
        ("information", "add_informationfaq"),
        ("information", "change_informationfaq"),
        ("information", "view_publicannouncement"),
        ("information", "add_publicannouncement"),
        ("information", "change_publicannouncement"),
    ),
    "ADMIN": (
        ("organizations", "view_organization"),
        ("organizations", "change_organization"),
        ("organizations", "view_organizationmembership"),
        ("organizations", "add_organizationmembership"),
        ("organizations", "change_organizationmembership"),
        ("accounts", "view_user"),
        ("brokers", "view_broker"),
        ("brokers", "change_broker"),
        ("instruments", "view_instrument"),
        ("subscriptions", "view_subscriptionplan"),
        ("subscriptions", "view_usersubscription"),
        ("recommendations", "view_recommendation"),
        ("recommendations", "change_recommendation"),
        ("research", "view_researcharticle"),
        ("audit", "view_adminauditlog"),
        ("configuration", "view_systemsetting"),
        ("configuration", "add_systemsetting"),
        ("configuration", "change_systemsetting"),
        ("configuration", "view_riskdisclosure"),
        ("configuration", "add_riskdisclosure"),
        ("configuration", "change_riskdisclosure"),
        ("information", "view_informationpage"),
        ("information", "add_informationpage"),
        ("information", "change_informationpage"),
        ("information", "view_informationfaq"),
        ("information", "add_informationfaq"),
        ("information", "change_informationfaq"),
        ("information", "view_publicannouncement"),
        ("information", "add_publicannouncement"),
        ("information", "change_publicannouncement"),
    ),
    "RESEARCH_ANALYST": (
        ("organizations", "view_organization"),
        ("instruments", "view_instrument"),
        ("recommendations", "view_recommendation"),
        ("recommendations", "add_recommendation"),
        ("recommendations", "change_recommendation"),
        ("research", "view_researcharticle"),
    ),
    "SUPPORT": (
        ("organizations", "view_organization"),
        ("accounts", "view_user"),
        ("subscriptions", "view_subscriptionplan"),
        ("subscriptions", "view_usersubscription"),
        ("audit", "view_adminauditlog"),
    ),
    "ORG_MEMBER": (("organizations", "view_organization"),),
    "USER": (("organizations", "view_organization"),),
}


def ensure_role_group(role_name: str):
    """
    Return the Django `Group` for `role_name`, seeding default `auth_permission`s
    when the group is first created (preserving any subsequent DB edits in Django Admin).
    """
    from django.contrib.auth.models import Group, Permission

    group, created = Group.objects.get_or_create(name=role_name)
    if created or not group.permissions.exists():
        pairs = ROLE_GROUP_DEFAULT_PERMISSIONS.get(role_name, ())
        if pairs:
            q = Q()
            for app_label, codename in pairs:
                q |= Q(content_type__app_label=app_label, codename=codename)
            group.permissions.set(Permission.objects.filter(q))
    return group


def csrf_failure_view(request, reason=""):
    """
    If a stale CSRF token is submitted on a login form (e.g. after logging in/out
    in another browser tab), redirect back to the login page with a fresh token
    instead of showing a raw 403 CSRF error page.
    """
    from django.views.csrf import csrf_failure as default_csrf_failure

    if request.method == "POST" and request.path.endswith("/login/"):
        messages.warning(
            request,
            "Your security token was refreshed (for example, in another tab). Please sign in again.",
        )
        return redirect(request.path)
    return default_csrf_failure(request, reason=reason)

logger = logging.getLogger(__name__)


def build_portal_base_url(request=None) -> str:
    """
    Resolve the trusted scheme+host base URL without trusting arbitrary Host headers.
    Uses `settings.PUBLIC_BASE_URL` when configured, or falls back to Django's
    `ALLOWED_HOSTS`-validated `request.get_host()` in local/dev environments.
    """
    configured = getattr(settings, "PUBLIC_BASE_URL", "").strip().rstrip("/")
    if configured:
        return configured

    if request is not None:
        # `request.get_host()` validates Host against `settings.ALLOWED_HOSTS`.
        return f"{request.scheme}://{request.get_host()}"
    return "http://127.0.0.1:8000"


def build_organization_portal_url(request, organization: Organization) -> str:
    """Build the canonical absolute portal landing URL `/o/<slug>/` for `organization`."""
    path = reverse("org_portal:landing", kwargs={"organization_slug": organization.slug})
    return f"{build_portal_base_url(request)}{path}"


def build_user_landing_url(request, organization: Organization) -> str:
    """Build the organization-specific public investor landing URL."""
    base = getattr(settings, "PUBLIC_FRONTEND_BASE_URL", "").strip().rstrip("/")
    return f"{base or build_portal_base_url(request)}/p/{organization.slug}/landing"


def build_password_setup_url(request, user, organization: Organization | None = None) -> str:
    """Generate a one-time signed password-setup link using Django's token generator."""
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    if organization is not None:
        path = reverse(
            "org_portal:password_setup",
            kwargs={
                "organization_slug": organization.slug,
                "uidb64": uidb64,
                "token": token,
            },
        )
    else:
        path = reverse(
            "superadmin:password_setup",
            kwargs={"uidb64": uidb64, "token": token},
        )
    return f"{build_portal_base_url(request)}{path}"


def dispatch_invite_email(request, user, organization: Organization | None = None) -> str:
    """
    Generate a password-setup URL and dispatch an invite email via the active
    `EMAIL_BACKEND`. Returns the setup path (never exposes any plaintext password).
    """
    setup_url = build_password_setup_url(request, user, organization=organization)
    org_label = organization.name if organization else "Intuvane"
    subject = f"Set up your {org_label} account password"
    body = (
        f"Hello {user.first_name or user.email},\n\n"
        f"Your account for {org_label} has been created.\n"
        f"Set your password securely using this link:\n{setup_url}\n"
    )
    try:
        send_mail(
            subject,
            body,
            getattr(settings, "DEFAULT_FROM_EMAIL", None),
            [user.email],
            fail_silently=True,
        )
    except Exception:
        logger.exception("Failed sending setup email to %s", user.email)
    return setup_url


def stash_setup_link(request, user, organization: Organization | None = None) -> str:
    """Dispatch invite email and stash the setup link once in session for admin display."""
    setup_url = dispatch_invite_email(request, user, organization=organization)
    request.session["wi_pending_setup"] = {
        "email": user.email,
        "url": setup_url,
    }
    return setup_url


def pop_setup_link(request) -> dict[str, str] | None:
    """Retrieve and clear any one-time setup link stashed in session."""
    return request.session.pop("wi_pending_setup", None)


def paginate_queryset(request, queryset, *, per_page: int = 15):
    """Paginate `queryset` and preserve non-page GET query parameters."""
    paginator = Paginator(queryset, per_page)
    page_obj = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return page_obj, urlencode(params, doseq=True)


def is_valid_superadmin_user(user) -> bool:
    """Return True if `user` is authenticated, active, verified, and global Super Admin."""
    return bool(
        user
        and user.is_authenticated
        and getattr(user, "is_active", False)
        and getattr(user, "is_verified", False)
        and is_platform_super_admin(user)
    )


class SuperAdminRequiredMixin:
    """Server-side guard restricting `/superadmin/*` views strictly to Super Admins."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            login_url = reverse("superadmin:login")
            return redirect(f"{login_url}?next={request.get_full_path()}")
        if not is_valid_superadmin_user(request.user):
            return render(
                request,
                "authentication/forbidden.html",
                {
                    "title": "Super Admin Access Required",
                    "detail": "Your account does not have Platform Super Admin permissions.",
                },
                status=403,
            )
        response = super().dispatch(request, *args, **kwargs)
        if request.GET.get("unhide") == "1":
            from django.utils.cache import patch_cache_control
            patch_cache_control(response, private=True, no_store=True)
        return response


class OrganizationPortalMixin:
    """
    Resolves an organization strictly from `kwargs["organization_slug"]`, validates
    existence & `is_active`, and enforces authenticated `OrganizationMembership`.
    """

    require_auth: bool = True
    require_org_admin: bool = False
    allowed_org_roles: tuple[str, ...] = ()
    required_permissions: tuple[str, ...] = ()

    def dispatch(self, request, *args, **kwargs):
        slug = kwargs.get("organization_slug", "")
        org = Organization.objects.filter(slug=slug).first()
        if org is None:
            return render(
                request,
                "authentication/organization_not_found.html",
                {"requested_slug": slug},
                status=404,
            )

        if not org.is_active:
            return render(
                request,
                "authentication/organization_inactive.html",
                {"organization": org},
                status=403,
            )

        self.organization = org
        self.membership = None
        self.is_org_admin = False

        if not self.require_auth:
            return super().dispatch(request, *args, **kwargs)

        if not request.user.is_authenticated:
            login_url = reverse("org_portal:login", kwargs={"organization_slug": org.slug})
            return redirect(f"{login_url}?{urlencode({'next': request.get_full_path()})}")

        if not getattr(request.user, "is_active", False) or not getattr(
            request.user, "is_verified", False
        ):
            messages.error(request, "Your user account is inactive or unverified.")
            return redirect("org_portal:login", organization_slug=org.slug)

        membership = (
            OrganizationMembership.objects.select_related("role", "organization")
            .filter(organization=org, user=request.user, is_active=True)
            .first()
        )
        if membership is None and not is_platform_super_admin(request.user):
            return render(
                request,
                "authentication/organization_access_denied.html",
                {
                    "organization": org,
                    "detail": (
                        f"You do not belong to {org.name}. Cross-organization portal access "
                        "is blocked."
                    ),
                },
                status=403,
            )

        self.membership = membership
        self.is_org_admin = (
            is_platform_super_admin(request.user)
            or (membership is not None and membership.role.role_name in ORG_ADMIN_ROLES)
        )

        if self.require_org_admin and not self.is_org_admin:
            return HttpResponseForbidden(
                render(
                    request,
                    "authentication/organization_access_denied.html",
                    {
                        "organization": org,
                        "detail": "Organization Admin privileges are required for this page.",
                    },
                ).content
            )

        if self.allowed_org_roles and not is_platform_super_admin(request.user):
            if (
                membership is None
                or membership.role.role_name not in self.allowed_org_roles
            ):
                return HttpResponseForbidden(
                    render(
                        request,
                        "authentication/organization_access_denied.html",
                        {
                            "organization": org,
                            "detail": "Your role in this organization does not permit access to this workspace.",
                        },
                    ).content
                )

        if self.required_permissions and not user_has_any_perm(
            request.user, self.required_permissions, membership=membership
        ):
            return HttpResponseForbidden(
                render(
                    request,
                    "authentication/organization_access_denied.html",
                    {
                        "organization": org,
                        "detail": "You do not have permission to access this module.",
                    },
                ).content
            )

        response = super().dispatch(request, *args, **kwargs)
        if request.GET.get("unhide") == "1":
            from django.utils.cache import patch_cache_control
            patch_cache_control(response, private=True, no_store=True)
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs) if hasattr(super(), "get_context_data") else {}
        user = getattr(self.request, "user", None)
        mem = getattr(self, "membership", None)
        ctx.update(
            {
                "organization": self.organization,
                "membership": mem,
                "is_org_admin": self.is_org_admin,
                "org_nav_items": build_org_nav_items(
                    user, self.organization, membership=mem
                ),
                "strategy_nav_active": getattr(getattr(self.request, "resolver_match", None), "url_name", "")
                in {"strategy_desk", "v55", "hybrid_v55", "nifty_paper"},
                "can_add_member": user_has_any_perm(
                    user, ("organizations.add_organizationmembership",), membership=mem
                ),
                "can_view_member": user_has_any_perm(
                    user, ("organizations.view_organizationmembership",), membership=mem
                ),
                "can_change_member": user_has_any_perm(
                    user, ("organizations.change_organizationmembership",), membership=mem
                ),
                "can_toggle_broker": user_has_any_perm(
                    user, ("brokers.change_broker",), membership=mem
                ),
                "can_save_setting": user_has_any_perm(
                    user,
                    ("configuration.change_systemsetting", "configuration.add_systemsetting"),
                    membership=mem,
                ),
                "can_add_recommendation": (
                    not self.is_org_admin
                    and user_has_any_perm(
                        user, ("recommendations.add_recommendation",), membership=mem
                    )
                ),
                "can_change_recommendation": user_has_any_perm(
                    user, ("recommendations.change_recommendation",), membership=mem
                ),
                "can_view_recommendation": user_has_any_perm(
                    user,
                    (
                        "recommendations.view_recommendation",
                        "recommendations.add_recommendation",
                        "recommendations.change_recommendation",
                    ),
                    membership=mem,
                ),
                "is_research_analyst": is_active_verified_research_analyst(mem),
                "analyst_public_profile_path": (
                    reverse(
                        "org_portal:analyst_profile",
                        kwargs={
                            "organization_slug": self.organization.slug,
                            "analyst_slug": get_analyst_public_identifier(mem),
                        },
                    )
                    if is_active_verified_research_analyst(mem)
                    else ""
                ),
                "analyst_public_profile_url": (
                    f"{build_portal_base_url(self.request)}"
                    + reverse(
                        "org_portal:analyst_profile",
                        kwargs={
                            "organization_slug": self.organization.slug,
                            "analyst_slug": get_analyst_public_identifier(mem),
                        },
                    )
                    if is_active_verified_research_analyst(mem)
                    else ""
                ),
                "organization_portal_url": build_organization_portal_url(
                    self.request, self.organization
                ),
                "user_landing_url": (
                    build_user_landing_url(self.request, self.organization)
                    if self.is_org_admin and not self.organization.is_platform_org
                    else ""
                ),
            }
        )
        return ctx


_ACTIVITY_METADATA_MAP = {
    "ORG_PORTAL_MEMBER_SAVED": (
        "New Member Added",
        "A new member was added to the organization.",
        "success",
    ),
    "ORG_PORTAL_MEMBER_UPDATED": (
        "Member Updated",
        "Organization member details were updated.",
        "info",
    ),
    "ORGANIZATION_CREATED": (
        "Organization Created",
        "The organization was successfully registered.",
        "success",
    ),
    "ORGANIZATION_CREATE": (
        "Organization Created",
        "The organization was successfully registered.",
        "success",
    ),
    "ORGANIZATION_UPDATED": (
        "Organization Updated",
        "Organization details were updated.",
        "info",
    ),
    "ORGANIZATION_UPDATE": (
        "Organization Updated",
        "Organization details were updated.",
        "info",
    ),
    "ORGANIZATION_STATUS_TOGGLED": (
        "Organization Status Changed",
        "Organization active status was updated.",
        "warning",
    ),
    "ORGANIZATION_MEMBER_ASSIGNED": (
        "Member Assigned",
        "A member was assigned to the organization.",
        "success",
    ),
    "ORG_MEMBER_ADD": (
        "New Member Added",
        "A new member was added to the organization.",
        "success",
    ),
    "ORG_MEMBER_UPDATE": (
        "Member Updated",
        "Organization membership details were updated.",
        "info",
    ),
    "ORG_MEMBER_REMOVE": (
        "Member Removed",
        "A member was removed from the organization.",
        "danger",
    ),
    "ORG_MEMBER_TOGGLE_ACTIVE": (
        "Member Status Changed",
        "Organization member active status was updated.",
        "warning",
    ),
    "ORG_PROFILE_UPDATED": (
        "Organization Profile Updated",
        "Organization profile information was updated.",
        "info",
    ),
    "ORG_BROKER_TOGGLED": (
        "Broker Status Updated",
        "Organization broker connection status was updated.",
        "warning",
    ),
    "ORG_SYSTEM_SETTING_SAVED": (
        "Settings Updated",
        "Organization settings were updated.",
        "info",
    ),
    "SYSTEM_SETTING_SAVED": (
        "Settings Updated",
        "System settings were updated.",
        "info",
    ),
    "SYSTEM_SETTING_UPSERT": (
        "Settings Updated",
        "System settings were updated.",
        "info",
    ),
    "ORG_PORTAL_RECOMMENDATION_CREATED": (
        "Recommendation Created",
        "A new recommendation was created.",
        "success",
    ),
    "RECOMMENDATION_CREATE": (
        "Recommendation Created",
        "A new recommendation was created.",
        "success",
    ),
    "ORG_PORTAL_RECOMMENDATION_UPDATED": (
        "Recommendation Updated",
        "Recommendation details were updated.",
        "info",
    ),
    "RECOMMENDATION_UPDATE": (
        "Recommendation Updated",
        "Recommendation details were updated.",
        "info",
    ),
    "ORG_PORTAL_RECOMMENDATION_DELETED": (
        "Recommendation Deleted",
        "A recommendation was deleted.",
        "danger",
    ),
    "HISTORICAL_RECOMMENDATIONS_IMPORT": (
        "Recommendations Imported",
        "Historical recommendations were imported.",
        "info",
    ),
    "RESEARCH_ARTICLE_CREATE": (
        "Research Article Created",
        "A new research article was created.",
        "success",
    ),
    "SUPERADMIN_USER_CREATED": (
        "User Account Created",
        "A new platform user account was created.",
        "success",
    ),
    "USER_STATUS_TOGGLED": (
        "User Status Changed",
        "User account active status was updated.",
        "warning",
    ),
    "USER_TOGGLE_ACTIVE": (
        "User Status Changed",
        "User account active status was updated.",
        "warning",
    ),
    "DJANGO_ADMIN_ORGANIZATION_DELETED": (
        "Organization Deleted",
        "An organization record was deleted.",
        "danger",
    ),
    "ORG_INFORMATION_PAGE_SAVED": (
        "Information Page Draft Saved",
        "An organization information page draft was saved.",
        "info",
    ),
    "ORG_INFORMATION_PAGE_VERSION_CREATED": (
        "Information Page Draft Version Created",
        "A new draft version of an information page was created.",
        "info",
    ),
    "ORG_INFORMATION_PAGE_PUBLISHED": (
        "Information Page Published",
        "An organization information page was published.",
        "success",
    ),
    "ORG_INFORMATION_PAGE_ARCHIVED": (
        "Information Page Archived",
        "An organization information page was archived.",
        "warning",
    ),
    "ORG_INFORMATION_FAQ_SAVED": (
        "FAQ Saved",
        "An organization FAQ was saved.",
        "info",
    ),
    "ORG_INFORMATION_FAQ_PUBLISHED": (
        "FAQ Published",
        "An organization FAQ was published.",
        "success",
    ),
    "ORG_INFORMATION_FAQ_ARCHIVED": (
        "FAQ Archived",
        "An organization FAQ was archived.",
        "warning",
    ),
    "ORG_INFORMATION_ANNOUNCEMENT_SAVED": (
        "Announcement Saved",
        "An organization announcement was saved.",
        "info",
    ),
    "ORG_INFORMATION_ANNOUNCEMENT_PUBLISHED": (
        "Announcement Published",
        "An organization announcement was published.",
        "success",
    ),
    "ORG_INFORMATION_ANNOUNCEMENT_ARCHIVED": (
        "Announcement Archived",
        "An organization announcement was archived.",
        "warning",
    ),
    "ORG_INFORMATION_RISK_DISCLOSURE_SAVED": (
        "Risk Disclosure Saved",
        "An organization risk disclosure record was saved.",
        "info",
    ),
    "ORG_INFORMATION_RISK_DISCLOSURE_TOGGLED": (
        "Risk Disclosure Status Changed",
        "An organization risk disclosure active status was updated.",
        "warning",
    ),
}

_ENTITY_DISPLAY_MAP = {
    "OrganizationMembership": "Member",
    "Organization": "Organization",
    "Recommendation": "Recommendation",
    "ResearchArticle": "Research Article",
    "Broker": "Broker",
    "SystemSetting": "Setting",
    "User": "User",
    "InformationPage": "Information Page",
    "InformationFAQ": "FAQ",
    "PublicAnnouncement": "Announcement",
    "RiskDisclosure": "Risk Disclosure",
}

_REC_STATUS_DISPLAY_MAP = {
    "DRAFT": ("Draft", "neutral"),
    "REVIEW": ("In Review", "warning"),
    "PUBLISHED": ("Published", "info"),
    "ACTIVE": ("Active", "success"),
    "PAUSED": ("Paused", "warning"),
    "CLOSED": ("Closed", "neutral"),
    "CANCELLED": ("Cancelled", "danger"),
}


def _humanize_action_fallback(action: str) -> str:
    """Convert a raw action identifier into a clean title without exposing snake_case."""
    cleaned = (action or "").strip()
    for prefix in ("ORG_PORTAL_", "SUPERADMIN_", "DJANGO_ADMIN_", "ORG_"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):]
            break
    words = [w for w in cleaned.replace("-", "_").split("_") if w]
    return " ".join(w.capitalize() for w in words) or "Activity Recorded"


def format_org_activity_log(log) -> dict:
    """Format an AdminAuditLog record into human-readable activity data without fabricating fields."""
    action = (getattr(log, "action", "") or "").strip()
    after_data = getattr(log, "after_data", None)
    if not isinstance(after_data, dict):
        after_data = {}

    entity_type = (getattr(log, "entity_type", "") or "").strip()
    entity_label = _ENTITY_DISPLAY_MAP.get(entity_type) or entity_type or "Record"
    entity_id = (getattr(log, "entity_id", "") or "").strip()
    resource = f"{entity_label} #{entity_id}" if entity_id else entity_label

    title = ""
    description = ""
    tone = "neutral"

    for prefix in ("ORG_PORTAL_RECOMMENDATION_STATUS_", "RECOMMENDATION_STATUS_"):
        if action.startswith(prefix):
            raw_status = action[len(prefix):].upper()
            status_label, status_tone = _REC_STATUS_DISPLAY_MAP.get(
                raw_status, (_humanize_action_fallback(raw_status), "info")
            )
            title = f"Recommendation {status_label}"
            tone = status_tone
            rec_ref = after_data.get("recommendation_code") or after_data.get("title")
            if rec_ref:
                description = f"Recommendation {rec_ref} moved to {status_label} status."
            else:
                description = f"Recommendation status changed to {status_label}."
            break

    if not title:
        meta = _ACTIVITY_METADATA_MAP.get(action)
        if meta:
            title, description, tone = meta
        else:
            title = _humanize_action_fallback(action)
            description = f"Updated {resource.lower()}."

    if action in {"ORG_PORTAL_MEMBER_SAVED", "ORG_PORTAL_MEMBER_UPDATED", "ORG_MEMBER_ADD", "ORG_MEMBER_UPDATE", "ORGANIZATION_MEMBER_ASSIGNED"}:
        member_ref = after_data.get("full_name") or after_data.get("name") or after_data.get("email")
        role_raw = after_data.get("role")
        role_label = _humanize_action_fallback(str(role_raw)) if role_raw else ""
        if member_ref and role_label:
            verb = "added to" if action in {"ORG_PORTAL_MEMBER_SAVED", "ORG_MEMBER_ADD", "ORGANIZATION_MEMBER_ASSIGNED"} else "updated in"
            description = f"{member_ref} was {verb} the organization as {role_label}."
        elif member_ref:
            verb = "added to" if action in {"ORG_PORTAL_MEMBER_SAVED", "ORG_MEMBER_ADD", "ORGANIZATION_MEMBER_ASSIGNED"} else "updated in"
            description = f"{member_ref} was {verb} the organization."
        elif role_label:
            description = f"Member role was set to {role_label}."
    elif action in {"ORG_PORTAL_RECOMMENDATION_CREATED", "ORG_PORTAL_RECOMMENDATION_UPDATED", "RECOMMENDATION_CREATE", "RECOMMENDATION_UPDATE"}:
        rec_ref = after_data.get("title") or after_data.get("recommendation_code")
        if rec_ref:
            verb = "created" if "CREATE" in action else "updated"
            description = f"Recommendation \"{rec_ref}\" was {verb}."
    elif action == "ORG_BROKER_TOGGLED":
        broker_ref = after_data.get("broker_name") or after_data.get("broker_code")
        if broker_ref and "is_active" in after_data:
            state = "enabled" if after_data["is_active"] else "disabled"
            description = f"Broker {broker_ref} was {state}."

    actor = getattr(log, "actor", None)
    actor_display = ""
    if actor is not None:
        full_name = (getattr(actor, "full_name", "") or "").strip()
        actor_display = full_name or getattr(actor, "email", "") or ""

    org = getattr(log, "organization", None)
    organization_name = (getattr(org, "name", "") or "").strip() if org is not None else ""

    return {
        "title": title,
        "description": description,
        "tone": tone,
        "resource": resource,
        "actor_display": actor_display,
        "organization_name": organization_name,
        "created_at": getattr(log, "created_at", None),
    }


def get_org_member_workspace_cards(
    organization: Organization,
    request=None,
    q: str = "",
    role_filter: str = "",
    sort_by: str = "newest",
) -> list[dict]:
    """
    Build tenant-scoped individual member workspace cards for all roles in `organization`.
    Uses real DB counts for recommendations, activities, and role responsibilities.
    """
    from apps.audit.models import AdminAuditLog
    from apps.recommendations.models import Recommendation

    qs = OrganizationMembership.objects.select_related("user", "role", "organization").filter(
        organization=organization
    )
    if q:
        qs = qs.filter(
            Q(user__first_name__icontains=q)
            | Q(user__last_name__icontains=q)
            | Q(user__email__icontains=q)
            | Q(role__role_name__icontains=q)
        )
    if role_filter:
        qs = qs.filter(role__role_name__iexact=role_filter)

    if sort_by == "name":
        qs = qs.order_by("user__first_name", "user__last_name", "id")
    elif sort_by == "role":
        qs = qs.order_by("role__role_name", "user__first_name", "id")
    elif sort_by == "active":
        qs = qs.order_by("-is_active", "-created_at", "id")
    else:
        qs = qs.order_by("-created_at", "id")

    memberships = list(qs)
    if not memberships:
        return []

    user_ids = [m.user_id for m in memberships]
    analyst_user_ids = [
        m.user_id for m in memberships if m.role.role_name == Role.RoleName.RESEARCH_ANALYST
    ]

    # Recommendation & multi-leg stats strictly for Research Analysts
    rec_stats_by_user: dict[int, dict] = {}
    if analyst_user_ids:
        category_labels = dict(Recommendation.Category.choices)
        rec_rows = (
            Recommendation.objects.filter(
                organization=organization,
                created_by_id__in=analyst_user_ids,
            )
            .annotate(leg_count=Count("legs"))
            .order_by()
            .values_list("created_by_id", "status", "category", "leg_count")
        )
        for uid, st, cat, leg_cnt in rec_rows:
            bucket = rec_stats_by_user.setdefault(
                uid,
                {
                    "total": 0,
                    "published": 0,
                    "draft": 0,
                    "multi_leg": 0,
                    "categories": [],
                },
            )
            bucket["total"] += 1
            if st in {Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE}:
                bucket["published"] += 1
            elif st == Recommendation.Status.DRAFT:
                bucket["draft"] += 1
            if (leg_cnt or 0) > 1:
                bucket["multi_leg"] += 1
            cat_label = category_labels.get(cat, cat)
            if cat_label and cat_label not in bucket["categories"]:
                bucket["categories"].append(cat_label)

    # Activity counts & latest activity per member in this organization
    activity_count_by_user: dict[int, int] = dict(
        AdminAuditLog.objects.filter(
            organization=organization,
            actor_id__in=user_ids,
        )
        .order_by()
        .values_list("actor_id")
        .annotate(total=Count("id"))
    )
    latest_log_by_user: dict[int, dict] = {}
    for log in (
        AdminAuditLog.objects.filter(
            organization=organization,
            actor_id__in=user_ids,
        )
        .select_related("actor", "organization")
        # The formatter reads after_data but never raw before_data / IP data.
        # Streaming also avoids hydrating the whole audit history before the
        # first latest-per-member row can be consumed.
        .only(
            "actor_id", "actor__first_name", "actor__last_name", "actor__email",
            "organization_id", "organization__name", "action", "entity_type",
            "entity_id", "after_data", "created_at",
        )
        .order_by("-created_at")
        .iterator(chunk_size=256)
    ):
        if log.actor_id not in latest_log_by_user:
            latest_log_by_user[log.actor_id] = format_org_activity_log(log)
            if len(latest_log_by_user) == len(user_ids):
                break

    base_url = build_portal_base_url(request) if request is not None else ""
    cards: list[dict] = []
    for m in memberships:
        role_code = m.role.role_name
        role_label = m.role.get_role_name_display() or role_code
        is_analyst = role_code == Role.RoleName.RESEARCH_ANALYST
        is_support = role_code == Role.RoleName.SUPPORT

        member_detail_path = reverse(
            "org_portal:member_detail",
            kwargs={"organization_slug": organization.slug, "member_id": m.id},
        )
        member_detail_url = f"{base_url}{member_detail_path}" if base_url else member_detail_path

        public_profile_path = ""
        public_profile_url = ""
        if is_active_verified_research_analyst(m):
            _, public_profile_path, public_profile_url = build_analyst_profile_urls(
                m, organization=organization, request=request
            )

        rec_stats = rec_stats_by_user.get(
            m.user_id,
            {"total": 0, "published": 0, "draft": 0, "multi_leg": 0, "categories": []},
        )
        recent_act = latest_log_by_user.get(m.user_id)
        last_active_at = (
            recent_act["created_at"]
            if recent_act and recent_act.get("created_at")
            else m.user.last_login
        )

        role_desc = (m.role.description or "").strip()
        if is_support and not role_desc:
            role_desc = "Member & organization portal support"
        elif not role_desc:
            role_desc = f"{role_label} workspace access"

        cards.append(
            {
                "membership_id": m.id,
                "user_id": m.user_id,
                "display_name": (m.user.full_name or "").strip() or m.user.email,
                "email": m.user.email,
                "role_code": role_code,
                "role_label": role_label,
                "role_description": role_desc,
                "is_analyst": is_analyst,
                "is_support": is_support,
                "is_active": m.is_active,
                "joined_at": m.created_at,
                "last_active_at": last_active_at,
                "specialization": (
                    ", ".join(rec_stats["categories"])
                    if rec_stats["categories"]
                    else "General Research"
                )
                if is_analyst
                else "",
                "rec_total": rec_stats["total"],
                "rec_published": rec_stats["published"],
                "rec_draft": rec_stats["draft"],
                "rec_multi_leg": rec_stats["multi_leg"],
                "activity_count": activity_count_by_user.get(m.user_id, 0),
                "recent_activity": recent_act,
                "member_detail_path": member_detail_path,
                "member_detail_url": member_detail_url,
                "public_profile_path": public_profile_path,
                "public_profile_url": public_profile_url,
            }
        )
    return cards
