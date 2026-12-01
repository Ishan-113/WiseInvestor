"""Django Template Views for Organization-scoped tenant portals (`/o/<slug>/`)."""
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.tokens import default_token_generator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.encoding import force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode
from django.views import View

from apps.accounts.models import Role, User
from apps.audit.models import AdminAuditLog
from apps.audit.services import log_admin_action
from apps.brokers.models import Broker
from apps.organizations import services as org_services
from apps.organizations.forms import (
    MemberCreateForm,
    MemberUpdateForm,
    PasswordSetupForm,
    PortalEmailLoginForm,
    PortalPasswordResetRequestForm,
)
from apps.organizations.models import OrganizationMembership
from apps.organizations.portal_utils import (
    OrganizationPortalMixin,
    dispatch_invite_email,
    paginate_queryset,
    pop_setup_link,
    stash_setup_link,
)
from apps.recommendations.models import Recommendation
from apps.research.models import ResearchArticle
from apps.subscriptions.models import SubscriptionPlan
from common.exceptions import WiseInvestorError
from common.permissions import ORG_ADMIN_ROLES, ORG_MEMBER_ROLES, ORG_STAFF_ROLES
from common.utilities import get_client_ip


def _org_branding(org) -> tuple[str, str]:
    settings_dict = org.settings if isinstance(org.settings, dict) else {}
    logo_url = str(settings_dict.get("logo_url", "") or "").strip()
    welcome_msg = str(settings_dict.get("welcome_message", "") or "").strip()
    return logo_url, welcome_msg


class OrganizationPortalLandingView(OrganizationPortalMixin, View):
    """
    `/o/<organization_slug>/`:
    Displays the organization-branded login page (or redirects to that org's dashboard
    if already authenticated as an active member of this exact organization).
    """

    require_auth = False

    def get(self, request, organization_slug: str):
        if (
            request.user.is_authenticated
            and getattr(request.user, "is_active", False)
            and getattr(request.user, "is_verified", False)
        ):
            has_membership = OrganizationMembership.objects.filter(
                organization=self.organization,
                user=request.user,
                is_active=True,
            ).exists()
            if has_membership:
                return redirect("org_portal:dashboard", organization_slug=self.organization.slug)

        logo_url, welcome_msg = _org_branding(self.organization)
        return render(
            request,
            "authentication/organization_login.html",
            {
                "organization": self.organization,
                "org_logo_url": logo_url,
                "org_welcome_message": welcome_msg,
                "form": PortalEmailLoginForm(),
                "next_url": request.GET.get("next", ""),
            },
        )


class OrganizationPortalLoginView(OrganizationPortalMixin, View):
    """Tenant-specific login handler enforcing organization membership."""

    require_auth = False
    template_name = "authentication/organization_login.html"

    def get(self, request, organization_slug: str):
        return OrganizationPortalLandingView.as_view()(request, organization_slug=organization_slug)

    def post(self, request, organization_slug: str):
        form = PortalEmailLoginForm(request.POST)
        next_url = request.POST.get("next", "")
        logo_url, welcome_msg = _org_branding(self.organization)

        if form.is_valid():
            email = User.objects.normalize_email(form.cleaned_data["email"])
            password = form.cleaned_data["password"]
            candidate_user = User.objects.filter(email__iexact=email).first()
            user = authenticate(request, email=email, password=password)

            if user is None:
                if (
                    candidate_user is not None
                    and not candidate_user.has_usable_password()
                    and OrganizationMembership.objects.filter(
                        organization=self.organization, user=candidate_user, is_active=True
                    ).exists()
                ):
                    form.add_error(
                        None,
                        "Your account has not set a password yet. Click 'Set / Reset Password' below or open the password setup link from your administrator.",
                    )
                else:
                    form.add_error(None, "Invalid email or password.")
            elif not user.is_active:
                form.add_error(None, "Your user account is inactive.")
            elif not user.is_verified:
                form.add_error(None, "Your account email is not verified.")
            else:
                membership = (
                    OrganizationMembership.objects.select_related("role")
                    .filter(organization=self.organization, user=user, is_active=True)
                    .first()
                )
                if membership is None or membership.role.role_name not in ORG_MEMBER_ROLES:
                    form.add_error(
                        None,
                        f"Your account is not an active member of {self.organization.name}.",
                    )
                else:
                    login(request, user)
                    if not form.cleaned_data.get("remember_me"):
                        request.session.set_expiry(0)
                    fallback = reverse(
                        "org_portal:dashboard",
                        kwargs={"organization_slug": self.organization.slug},
                    )
                    target = (
                        next_url
                        if next_url
                        and next_url.startswith(f"/o/{self.organization.slug}/")
                        and url_has_allowed_host_and_scheme(
                            url=next_url,
                            allowed_hosts={request.get_host()},
                            require_https=request.is_secure(),
                        )
                        else fallback
                    )
                    return redirect(target)

        return render(
            request,
            self.template_name,
            {
                "organization": self.organization,
                "org_logo_url": logo_url,
                "org_welcome_message": welcome_msg,
                "form": form,
                "next_url": next_url,
            },
        )


