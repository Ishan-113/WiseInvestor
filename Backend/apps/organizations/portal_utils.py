"""Shared utilities and security mixins for Super Admin and tenant portals."""
import hashlib
import logging
from urllib.parse import unquote, urlencode, urlparse

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db.models import Q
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
        "nav_key": "org_profile",
        "label": "Organisation Profile",
        "url_name": "org_portal:profile",
        "permissions": ("organizations.change_organization",),
        "icon": '<path d="M3 21h18"/><path d="M5 21V7l8-4v18"/><path d="M19 21V11l-6-4"/><path d="M9 9h1"/><path d="M9 13h1"/><path d="M9 17h1"/>',
    },
    {
        "nav_key": "org_members",
        "label": "Admin Management",
        "url_name": "org_portal:member_list",
        "fallback_create_url_name": "org_portal:member_create",
        "permissions": (
            "organizations.view_organizationmembership",
            "organizations.add_organizationmembership",
            "organizations.change_organizationmembership",
        ),
        "icon": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    },
    {
        "nav_key": "org_users",
        "label": "Users",
        "url_name": "org_portal:user_list",
        "permissions": ("accounts.view_user",),
        "icon": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    },
    {
        "nav_key": "org_brokers",
        "label": "Brokers",
        "url_name": "org_portal:broker_list",
        "permissions": ("brokers.view_broker",),
        "icon": '<path d="M3 22h18"/><path d="M6 18v-7"/><path d="M10 18v-7"/><path d="M14 18v-7"/><path d="M18 18v-7"/><polygon points="12 2 20 7 4 7"/>',
    },
    {
        "nav_key": "org_instruments",
        "label": "Instruments",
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
        "nav_key": "org_workspace",
        "label": "My Workspace",
        "url_name": "org_portal:researcher_workspace",
        "permissions": (
            "recommendations.add_recommendation",
            "recommendations.change_recommendation",
        ),
        "icon": '<path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/>',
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
        "nav_key": "org_audit",
        "label": "Audit Logs",
        "url_name": "org_portal:audit_list",
        "permissions": ("audit.view_adminauditlog",),
        "icon": '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    },
    {
        "nav_key": "org_settings",
        "label": "Settings",
        "url_name": "org_portal:settings_list",
        "permissions": (
            "configuration.view_systemsetting",
            "configuration.change_systemsetting",
            "configuration.add_systemsetting",
        ),
        "icon": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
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
    | Q(content_type__app_label="audit", codename__in=["view_adminauditlog"])
    | Q(content_type__app_label="configuration", codename__in=[
        "view_systemsetting",
        "add_systemsetting",
        "change_systemsetting",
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
                "url": reverse(url_name, kwargs={"organization_slug": organization.slug}),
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
                (
                    "recommendations.add_recommendation",
                    "recommendations.change_recommendation",
                    "recommendations.view_recommendation",
                ),
                membership=membership,
            )
        ):
            return reverse(
                "org_portal:researcher_workspace",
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
) -> list[dict[str, str]]:
    """
    Return all active, verified Research Analysts in `organization` with their
    public profile URL (`/o/<organization_slug>/analysts/<analyst_slug>/`).
    """
    memberships = (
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
    rows: list[dict[str, str]] = []
    for m in memberships:
        analyst_slug, profile_path, profile_url = build_analyst_profile_urls(
            m, organization=organization, request=request
        )
        rows.append(
            {
                "display_name": m.user.full_name or "Research Analyst",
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
        ("recommendations", "add_recommendation"),
        ("recommendations", "change_recommendation"),
        ("research", "view_researcharticle"),
        ("audit", "view_adminauditlog"),
        ("configuration", "view_systemsetting"),
        ("configuration", "add_systemsetting"),
        ("configuration", "change_systemsetting"),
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
        ("recommendations", "add_recommendation"),
        ("recommendations", "change_recommendation"),
        ("research", "view_researcharticle"),
        ("audit", "view_adminauditlog"),
        ("configuration", "view_systemsetting"),
        ("configuration", "add_systemsetting"),
        ("configuration", "change_systemsetting"),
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
    org_label = organization.name if organization else "WiseInvestor"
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
        return super().dispatch(request, *args, **kwargs)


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

        return super().dispatch(request, *args, **kwargs)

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
                "can_add_recommendation": user_has_any_perm(
                    user, ("recommendations.add_recommendation",), membership=mem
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
                "is_research_analyst": bool(
                    mem and mem.role.role_name == Role.RoleName.RESEARCH_ANALYST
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
                    if (
                        mem
                        and mem.is_active
                        and mem.role.role_name == Role.RoleName.RESEARCH_ANALYST
                    )
                    else ""
                ),
                "organization_portal_url": build_organization_portal_url(
                    self.request, self.organization
                ),
            }
        )
        return ctx
