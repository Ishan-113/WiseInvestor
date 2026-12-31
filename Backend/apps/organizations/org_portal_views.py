"""Django Template Views for Organization-scoped tenant portals (`/o/<slug>/`)."""
from urllib.parse import urlparse

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import Permission
from django.contrib.auth.tokens import default_token_generator
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views import View

from apps.accounts.models import Role, User
from apps.audit.models import AdminAuditLog
from apps.audit.services import log_admin_action
from apps.brokers.models import Broker
from django.http import HttpResponse, HttpResponseForbidden
from apps.configuration.models import RiskDisclosure, SystemSetting
from apps.instruments.models import Exchange, Instrument
from apps.organizations import services as org_services
from apps.organizations.forms import (
    MemberCreateForm,
    MemberUpdateForm,
    OrgProfileUpdateForm,
    OrgSystemSettingForm,
    PasswordSetupForm,
    PortalEmailLoginForm,
    PortalPasswordResetRequestForm,
)
from apps.organizations.ip_allocation import pending_static_ip_requests
from apps.organizations.models import OrganizationMembership
from apps.organizations.portal_utils import (
    ORG_PORTAL_PERMISSION_FILTER,
    ROLE_GROUP_DEFAULT_PERMISSIONS,
    OrganizationPortalMixin,
    attach_analyst_profile_urls,
    dispatch_invite_email,
    format_org_activity_log,
    get_active_org_research_analysts,
    get_first_permitted_org_url,
    get_org_member_workspace_cards,
    is_safe_org_redirect,
    paginate_queryset,
    pop_setup_link,
    stash_setup_link,
    user_has_any_perm,
)
from apps.recommendations.models import Recommendation
from apps.research.models import ResearchArticle
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from common.exceptions import WiseInvestorError
from common.permissions import (
    ORG_ADMIN_ROLES,
    ORG_MEMBER_ROLES,
    ORG_STAFF_ROLES,
    is_platform_super_admin,
)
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
        raw_next = request.GET.get("next", "")
        safe_next = (
            raw_next.strip()
            if is_safe_org_redirect(request, self.organization, raw_next)
            else ""
        )
        landing_path = reverse(
            "org_portal:landing",
            kwargs={"organization_slug": self.organization.slug},
        )
        login_path = reverse(
            "org_portal:login",
            kwargs={"organization_slug": self.organization.slug},
        )
        if safe_next and urlparse(safe_next).path in {landing_path, login_path}:
            safe_next = ""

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
            if has_membership or is_platform_super_admin(request.user):
                return redirect(
                    safe_next or get_first_permitted_org_url(request.user, self.organization)
                )

        logo_url, welcome_msg = _org_branding(self.organization)
        return render(
            request,
            "authentication/organization_login.html",
            {
                "organization": self.organization,
                "org_logo_url": logo_url,
                "org_welcome_message": welcome_msg,
                "form": PortalEmailLoginForm(),
                "next_url": safe_next,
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
            from apps.accounts.identity import find_identity
            candidate_user = find_identity(organization=self.organization, email__iexact=email)
            user = authenticate(request, email=email, password=password, organization=self.organization)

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
                is_super = is_platform_super_admin(user)
                if not is_super and (
                    membership is None or membership.role.role_name not in ORG_MEMBER_ROLES
                ):
                    form.add_error(
                        None,
                        f"Your account is not an active member of {self.organization.name}.",
                    )
                else:
                    login(request, user)
                    if not form.cleaned_data.get("remember_me"):
                        request.session.set_expiry(0)
                    fallback = get_first_permitted_org_url(user, self.organization)
                    target = fallback
                    if is_safe_org_redirect(request, self.organization, next_url):
                        candidate = next_url.strip()
                        landing_path = reverse(
                            "org_portal:landing",
                            kwargs={"organization_slug": self.organization.slug},
                        )
                        login_path = reverse(
                            "org_portal:login",
                            kwargs={"organization_slug": self.organization.slug},
                        )
                        if urlparse(candidate).path not in {landing_path, login_path}:
                            target = candidate
                    return redirect(target)

        safe_next = next_url if is_safe_org_redirect(request, self.organization, next_url) else ""
        return render(
            request,
            self.template_name,
            {
                "organization": self.organization,
                "org_logo_url": logo_url,
                "org_welcome_message": welcome_msg,
                "form": form,
                "next_url": safe_next,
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
            from apps.accounts.identity import find_identity
            user = find_identity(organization=self.organization, email__iexact=email, is_active=True)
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
    required_permissions = ("organizations.view_organization",)
    template_name = "organization/dashboard.html"

    def get(self, request, organization_slug: str):
        members_qs = OrganizationMembership.objects.filter(organization=self.organization)
        org_brokers = Broker.objects.filter(organization=self.organization, is_active=True)
        org_plans = SubscriptionPlan.objects.filter(organization=self.organization, is_active=True)
        org_recs = Recommendation.objects.filter(organization=self.organization)
        org_articles = ResearchArticle.objects.filter(organization=self.organization)
        recent_logs = AdminAuditLog.objects.filter(organization=self.organization).select_related(
            "actor"
        )[:8]

        ctx = self.get_context_data()
        is_analyst_only = bool(
            ctx.get("is_research_analyst") and not ctx.get("is_org_admin")
        )
        status_recs_qs = (
            org_recs.filter(created_by=request.user) if is_analyst_only else org_recs
        )
        rec_raw_counts = dict(
            status_recs_qs.order_by().values_list("status").annotate(total=Count("id"))
        )
        rec_status_breakdown = [
            {
                "key": Recommendation.Status.ACTIVE,
                "label": "Active",
                "count": rec_raw_counts.get(Recommendation.Status.ACTIVE, 0),
                "tone": "success",
            },
            {
                "key": Recommendation.Status.PUBLISHED,
                "label": "Published",
                "count": rec_raw_counts.get(Recommendation.Status.PUBLISHED, 0),
                "tone": "info",
            },
            {
                "key": Recommendation.Status.REVIEW,
                "label": "In Review",
                "count": rec_raw_counts.get(Recommendation.Status.REVIEW, 0),
                "tone": "warning",
            },
            {
                "key": Recommendation.Status.DRAFT,
                "label": "Draft",
                "count": rec_raw_counts.get(Recommendation.Status.DRAFT, 0),
                "tone": "neutral",
            },
            {
                "key": Recommendation.Status.PAUSED,
                "label": "Paused",
                "count": rec_raw_counts.get(Recommendation.Status.PAUSED, 0),
                "tone": "warning",
            },
            {
                "key": Recommendation.Status.CLOSED,
                "label": "Closed",
                "count": rec_raw_counts.get(Recommendation.Status.CLOSED, 0),
                "tone": "neutral",
            },
            {
                "key": Recommendation.Status.CANCELLED,
                "label": "Cancelled",
                "count": rec_raw_counts.get(Recommendation.Status.CANCELLED, 0),
                "tone": "danger",
            },
        ]
        if (request.GET.get("format") or "").strip().lower() == "json":
            response = JsonResponse(
                {
                    "recommendation_count": sum(rec_raw_counts.values()),
                    "rec_status_breakdown": rec_status_breakdown,
                }
            )
            response["Cache-Control"] = "no-store"
            return response

        member_counts = members_qs.aggregate(
            total=Count("id"), active=Count("id", filter=Q(is_active=True))
        )
        total_members = member_counts["total"]
        active_members = member_counts["active"]
        broker_count = org_brokers.count()
        plan_count = org_plans.count()

        if ctx["is_org_admin"] and ctx["can_toggle_broker"]:
            ctx["pending_static_ip_requests"] = pending_static_ip_requests(self.organization)

        published_articles_count = org_articles.filter(
            status=ResearchArticle.Status.PUBLISHED
        ).count()

        member_q = (request.GET.get("member_q") or "").strip()
        member_role = (request.GET.get("member_role") or "").strip().upper()
        member_sort = (request.GET.get("member_sort") or "newest").strip().lower()
        member_workspace_cards = []
        if ctx["can_view_member"]:
            member_workspace_cards = get_org_member_workspace_cards(
                self.organization,
                request=request,
                q=member_q,
                role_filter=member_role,
                sort_by=member_sort,
            )
        analysts_directory_path = reverse(
            "org_portal:analyst_list",
            kwargs={"organization_slug": self.organization.slug},
        )

        if ctx.get("is_research_analyst") and ctx.get("can_add_recommendation"):
            from apps.recommendations.v55 import portal
            ctx["v55_today"] = portal.snapshot(portal.journal(self.organization), portal.paper.now().date())

        workspace_ctx = {"show_researcher_workspace": False}
        can_review_recommendations = (
            ctx.get("is_org_admin") and ctx.get("can_view_recommendation")
        )
        if ctx.get("can_add_recommendation") or can_review_recommendations:
            ws_base_qs = Recommendation.objects.filter(organization=self.organization)
            if not ctx.get("is_org_admin"):
                ws_base_qs = ws_base_qs.filter(created_by=request.user)
            ws_base_qs = (
                ws_base_qs.select_related("exchange", "created_by")
                .prefetch_related("legs__instrument__exchange")
                .annotate(leg_count=Count("legs"))
                .order_by("-updated_at", "-created_at")
            )
            ws_count_qs = Recommendation.objects.filter(organization=self.organization)
            if not ctx.get("is_org_admin"):
                ws_count_qs = ws_count_qs.filter(created_by=request.user)
            ws_raw_counts = dict(
                ws_count_qs.order_by().values_list("status").annotate(total=Count("id"))
            )
            status_counts = {
                "ALL": sum(ws_raw_counts.values()),
                "DRAFT": ws_raw_counts.get(Recommendation.Status.DRAFT, 0),
                "REVIEW": ws_raw_counts.get(Recommendation.Status.REVIEW, 0),
                "PUBLISHED": ws_raw_counts.get(Recommendation.Status.PUBLISHED, 0),
                "ACTIVE": ws_raw_counts.get(Recommendation.Status.ACTIVE, 0),
                "PAUSED": ws_raw_counts.get(Recommendation.Status.PAUSED, 0),
                "CLOSED": ws_raw_counts.get(Recommendation.Status.CLOSED, 0),
                "CANCELLED": ws_raw_counts.get(Recommendation.Status.CANCELLED, 0),
            }
            ws_qs = ws_base_qs
            q = (request.GET.get("q") or "").strip()
            status_filter = (request.GET.get("status") or "").strip().upper()
            if q:
                ws_qs = ws_qs.filter(
                    Q(title__icontains=q)
                    | Q(recommendation_code__icontains=q)
                    | Q(underlying_symbol__icontains=q)
                )
            if status_filter:
                ws_qs = ws_qs.filter(status=status_filter)

            pending_review_org_count = 0
            if ctx.get("is_org_admin"):
                pending_review_org_count = rec_raw_counts.get(
                    Recommendation.Status.REVIEW, 0
                )

            page_obj, query_string = paginate_queryset(request, ws_qs, per_page=15)
            workspace_ctx = {
                "show_researcher_workspace": True,
                "search_query": q,
                "status_filter": status_filter,
                "status_choices": Recommendation.Status.choices,
                "status_counts": status_counts,
                "pending_review_org_count": pending_review_org_count,
                "editable_statuses": {
                    Recommendation.Status.DRAFT,
                    Recommendation.Status.PUBLISHED,
                    Recommendation.Status.ACTIVE,
                    Recommendation.Status.PAUSED,
                },
                "author_editable_statuses": {Recommendation.Status.DRAFT},
                "page_obj": page_obj,
                "query_string": query_string,
            }

        show_recent_activity = not (
            ctx.get("membership")
            and ctx["membership"].role.role_name == Role.RoleName.RESEARCH_ANALYST
        )
        analyst_recent_logs = []
        if is_analyst_only:
            analyst_logs_qs = (
                AdminAuditLog.objects.filter(
                    organization=self.organization,
                    actor=request.user,
                )
                .select_related("actor", "organization")
                .order_by("-created_at")[:8]
            )
            analyst_recent_logs = [
                format_org_activity_log(log) for log in analyst_logs_qs
            ]

        # Member dashboard access does not grant internal audit register access.
        can_view_recent_activity = user_has_any_perm(
            request.user, ("audit.view_adminauditlog",), membership=ctx.get("membership")
        )
        if not can_view_recent_activity:
            recent_logs = []
        formatted_recent_logs = [
            format_org_activity_log(log) for log in recent_logs
        ]

        return render(
            request,
            self.template_name,
            {
                **ctx,
                **workspace_ctx,
                "active_nav": "org_dashboard",
                "page_title": f"{self.organization.name} Dashboard",
                "org_stats": {
                    "total_members": total_members,
                    "active_members": active_members,
                    "broker_count": broker_count,
                    "plan_count": plan_count,
                    "recommendation_count": org_recs.count(),
                    "research_count": org_articles.count(),
                    "published_articles_count": published_articles_count,
                },
                "rec_status_breakdown": rec_status_breakdown,
                "status_overview_subtitle": (
                    f"Your live recommendation statuses in {self.organization.name}"
                    if is_analyst_only
                    else f"Live recommendation & tenant module statuses for {self.organization.name}"
                ),
                "status_total_calls": sum(rec_raw_counts.values()),
                "status_summary_badges": [
                    {"label": "Active Members", "value": active_members, "tone": "success"},
                    {"label": "Active Brokers", "value": broker_count, "tone": "success"},
                    {"label": "Published Articles", "value": published_articles_count, "tone": "info"},
                    {"label": "Active Plans", "value": plan_count, "tone": "neutral"},
                ],
                "show_recent_activity": show_recent_activity,
                "can_view_recent_activity": can_view_recent_activity,
                "recent_members": members_qs.select_related("user", "role").order_by("-created_at")[:6],
                "recent_logs": recent_logs,
                "formatted_recent_logs": formatted_recent_logs,
                "analyst_recent_logs": analyst_recent_logs,
                "member_workspace_cards": member_workspace_cards,
                "member_q": member_q,
                "member_role": member_role,
                "member_sort": member_sort,
                "member_role_choices": [
                    (Role.RoleName.ORG_ADMIN, Role.RoleName.ORG_ADMIN.label),
                    (Role.RoleName.ORG_MEMBER, Role.RoleName.ORG_MEMBER.label),
                    (Role.RoleName.SUPPORT, Role.RoleName.SUPPORT.label),
                    (Role.RoleName.RESEARCH_ANALYST, Role.RoleName.RESEARCH_ANALYST.label),
                ],
                "analysts_directory_path": analysts_directory_path,
            },
        )


def _assignable_org_permissions(actor):
    """Return org-portal Django Permissions that `actor` is allowed to grant."""
    qs = Permission.objects.filter(ORG_PORTAL_PERMISSION_FILTER).select_related("content_type").order_by(
        "content_type__app_label", "codename"
    )
    if is_platform_super_admin(actor):
        return qs
    allowed_ids = [
        perm.id for perm in qs if actor.has_perm(f"{perm.content_type.app_label}.{perm.codename}")
    ]
    return qs.filter(id__in=allowed_ids)


class OrganizationMemberListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = (
        "organizations.view_organizationmembership",
        "organizations.add_organizationmembership",
        "organizations.change_organizationmembership",
    )
    template_name = "organization/members/list.html"
    analysts_only = False

    def get(self, request, organization_slug: str):
        qs = (
            OrganizationMembership.objects.filter(organization=self.organization)
            .select_related("user", "role")
            .order_by("-is_active", "role__role_name", "user__email")
        )
        if self.analysts_only:
            qs = qs.filter(role__role_name=Role.RoleName.RESEARCH_ANALYST)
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
        attach_analyst_profile_urls(
            page_obj.object_list, self.organization, request=request
        )
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"{self.organization.name} Research Analysts" if self.analysts_only else f"{self.organization.name} Members",
                "analysts_only": self.analysts_only,
                "pending_setup": pop_setup_link(request),
                "search_query": q,
                "status_filter": status_filter,
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class OrganizationMemberCreateView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("organizations.add_organizationmembership",)
    template_name = "organization/members/form.html"
    analysts_only = False

    def _form(self, request, data=None):
        options = {"permissions_qs": _assignable_org_permissions(request.user)}
        if self.analysts_only:
            options["allowed_role_choices"] = [(Role.RoleName.RESEARCH_ANALYST, "Research Analyst")]
            options["initial"] = {"role_name": Role.RoleName.RESEARCH_ANALYST}
            options["permissions_qs"] = Permission.objects.none()
        return MemberCreateForm(data, **options)

    def get(self, request, organization_slug: str):
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"Add Member — {self.organization.name}",
                "mode": "create",
                "form": self._form(request),
                "analysts_only": self.analysts_only,
            },
        )

    def post(self, request, organization_slug: str):
        perms_qs = _assignable_org_permissions(request.user)
        form = self._form(request, request.POST)
        if self.analysts_only and form.is_valid() and OrganizationMembership.objects.filter(
            organization=self.organization, user__email__iexact=form.cleaned_data["email"]
        ).exists():
            form.add_error("email", "This account is already a member. Manage its role in User Management.")
        if form.is_valid():
            cd = form.cleaned_data
            try:
                user, created = org_services._get_or_create_org_user(
                    organization=self.organization, email=cd["email"],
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
                selected_perms = cd.get("permissions")
                if not self.analysts_only and "_permissions_submitted" in request.POST:
                    user.user_permissions.remove(*perms_qs)
                    if selected_perms:
                        user.user_permissions.add(*selected_perms)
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
                if user_has_any_perm(
                    request.user,
                    ("organizations.view_organizationmembership",),
                    membership=self.membership,
                ):
                    return redirect("org_portal:research_analyst_members" if self.analysts_only else "org_portal:member_list", organization_slug=self.organization.slug)
                return redirect("org_portal:research_analyst_create" if self.analysts_only else "org_portal:member_create", organization_slug=self.organization.slug)

        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"Add Member — {self.organization.name}",
                "mode": "create",
                "form": form,
                "analysts_only": self.analysts_only,
            },
        )


class OrganizationMemberDetailView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("organizations.view_organizationmembership",)
    template_name = "organization/members/detail.html"

    def get(self, request, organization_slug: str, member_id: int):
        member = get_object_or_404(
            OrganizationMembership.objects.select_related("user", "role"),
            id=member_id,
            organization=self.organization,
        )
        attach_analyst_profile_urls([member], self.organization, request=request)

        recent_logs_qs = (
            AdminAuditLog.objects.filter(
                organization=self.organization,
                actor=member.user,
            )
            .select_related("actor", "organization")
            .order_by("-created_at")
        )
        activity_count = recent_logs_qs.count()
        formatted_recent_logs = [
            format_org_activity_log(log) for log in recent_logs_qs[:10]
        ]
        last_active_at = (
            formatted_recent_logs[0]["created_at"]
            if formatted_recent_logs
            else member.user.last_login
        )

        is_analyst = member.role.role_name == Role.RoleName.RESEARCH_ANALYST
        analyst_stats = None
        member_recommendations = []
        specialization = ""
        if is_analyst:
            recs_qs = (
                Recommendation.objects.filter(
                    organization=self.organization,
                    created_by=member.user,
                )
                .select_related("exchange")
                .annotate(leg_count=Count("legs"))
                .order_by("-updated_at", "-created_at")
            )
            cat_labels = dict(Recommendation.Category.choices)
            cats: list[str] = []
            for cat in recs_qs.order_by().values_list("category", flat=True).distinct():
                lbl = cat_labels.get(cat, cat)
                if lbl and lbl not in cats:
                    cats.append(lbl)
            specialization = ", ".join(cats) if cats else "General Research"
            analyst_stats = {
                "total": recs_qs.count(),
                "published": recs_qs.filter(
                    status__in=[
                        Recommendation.Status.PUBLISHED,
                        Recommendation.Status.ACTIVE,
                    ]
                ).count(),
                "draft": recs_qs.filter(status=Recommendation.Status.DRAFT).count(),
                "multi_leg": recs_qs.filter(leg_count__gt=1).count(),
            }
            member_recommendations = list(recs_qs[:20])

        perms_qs = _assignable_org_permissions(request.user)
        granted_permissions = [
            p
            for p in perms_qs
            if member.user.has_perm(f"{p.content_type.app_label}.{p.codename}")
        ]

        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_members",
                "page_title": f"{member.user.full_name or member.user.email} — Member Profile",
                "member": member,
                "is_analyst": is_analyst,
                "specialization": specialization,
                "analyst_stats": analyst_stats,
                "member_recommendations": member_recommendations,
                "activity_count": activity_count,
                "last_active_at": last_active_at,
                "formatted_recent_logs": formatted_recent_logs,
                "granted_permissions": granted_permissions,
            },
        )