class OrganizationPortalLogoutView(OrganizationPortalMixin, View):
    require_auth = False

    def post(self, request, organization_slug: str):
        logout(request)
        messages.info(request, f"Signed out of {self.organization.name}.")
        return redirect("org_portal:login", organization_slug=self.organization.slug)

    def get(self, request, organization_slug: str):
        logout(request)
        return redirect("org_portal:login", organization_slug=self.organization.slug)


class OrganizationForgotPasswordView(OrganizationPortalMixin, View):
    require_auth = False
    template_name = "authentication/organization_forgot_password.html"

    def get(self, request, organization_slug: str):
        logo_url, _ = _org_branding(self.organization)
        return render(
            request,
            self.template_name,
            {
                "organization": self.organization,
                "org_logo_url": logo_url,
                "form": PortalPasswordResetRequestForm(),
            },
        )

    def post(self, request, organization_slug: str):
        logo_url, _ = _org_branding(self.organization)
        form = PortalPasswordResetRequestForm(request.POST)
        if form.is_valid():
            email = User.objects.normalize_email(form.cleaned_data["email"])
            user = User.objects.filter(email__iexact=email, is_active=True).first()
            if user is not None:
                belongs = OrganizationMembership.objects.filter(
                    organization=self.organization, user=user, is_active=True
                ).exists()
                if belongs:
                    dispatch_invite_email(request, user, organization=self.organization)
            messages.success(
                request,
                f"If {email} is an active member of {self.organization.name}, a password setup link has been sent.",
            )
            return redirect("org_portal:login", organization_slug=self.organization.slug)
        return render(
            request,
            self.template_name,
            {
                "organization": self.organization,
                "org_logo_url": logo_url,
                "form": form,
            },
        )


class OrganizationPasswordSetupView(OrganizationPortalMixin, View):
    require_auth = False
    template_name = "authentication/password_setup.html"

    def _resolve_member(self, uidb64: str, token: str):
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.filter(pk=uid, is_active=True).first()
        except (TypeError, ValueError, OverflowError):
            user = None
        if user is None or not default_token_generator.check_token(user, token):
            return None
        belongs = OrganizationMembership.objects.filter(
            organization=self.organization, user=user, is_active=True
        ).exists()
        return user if belongs else None

    def get(self, request, organization_slug: str, uidb64: str, token: str):
        user = self._resolve_member(uidb64, token)
        return render(
            request,
            self.template_name,
            {
                "portal_title": self.organization.name,
                "target_user": user,
                "valid_link": user is not None,
                "form": PasswordSetupForm(user=user) if user else None,
            },
        )

    def post(self, request, organization_slug: str, uidb64: str, token: str):
        user = self._resolve_member(uidb64, token)
        if user is None:
            return render(
                request,
                self.template_name,
                {"portal_title": self.organization.name, "valid_link": False},
                status=400,
            )
        form = PasswordSetupForm(request.POST, user=user)
        if form.is_valid():
            user.set_password(form.cleaned_data["new_password1"])
            user.is_verified = True
            user.save(update_fields=["password", "is_verified", "updated_at"])
            messages.success(
                request,
                f"Password set for {self.organization.name}. Please sign in.",
            )
            return redirect("org_portal:login", organization_slug=self.organization.slug)
        return render(
            request,
            self.template_name,
            {
                "portal_title": self.organization.name,
                "target_user": user,
                "valid_link": True,
                "form": form,
            },
        )


