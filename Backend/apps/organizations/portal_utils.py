"""Shared utilities and security mixins for Super Admin and tenant portals."""
import logging
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.organizations.models import Organization, OrganizationMembership
from common.permissions import ORG_ADMIN_ROLES, is_platform_super_admin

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
            return redirect(f"{login_url}?next={request.get_full_path()}")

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
        if membership is None:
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
        self.is_org_admin = membership.role.role_name in ORG_ADMIN_ROLES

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

        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs) if hasattr(super(), "get_context_data") else {}
        ctx.update(
            {
                "organization": self.organization,
                "membership": self.membership,
                "is_org_admin": self.is_org_admin,
                "organization_portal_url": build_organization_portal_url(
                    self.request, self.organization
                ),
            }
        )
        return ctx