class OrganizationMemberEditView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("organizations.change_organizationmembership",)
    template_name = "organization/members/form.html"

    def _get_member(self, member_id: int) -> OrganizationMembership:
        return get_object_or_404(
            OrganizationMembership.objects.select_related("user", "role"),
            id=member_id,
            organization=self.organization,
        )

    def get(self, request, organization_slug: str, member_id: int):
        member = self._get_member(member_id)
        perms_qs = _assignable_org_permissions(request.user)
        current_perm_ids = [
            p.id
            for p in perms_qs
            if member.user.has_perm(f"{p.content_type.app_label}.{p.codename}")
        ]
        form = MemberUpdateForm(
            permissions_qs=perms_qs,
            initial={
                "first_name": member.user.first_name,
                "last_name": member.user.last_name,
                "role_name": member.role.role_name,
                "is_active": member.is_active,
                "permissions": current_perm_ids,
            },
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
        perms_qs = _assignable_org_permissions(request.user)
        form = MemberUpdateForm(request.POST, permissions_qs=perms_qs)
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
                if "permissions" in request.POST or "_permissions_submitted" in request.POST:
                    member.user.user_permissions.remove(*perms_qs)
                    if cd.get("permissions"):
                        member.user.user_permissions.add(*cd["permissions"])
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
    required_permissions = ("organizations.change_organizationmembership",)

    def post(self, request, organization_slug: str, member_id: int):
        member = get_object_or_404(
            OrganizationMembership.objects.select_related("user", "role"),
            id=member_id,
            organization=self.organization,
        )
        if member.user_id == request.user.id:
            messages.error(request, "You cannot deactivate your own membership.")
            return redirect("org_portal:research_analyst_members" if request.POST.get("analysts_only") == "1" else "org_portal:member_list", organization_slug=self.organization.slug)
        member.is_active = not member.is_active
        member.save(update_fields=["is_active", "updated_at"])
        messages.success(request, f"Updated status for {member.user.email}.")
        return redirect("org_portal:research_analyst_members" if request.POST.get("analysts_only") == "1" else "org_portal:member_list", organization_slug=self.organization.slug)


class OrganizationMemberSendSetupView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = (
        "organizations.add_organizationmembership",
        "organizations.change_organizationmembership",
    )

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
        return redirect("org_portal:research_analyst_members" if request.POST.get("analysts_only") == "1" else "org_portal:member_list", organization_slug=self.organization.slug)


class OrganizationProfileView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("organizations.change_organization",)
    template_name = "organization/profile.html"

    def _initial_form(self) -> OrgProfileUpdateForm:
        settings_dict = (
            self.organization.settings if isinstance(self.organization.settings, dict) else {}
        )
        return OrgProfileUpdateForm(
            initial={
                "name": self.organization.name,
                "contact_email": self.organization.contact_email,
                "description": self.organization.description,
                "logo_url": settings_dict.get("logo_url", ""),
                "welcome_message": settings_dict.get("welcome_message", ""),
            }
        )

    def get(self, request, organization_slug: str):
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_profile",
                "page_title": f"{self.organization.name} Profile",
                "form": self._initial_form(),
            },
        )

    def post(self, request, organization_slug: str):
        form = OrgProfileUpdateForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            settings_dict = (
                dict(self.organization.settings)
                if isinstance(self.organization.settings, dict)
                else {}
            )
            logo_url = (cd.get("logo_url") or "").strip()
            welcome_msg = (cd.get("welcome_message") or "").strip()
            if logo_url:
                settings_dict["logo_url"] = logo_url
            else:
                settings_dict.pop("logo_url", None)
            if welcome_msg:
                settings_dict["welcome_message"] = welcome_msg
            else:
                settings_dict.pop("welcome_message", None)

            self.organization.name = cd["name"].strip()
            self.organization.contact_email = (cd.get("contact_email") or "").strip()
            self.organization.description = (cd.get("description") or "").strip()
            self.organization.settings = settings_dict
            self.organization.save(
                update_fields=["name", "contact_email", "description", "settings", "updated_at"]
            )
            log_admin_action(
                actor=request.user,
                action="ORG_PROFILE_UPDATED",
                entity_type="Organization",
                entity_id=self.organization.id,
                organization=self.organization,
                after_data={"name": self.organization.name},
                ip_address=get_client_ip(request),
            )
            messages.success(request, "Organization profile updated.")
            return redirect("org_portal:profile", organization_slug=self.organization.slug)

        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_profile",
                "page_title": f"{self.organization.name} Profile",
                "form": form,
            },
        )


class OrganizationUserListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("accounts.view_user",)
    template_name = "organization/users/list.html"

    def get(self, request, organization_slug: str):
        qs = (
            OrganizationMembership.objects.filter(organization=self.organization)
            .select_related("user", "role")
            .order_by("-created_at", "user__email")
        )
        q = (request.GET.get("q") or "").strip()
        status_filter = (request.GET.get("status") or "").strip()
        role_filter = (request.GET.get("role") or "").strip()
        if q:
            qs = qs.filter(
                Q(user__email__icontains=q)
                | Q(user__first_name__icontains=q)
                | Q(user__last_name__icontains=q)
            )
        if status_filter == "active":
            qs = qs.filter(is_active=True, user__is_active=True)
        elif status_filter == "inactive":
            qs = qs.filter(Q(is_active=False) | Q(user__is_active=False))
        if role_filter:
            qs = qs.filter(role__role_name=role_filter)

        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_users",
                "page_title": f"Users — {self.organization.name}",
                "search_query": q,
                "status_filter": status_filter,
                "role_filter": role_filter,
                "roles": Role.objects.order_by("role_name"),
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class OrganizationBrokerListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("brokers.view_broker",)
    template_name = "organization/brokers/list.html"

    def get(self, request, organization_slug: str):
        qs = Broker.objects.filter(organization=self.organization).order_by("broker_name")
        q = (request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(broker_name__icontains=q) | Q(broker_code__icontains=q))
        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_brokers",
                "page_title": f"Brokers — {self.organization.name}",
                "search_query": q,
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class OrganizationBrokerToggleActiveView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("brokers.change_broker",)

    def post(self, request, organization_slug: str, broker_id: int):
        broker = get_object_or_404(Broker, id=broker_id, organization=self.organization)
        broker.is_active = not broker.is_active
        broker.save(update_fields=["is_active", "updated_at"])
        log_admin_action(
            actor=request.user,
            action="ORG_BROKER_TOGGLED",
            entity_type="Broker",
            entity_id=broker.id,
            organization=self.organization,
            after_data={"broker_code": broker.broker_code, "is_active": broker.is_active},
            ip_address=get_client_ip(request),
        )
        messages.success(
            request,
            f"Broker {broker.broker_name} {'activated' if broker.is_active else 'deactivated'}.",
        )
        return redirect("org_portal:broker_list", organization_slug=self.organization.slug)


class OrganizationInstrumentListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("instruments.view_instrument",)
    template_name = "organization/instruments/list.html"

    def get(self, request, organization_slug: str):
        qs = (
            Instrument.objects.filter(
                Q(organization=self.organization) | Q(organization__isnull=True)
            )
            .select_related("exchange")
            .order_by("exchange__exchange_code", "instrument_type", "trading_symbol")
        )
        q = (request.GET.get("q") or "").strip()
        exchange_filter = (request.GET.get("exchange") or "").strip().upper()
        type_filter = (request.GET.get("type") or "").strip().upper()

        if q:
            qs = qs.filter(
                Q(company_name__icontains=q)
                | Q(trading_symbol__icontains=q)
                | Q(underlying_symbol__icontains=q)
                | Q(security_code__icontains=q)
                | Q(isin__icontains=q)
            )
        if exchange_filter:
            qs = qs.filter(exchange__exchange_code__iexact=exchange_filter)
        if type_filter == "OPTIONS":
            qs = qs.filter(instrument_type__in=(Instrument.InstrumentType.CE, Instrument.InstrumentType.PE))
        elif type_filter:
            qs = qs.filter(instrument_type__iexact=type_filter)

        page_obj, query_string = paginate_queryset(request, qs, per_page=25)
        response = render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_instruments",
                "page_title": f"Master — {self.organization.name}",
                "search_query": q,
                "exchange_filter": exchange_filter,
                "type_filter": type_filter,
                "instrument_types": [
                    (Instrument.InstrumentType.EQ, Instrument.InstrumentType.EQ.label),
                    (Instrument.InstrumentType.FUT, Instrument.InstrumentType.FUT.label),
                    (Instrument.InstrumentType.INDEX, Instrument.InstrumentType.INDEX.label),
                    ("OPTIONS", "Options"),
                ],
                "total_master_count": page_obj.paginator.count,
                "exchanges": Exchange.objects.filter(
                    Q(organization=self.organization) | Q(organization__isnull=True),
                    is_active=True,
                ),
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )
        response["Cache-Control"] = "private, no-store"
        return response