class OrganizationDashboardView(OrganizationPortalMixin, View):
    require_auth = True
    template_name = "organization/dashboard.html"

    def get(self, request, organization_slug: str):
        members_qs = OrganizationMembership.objects.filter(organization=self.organization)
        total_members = members_qs.count()
        active_members = members_qs.filter(is_active=True).count()
        org_brokers = Broker.objects.filter(organization=self.organization, is_active=True)
        org_plans = SubscriptionPlan.objects.filter(organization=self.organization, is_active=True)
        org_recs = Recommendation.objects.filter(organization=self.organization)
        org_articles = ResearchArticle.objects.filter(organization=self.organization)
        recent_logs = AdminAuditLog.objects.filter(organization=self.organization).select_related(
            "actor"
        )[:8]

        role_breakdown = list(
            members_qs.filter(is_active=True)
            .values("role__role_name")
            .annotate(total=Count("id"))
            .order_by("role__role_name")
        )
        role_chart = {
            "type": "doughnut",
            "labels": [row["role__role_name"] for row in role_breakdown] or ["Members"],
            "datasets": [
                {
                    "data": [row["total"] for row in role_breakdown] or [active_members],
                    "backgroundColor": ["#2563EB", "#16A34A", "#D97706", "#7C3AED"],
                }
            ],
        }

        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_dashboard",
                "page_title": f"{self.organization.name} Dashboard",
                "org_stats": {
                    "total_members": total_members,
                    "active_members": active_members,
                    "broker_count": org_brokers.count(),
                    "plan_count": org_plans.count(),
                    "recommendation_count": org_recs.count(),
                    "research_count": org_articles.count(),
                },
                "role_chart": role_chart,
                "recent_members": members_qs.select_related("user", "role").order_by("-created_at")[:6],
                "recent_logs": recent_logs,
            },
        )


class OrganizationMemberListView(OrganizationPortalMixin, View):
    require_auth = True
    require_org_admin = True
    template_name = "organization/members/list.html"

    def get(self, request, organization_slug: str):
        qs = (
            OrganizationMembership.objects.filter(organization=self.organization)
            .select_related("user", "role")
            .order_by("-is_active", "role__role_name", "user__email")
        )
        q = (request.GET.get("q") or "").strip()
        status_filter = (request.GET.get("status") or "").strip()
        if q:
            qs = qs.filter(
                Q(user__email__icontains=q)
                | Q(user__first_name__icontains=q)
                | Q(user__last_name__icontains=q)
            )
        if status_filter == "active":
            qs = qs.filter(is_active=True)
        elif status_filter == "inactive":
            qs = qs.filter(is_active=False)

        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"{self.organization.name} Members",
                "pending_setup": pop_setup_link(request),
                "search_query": q,
                "status_filter": status_filter,
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class OrganizationMemberCreateView(OrganizationPortalMixin, View):
    require_auth = True
    require_org_admin = True
    template_name = "organization/members/form.html"

    def get(self, request, organization_slug: str):
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"Add Member — {self.organization.name}",
                "mode": "create",
                "form": MemberCreateForm(),
            },
        )

    def post(self, request, organization_slug: str):
        form = MemberCreateForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                user, created = org_services._get_or_create_org_user(
                    email=cd["email"],
                    password=cd.get("password") or "",
                    first_name=cd["first_name"],
                    last_name=cd.get("last_name") or "",
                    is_staff=cd["role_name"] in ORG_STAFF_ROLES,
                    allow_invite_without_password=True,
                )
                membership, _ = org_services.add_or_update_member(
                    organization=self.organization,
                    user=user,
                    role_name=cd["role_name"],
                    invited_by=request.user,
                    is_active=cd.get("is_active", True),
                    is_default=not OrganizationMembership.objects.filter(
                        user=user, is_default=True
                    ).exists(),
                )
            except WiseInvestorError as exc:
                form.add_error(None, exc.message)
            else:
                log_admin_action(
                    actor=request.user,
                    action="ORG_PORTAL_MEMBER_SAVED",
                    entity_type="OrganizationMembership",
                    entity_id=membership.id,
                    organization=self.organization,
                    after_data={"email": user.email, "role": cd["role_name"]},
                    ip_address=get_client_ip(request),
                )
                if not user.has_usable_password():
                    stash_setup_link(request, user, organization=self.organization)
                    messages.info(request, f"Password setup link generated for {user.email}.")
                messages.success(request, f"Member {user.email} saved in {self.organization.name}.")
                return redirect("org_portal:member_list", organization_slug=self.organization.slug)

        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"Add Member — {self.organization.name}",
                "mode": "create",
                "form": form,
            },
        )