def _can_review_qr(user, org):
    from apps.payments.manual_qr import require_admin
    try:
        require_admin(user, org)
        return True
    except WiseInvestorError:
        return False


class OrganizationQRView(OrganizationPortalMixin, View):
    require_org_admin = True

    def get(self, request, organization_slug, reference=None):
        from apps.payments.manual_qr_views import proof_image, review_rows
        from apps.payments import manual_qr
        if not _can_review_qr(request.user, self.organization):
            if reference is None and self.is_org_admin:
                return redirect("org_portal:subscription_list", organization_slug=organization_slug)
            return HttpResponseForbidden()
        if reference:
            try:
                response = proof_image(request.user, self.organization, reference)
            except WiseInvestorError as error:
                return HttpResponse(status=error.status_code)
            response["Content-Disposition"] = "inline"
            return response
        history = request.GET.get("history") == "1"
        rows = review_rows(self.organization, history, request.GET.get("page", 1))
        response = render(request, "organization/subscriptions/manual_qr.html", {
            **self.get_context_data(), **rows, "history": history,
            "qr_configuration": manual_qr.configured(self.organization, include_image=False),
            "active_nav": "org_subscriptions", "page_title": "QR reconciliation",
        })
        response["Cache-Control"] = "private, no-store"
        return response

    def post(self, request, organization_slug, reference=None):
        from apps.payments.manual_qr_views import review_payment
        if not _can_review_qr(request.user, self.organization):
            return HttpResponseForbidden()
        if not reference:
            from apps.payments import manual_qr
            # Reuse the existing tenant-scoped configuration service, not a second payment flow.
            if int(request.META.get("CONTENT_LENGTH") or 0) > manual_qr.MAX_IMAGE + 16384:
                return HttpResponse("Upload a PNG or JPEG of at most 2 MiB.", status=400)
            if request.POST.get("action") != "configure":
                return HttpResponse(status=400)
            try:
                manual_qr.configure(request.user, self.organization, request.POST.get("payee"),
                                    request.FILES.get("qr"), request.POST.get("verified") == "on")
            except WiseInvestorError as error:
                messages.error(request, error.message)
                response = self.get(request, organization_slug)
                response.status_code = error.status_code
                return response
            messages.success(request, "Approved payment QR configured for this organization.")
            return redirect("org_portal:qr_review", organization_slug=organization_slug)
        data = request.POST.dict()
        data["verified"] = data.get("verified") == "on"
        if data.get("action") not in ("approve", "reject"):
            return HttpResponse(status=400)
        try:
            proof = review_payment(request.user, self.organization, reference, data)
        except WiseInvestorError as error:
            messages.error(request, error.message)
        else:
            messages.success(request, f"{reference} · {proof.checkout.get_status_display()}")
        return redirect("org_portal:qr_review", organization_slug=organization_slug)


class OrganizationSubscriptionListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = (
        "subscriptions.view_subscriptionplan",
        "subscriptions.view_usersubscription",
    )
    template_name = "organization/subscriptions/list.html"

    def get(self, request, organization_slug: str):
        plans_qs = SubscriptionPlan.objects.filter(organization=self.organization).order_by("price")
        subs_qs = (
            UserSubscription.objects.filter(subscription_plan__organization=self.organization)
            .select_related("user", "subscription_plan")
            .order_by("-created_at")
        )
        q = (request.GET.get("q") or "").strip()
        if q:
            plans_qs = plans_qs.filter(Q(plan_name__icontains=q) | Q(plan_code__icontains=q))
            subs_qs = subs_qs.filter(
                Q(user__email__icontains=q) | Q(subscription_plan__plan_name__icontains=q)
            )
        page_obj, query_string = paginate_queryset(request, subs_qs, per_page=12)
        payment_page = None
        if self.is_org_admin:
            from apps.payments.models import SubscriptionPaymentRegister
            from django.core.paginator import Paginator

            payments = SubscriptionPaymentRegister.objects.filter(
                membership__organization=self.organization,
            ).select_related("membership__user")
            if q:
                payments = payments.filter(Q(membership__user__email__icontains=q) | Q(tier__icontains=q))
            payment_page = Paginator(payments, 20).get_page(request.GET.get("payment_page"))
            payment_params = request.GET.copy()
            payment_params.pop("payment_page", None)
            payment_query = payment_params.urlencode()
        else:
            payment_query = ""
        from django.conf import settings
        from apps.payments import manual_qr
        qr_mode = self.is_org_admin and settings.PAYMENT_CHECKOUT_MODE == manual_qr.MODE
        qr_ready = bool(qr_mode and manual_qr.configured(self.organization, include_image=False))
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_subscriptions",
                "page_title": f"Subscriptions — {self.organization.name}",
                "search_query": q,
                "plans": plans_qs[:20],
                "page_obj": page_obj,
                "query_string": query_string,
                "can_review_qr": self.is_org_admin and _can_review_qr(request.user, self.organization),
                "qr_mode": qr_mode,
                "qr_ready": qr_ready,
                "payment_page": payment_page,
                "payment_query": payment_query,
            },
        )


from apps.organizations.researcher_views import (  # noqa: F401
    OrganizationRecommendationListView,
)


class OrganizationResearchListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("research.view_researcharticle",)
    template_name = "organization/research/list.html"

    def get(self, request, organization_slug: str):
        qs = (
            ResearchArticle.objects.filter(organization=self.organization)
            .select_related("author")
            .order_by("-created_at")
        )
        recommendation_reports = Recommendation.objects.filter(
            organization=self.organization, analysis_report__gt=""
        ).select_related("created_by").order_by("-created_at")
        q = (request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(summary__icontains=q))
            recommendation_reports = recommendation_reports.filter(
                Q(title__icontains=q) | Q(recommendation_code__icontains=q)
            )
        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_research",
                "page_title": f"Research — {self.organization.name}",
                "search_query": q,
                "page_obj": page_obj,
                "recommendation_reports": recommendation_reports,
                "query_string": query_string,
            },
        )


class OrganizationRecommendationReportView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("research.view_researcharticle",)

    def get(self, request, organization_slug: str, rec_id: int):
        rec = Recommendation.objects.filter(
            id=rec_id, organization=self.organization
        ).first()
        if rec is None or not rec.analysis_report:
            raise Http404
        response = FileResponse(
            rec.analysis_report.open("rb"),
            as_attachment=True,
            filename=rec.analysis_report.name.rsplit("/", 1)[-1],
            content_type="application/pdf",
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class OrganizationAuditListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("audit.view_adminauditlog",)
    template_name = "organization/audit/list.html"

    def get(self, request, organization_slug: str):
        qs = (
            AdminAuditLog.objects.filter(organization=self.organization)
            .select_related("actor")
            .order_by("-created_at")
        )
        q = (request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(action__icontains=q)
                | Q(entity_type__icontains=q)
                | Q(actor__email__icontains=q)
            )
        page_obj, query_string = paginate_queryset(request, qs, per_page=20)
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_audit",
                "page_title": f"Audit Logs — {self.organization.name}",
                "search_query": q,
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class OrganizationSettingsListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = (
        "configuration.view_systemsetting",
        "configuration.change_systemsetting",
        "configuration.add_systemsetting",
    )
    template_name = "organization/settings/list.html"

    def _context(self, form=None):
        settings_qs = (
            SystemSetting.objects.filter(organization=self.organization)
            .select_related("updated_by")
            .order_by("setting_key")
        )
        disclosures = RiskDisclosure.objects.filter(organization=self.organization).order_by(
            "-effective_from"
        )[:20]
        page_obj, query_string = paginate_queryset(self.request, settings_qs, per_page=15)
        return {
            **self.get_context_data(),
            "active_nav": "org_settings",
            "page_title": f"Settings — {self.organization.name}",
            "disclosures": disclosures,
            "page_obj": page_obj,
            "query_string": query_string,
            "auto_publish": SystemSetting.auto_publish_enabled(self.organization),
            "form": form or OrgSystemSettingForm(),
        }

    def get(self, request, organization_slug: str):
        return render(request, self.template_name, self._context())

    def post(self, request, organization_slug: str):
        if not user_has_any_perm(
            request.user,
            ("configuration.change_systemsetting", "configuration.add_systemsetting"),
            membership=self.membership,
        ):
            return render(
                request,
                "authentication/organization_access_denied.html",
                {
                    "organization": self.organization,
                    "detail": "You do not have permission to modify organization settings.",
                },
                status=403,
            )
        toggle = request.POST.get("action") == "auto_publish"
        if toggle or request.POST.get("setting_key", "").strip() == SystemSetting.AUTO_PUBLISH:
            if not toggle or not self.is_org_admin or request.POST.get("enabled") not in ("on", "off"):
                return HttpResponseForbidden("Use the organization admin publishing switch.")
        form = OrgSystemSettingForm({
            "setting_key": SystemSetting.AUTO_PUBLISH,
            "setting_value": "true" if request.POST.get("enabled") == "on" else "false",
        } if toggle else request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            setting, _ = SystemSetting.objects.update_or_create(
                organization=self.organization,
                setting_key=cd["setting_key"].strip(),
                defaults={
                    "setting_value": cd["setting_value"],
                    "updated_by": request.user,
                },
            )
            log_admin_action(
                actor=request.user,
                action="ORG_SYSTEM_SETTING_SAVED",
                entity_type="SystemSetting",
                entity_id=setting.id,
                organization=self.organization,
                after_data={"key": setting.setting_key, **({"enabled": setting.setting_value} if toggle else {})},
                ip_address=get_client_ip(request),
            )
            messages.success(request, f"Saved setting '{setting.setting_key}'.")
            return redirect("org_portal:settings_list", organization_slug=self.organization.slug)
        return render(request, self.template_name, self._context(form=form))


class OrganizationRolesPermissionsView(OrganizationPortalMixin, View):
    """Display permitted organisation roles, permission limits, and member role assignments."""

    require_auth = True
    required_permissions = (
        "organizations.view_organizationmembership",
        "organizations.change_organizationmembership",
    )
    template_name = "organization/roles/list.html"

    def get(self, request, organization_slug: str):
        allowed_role_keys = (
            Role.RoleName.ORG_ADMIN,
            Role.RoleName.RESEARCH_ANALYST,
            Role.RoleName.SUPPORT,
            Role.RoleName.ORG_MEMBER,
        )
        roles_data = []
        for r_key in allowed_role_keys:
            role_obj = Role.objects.filter(role_name=r_key).first()
            perms = [
                f"{app}.{code}"
                for app, code in ROLE_GROUP_DEFAULT_PERMISSIONS.get(r_key, ())
            ]
            member_count = OrganizationMembership.objects.filter(
                organization=self.organization,
                role__role_name=r_key,
                is_active=True,
            ).count()
            roles_data.append(
                {
                    "role_name": r_key,
                    "display_name": role_obj.get_role_name_display() if role_obj else r_key,
                    "member_count": member_count,
                    "permissions": perms,
                }
            )

        members = (
            OrganizationMembership.objects.filter(organization=self.organization)
            .select_related("user", "role")
            .order_by("role__role_name", "user__email")
        )
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_roles",
                "page_title": f"Role & Permissions — {self.organization.name}",
                "roles_data": roles_data,
                "members": members,
            },
        )