class OrganizationMemberDetailView(OrganizationPortalMixin, View):
    require_auth = True
    require_org_admin = True
    template_name = "organization/members/detail.html"

    def get(self, request, organization_slug: str, member_id: int):
        member = get_object_or_404(
            OrganizationMembership.objects.select_related("user", "role"),
            id=member_id,
            organization=self.organization,
        )
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"Member Details — {member.user.email}",
                "member": member,
            },
        )


class OrganizationMemberEditView(OrganizationPortalMixin, View):
    require_auth = True
    require_org_admin = True
    template_name = "organization/members/form.html"

    def _get_member(self, member_id: int) -> OrganizationMembership:
        return get_object_or_404(
            OrganizationMembership.objects.select_related("user", "role"),
            id=member_id,
            organization=self.organization,
        )

    def get(self, request, organization_slug: str, member_id: int):
        member = self._get_member(member_id)
        form = MemberUpdateForm(
            initial={
                "first_name": member.user.first_name,
                "last_name": member.user.last_name,
                "role_name": member.role.role_name,
                "is_active": member.is_active,
            }
        )
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"Edit Member — {member.user.email}",
                "mode": "edit",
                "member": member,
                "form": form,
            },
        )

    def post(self, request, organization_slug: str, member_id: int):
        member = self._get_member(member_id)
        form = MemberUpdateForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            if member.user_id == request.user.id and not cd.get("is_active", False):
                form.add_error(None, "You cannot deactivate your own organization membership.")
            elif (
                member.role.role_name in ORG_ADMIN_ROLES
                and (not cd.get("is_active", False) or cd["role_name"] not in ORG_ADMIN_ROLES)
                and not OrganizationMembership.objects.filter(
                    organization=self.organization,
                    role__role_name__in=ORG_ADMIN_ROLES,
                    is_active=True,
                )
                .exclude(id=member.id)
                .exists()
            ):
                form.add_error(None, "Cannot remove or deactivate the last active organization admin.")
            else:
                member.user.first_name = cd["first_name"].strip()
                member.user.last_name = (cd.get("last_name") or "").strip()
                member.user.save(update_fields=["first_name", "last_name", "updated_at"])
                org_services.add_or_update_member(
                    organization=self.organization,
                    user=member.user,
                    role_name=cd["role_name"],
                    is_active=cd.get("is_active", False),
                )
                log_admin_action(
                    actor=request.user,
                    action="ORG_PORTAL_MEMBER_UPDATED",
                    entity_type="OrganizationMembership",
                    entity_id=member.id,
                    organization=self.organization,
                    after_data={"role": cd["role_name"], "is_active": cd.get("is_active", False)},
                    ip_address=get_client_ip(request),
                )
                messages.success(request, f"Updated {member.user.email}.")
                return redirect(
                    "org_portal:member_detail",
                    organization_slug=self.organization.slug,
                    member_id=member.id,
                )

        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"Edit Member — {member.user.email}",
                "mode": "edit",
                "member": member,
                "form": form,
            },
        )


class OrganizationMemberToggleActiveView(OrganizationPortalMixin, View):
    require_auth = True
    require_org_admin = True

    def post(self, request, organization_slug: str, member_id: int):
        member = get_object_or_404(
            OrganizationMembership.objects.select_related("user", "role"),
            id=member_id,
            organization=self.organization,
        )
        if member.user_id == request.user.id:
            messages.error(request, "You cannot deactivate your own membership.")
            return redirect("org_portal:member_list", organization_slug=self.organization.slug)
        member.is_active = not member.is_active
        member.save(update_fields=["is_active", "updated_at"])
        messages.success(request, f"Updated status for {member.user.email}.")
        return redirect("org_portal:member_list", organization_slug=self.organization.slug)


class OrganizationMemberSendSetupView(OrganizationPortalMixin, View):
    require_auth = True
    require_org_admin = True

    def post(self, request, organization_slug: str, member_id: int):
        member = get_object_or_404(
            OrganizationMembership.objects.select_related("user"),
            id=member_id,
            organization=self.organization,
        )
        stash_setup_link(request, member.user, organization=self.organization)
        messages.success(
            request,
            f"Password setup link generated for {member.user.email}. Copy or open it below.",
        )
        return redirect("org_portal:member_list", organization_slug=self.organization.slug)