def _organization_analyst_stats(members_qs, recs_qs, articles_qs):
    """Build the organization-scoped report without per-analyst COUNT queries."""
    analysts_qs = members_qs.filter(role__role_name=Role.RoleName.RESEARCH_ANALYST)
    analysts = list(analysts_qs.select_related("user").order_by("user__first_name", "user__email"))
    if not analysts:
        return []
    # Use a subquery rather than a potentially unbounded parameter list.
    user_ids = analysts_qs.order_by().values("user_id")
    rec_counts = {
        row["created_by_id"]: row
        for row in recs_qs.filter(created_by_id__in=user_ids).order_by()
        .values("created_by_id").annotate(
            total_calls=Count("id"),
            published_calls=Count("id", filter=Q(status__in=[
                Recommendation.Status.PUBLISHED,
                Recommendation.Status.ACTIVE,
            ])),
            review_calls=Count("id", filter=Q(status=Recommendation.Status.REVIEW)),
        )
    }
    article_counts = dict(
        articles_qs.filter(author_id__in=user_ids).order_by()
        .values_list("author_id").annotate(total=Count("id"))
    )
    return [
        {
            "name": m.user.full_name or m.user.email,
            "email": m.user.email,
            "is_active": m.is_active,
            "total_calls": rec_counts.get(m.user_id, {}).get("total_calls", 0),
            "published_calls": rec_counts.get(m.user_id, {}).get("published_calls", 0),
            "review_calls": rec_counts.get(m.user_id, {}).get("review_calls", 0),
            "articles": article_counts.get(m.user_id, 0),
        }
        for m in analysts
    ]


class OrganizationReportsView(OrganizationPortalMixin, View):
    """Organisation-scoped Reports & Analytics (members, recommendations, analysts, activity)."""

    require_auth = True
    required_permissions = (
        "organizations.view_organizationmembership",
        "audit.view_adminauditlog",
    )
    template_name = "organization/reports/list.html"

    def get(self, request, organization_slug: str):
        members_qs = OrganizationMembership.objects.filter(organization=self.organization)
        recs_qs = Recommendation.objects.filter(organization=self.organization)
        articles_qs = ResearchArticle.objects.filter(organization=self.organization)
        logs_qs = AdminAuditLog.objects.filter(organization=self.organization)

        rec_by_status = list(
            recs_qs.values("status").annotate(total=Count("id")).order_by("status")
        )
        rec_by_category = list(
            recs_qs.values("category").annotate(total=Count("id")).order_by("category")
        )

        analyst_stats = _organization_analyst_stats(members_qs, recs_qs, articles_qs)

        member_counts = members_qs.aggregate(
            total_members=Count("id"),
            active_members=Count("id", filter=Q(is_active=True)),
            inactive_members=Count("id", filter=Q(is_active=False)),
        )
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_reports",
                "page_title": f"Reports & Analytics — {self.organization.name}",
                "summary": {
                    **member_counts,
                    "total_recs": recs_qs.count(),
                    "total_articles": articles_qs.count(),
                    "total_logs": logs_qs.count(),
                },
                "rec_by_status": rec_by_status,
                "rec_by_category": rec_by_category,
                "analyst_stats": analyst_stats,
            },
        )
