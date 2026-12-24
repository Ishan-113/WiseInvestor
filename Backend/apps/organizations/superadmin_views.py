"""Django Template Views for Platform Super Admin authentication & administration."""
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.db.models import Count, ProtectedError, Q
from django.db.models.functions import TruncMonth
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.cache import patch_cache_control
from django.utils.encoding import force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode
from django.views import View

from apps.accounts.models import Role, User
from apps.audit.models import AdminAuditLog
from apps.audit.services import log_admin_action
from apps.brokers.models import Broker
from apps.configuration.models import RiskDisclosure, SystemSetting
from apps.instruments.models import (
    Exchange,
    Instrument,
    ZerodhaInstrumentSync,
)
from apps.instruments.zerodha_sync import (
    has_zerodha_app_credentials,
    start_zerodha_instrument_authorization,
    sync_zerodha_instruments,
)
from apps.organizations import services as org_services
from apps.organizations.forms import (
    GlobalUserUpdateForm,
    MemberCreateForm,
    PasswordSetupForm,
    PortalEmailLoginForm,
    SuperAdminOrgCreateForm,
    SuperAdminOrgUpdateForm,
    SystemSettingForm,
)
from apps.organizations.models import Organization, OrganizationEnquiry, OrganizationMembership
from apps.organizations.portal_utils import (
    SuperAdminRequiredMixin,
    attach_analyst_profile_urls,
    build_organization_portal_url,
    build_user_landing_url,
    build_portal_base_url,
    format_org_activity_log,
    get_active_org_research_analysts,
    is_valid_superadmin_user,
    paginate_queryset,
    pop_setup_link,
    stash_setup_link,
)
from apps.recommendations.models import Recommendation
from apps.research.models import ResearchArticle
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from common.exceptions import WiseInvestorError
from common.permissions import (
    ORG_ADMIN_ROLES,
    ORG_STAFF_ROLES,
    ROLE_ADMIN,
    ROLE_SUPER_ADMIN,
    is_platform_super_admin,
)
from common.utilities import get_client_ip
from integrations.brokers.zerodha import ZerodhaBrokerAdapter


def _safe_next_url(request, candidate: str, fallback: str) -> str:
    if candidate and url_has_allowed_host_and_scheme(
        url=candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return fallback


class RootEntryView(View):
    """Redirect `/` to Super Admin Dashboard when authenticated, else Super Admin Login."""

    def get(self, request):
        if is_valid_superadmin_user(request.user):
            return redirect("superadmin:dashboard")
        return redirect("superadmin:login")


class SuperAdminLoginView(View):
    template_name = "authentication/superadmin_login.html"

    def get(self, request):
        if is_valid_superadmin_user(request.user):
            return redirect("superadmin:dashboard")
        return render(
            request,
            self.template_name,
            {
                "form": PortalEmailLoginForm(),
                "next_url": request.GET.get("next", ""),
            },
        )

    def post(self, request):
        form = PortalEmailLoginForm(request.POST)
        next_url = request.POST.get("next", "")
        if form.is_valid():
            email = User.objects.normalize_email(form.cleaned_data["email"])
            password = form.cleaned_data["password"]
            user = authenticate(request, email=email, password=password)

            if user is None:
                form.add_error(None, "Invalid email or password.")
            elif not user.is_active:
                form.add_error(None, "This user account is inactive.")
            elif not user.is_verified:
                form.add_error(None, "Account email is not verified.")
            elif not is_valid_superadmin_user(user):
                form.add_error(
                    None,
                    "Platform Super Admin access is required. Use your organization portal URL instead.",
                )
            else:
                login(request, user)
                if not form.cleaned_data.get("remember_me"):
                    request.session.set_expiry(0)
                return redirect(
                    _safe_next_url(request, next_url, reverse("superadmin:dashboard"))
                )

        return render(
            request,
            self.template_name,
            {"form": form, "next_url": next_url},
        )


class SuperAdminLogoutView(View):
    def post(self, request):
        logout(request)
        messages.info(request, "You have been signed out of Super Admin.")
        return redirect("superadmin:login")

    def get(self, request):
        logout(request)
        return redirect("superadmin:login")


class SuperAdminPasswordSetupView(View):
    template_name = "authentication/password_setup.html"

    def _resolve_user(self, uidb64: str, token: str):
        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.filter(pk=uid, is_active=True).first()
        except (TypeError, ValueError, OverflowError):
            user = None
        if user is not None and default_token_generator.check_token(user, token):
            return user
        return None

    def get(self, request, uidb64: str, token: str):
        user = self._resolve_user(uidb64, token)
        return render(
            request,
            self.template_name,
            {
                "portal_title": "WiseInvestor Platform",
                "target_user": user,
                "valid_link": user is not None,
                "form": PasswordSetupForm(user=user) if user else None,
            },
        )

    def post(self, request, uidb64: str, token: str):
        user = self._resolve_user(uidb64, token)
        if user is None:
            return render(
                request,
                self.template_name,
                {"portal_title": "WiseInvestor Platform", "valid_link": False},
                status=400,
            )
        form = PasswordSetupForm(request.POST, user=user)
        if form.is_valid():
            user.set_password(form.cleaned_data["new_password1"])
            user.is_verified = True
            user.save(update_fields=["password", "is_verified", "updated_at"])
            messages.success(request, "Password saved. You can now sign in.")
            return redirect("superadmin:login")
        return render(
            request,
            self.template_name,
            {
                "portal_title": "WiseInvestor Platform",
                "target_user": user,
                "valid_link": True,
                "form": form,
            },
        )


class SuperAdminDashboardView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/dashboard.html"

    def get(self, request):
        orgs_qs = Organization.objects.all()
        total_orgs = orgs_qs.count()
        active_orgs = orgs_qs.filter(is_active=True).count()
        inactive_orgs = total_orgs - active_orgs

        total_users = User.objects.count()
        active_users = User.objects.filter(is_active=True).count()
        total_memberships = OrganizationMembership.objects.count()
        active_memberships = OrganizationMembership.objects.filter(is_active=True).count()

        total_subscriptions = UserSubscription.objects.count()
        active_subscriptions = UserSubscription.objects.filter(
            status=UserSubscription.Status.ACTIVE
        ).count()
        total_plans = SubscriptionPlan.objects.filter(is_active=True).count()
        total_recommendations = Recommendation.objects.count()
        published_recommendations = Recommendation.objects.filter(
            status__in=[Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE]
        ).count()
        total_brokers = Broker.objects.filter(is_active=True).count()

        monthly_orgs = (
            orgs_qs.annotate(month=TruncMonth("created_at"))
            .values("month")
            .annotate(total=Count("id"))
            .order_by("month")
        )
        monthly_members = (
            OrganizationMembership.objects.annotate(month=TruncMonth("created_at"))
            .values("month")
            .annotate(total=Count("id"))
            .order_by("month")
        )
        month_labels = sorted(
            {
                *{row["month"].strftime("%Y-%m") for row in monthly_orgs if row["month"]},
                *{row["month"].strftime("%Y-%m") for row in monthly_members if row["month"]},
            }
        )
        org_map = {
            row["month"].strftime("%Y-%m"): row["total"]
            for row in monthly_orgs
            if row["month"]
        }
        mem_map = {
            row["month"].strftime("%Y-%m"): row["total"]
            for row in monthly_members
            if row["month"]
        }

        org_growth_chart = {
            "type": "line",
            "labels": month_labels or ["Current"],
            "datasets": [
                {
                    "label": "Organizations Created",
                    "data": [org_map.get(m, 0) for m in month_labels] or [total_orgs],
                    "tone": "primary",
                },
                {
                    "label": "Memberships Added",
                    "data": [mem_map.get(m, 0) for m in month_labels] or [total_memberships],
                    "tone": "success",
                },
            ],
        }

        status_chart = {
            "type": "doughnut",
            "labels": ["Active Orgs", "Inactive Orgs", "Active Subscriptions"],
            "datasets": [
                {
                    "data": [active_orgs, inactive_orgs, active_subscriptions],
                    "tones": ["success", "danger", "primary"],
                }
            ],
        }

        recent_orgs = (
            orgs_qs.annotate(
                member_count=Count("memberships", filter=Q(memberships__is_active=True))
            )
            .order_by("-created_at")[:6]
        )
        for org in recent_orgs:
            org.portal_url = build_organization_portal_url(request, org)

        recent_logs = AdminAuditLog.objects.select_related("organization", "actor").order_by(
            "-created_at"
        )[:8]
        formatted_recent_logs = [
            format_org_activity_log(log) for log in recent_logs
        ]
        platform_status_breakdown = [
            {"key": "ACTIVE_ORGS", "label": "Active Orgs", "count": active_orgs, "tone": "success"},
            {"key": "INACTIVE_ORGS", "label": "Inactive Orgs", "count": inactive_orgs, "tone": "danger"},
            {"key": "ACTIVE_USERS", "label": "Active Users", "count": active_users, "tone": "info"},
            {"key": "ACTIVE_SUBSCRIPTIONS", "label": "Active Subs", "count": active_subscriptions, "tone": "success"},
            {"key": "LIVE_CALLS", "label": "Live Calls", "count": published_recommendations, "tone": "info"},
            {"key": "ACTIVE_BROKERS", "label": "Active Brokers", "count": total_brokers, "tone": "neutral"},
        ]
        if (request.GET.get("format") or "").strip().lower() == "json":
            response = JsonResponse(
                {
                    "recommendation_count": total_orgs,
                    "rec_status_breakdown": platform_status_breakdown,
                }
            )
            response["Cache-Control"] = "no-store"
            return response

        return render(
            request,
            self.template_name,
            {
                "active_nav": "dashboard",
                "page_title": "Super Admin Dashboard",
                "recent_activity_count": AdminAuditLog.objects.count(),
                "stats": {
                    "total_orgs": total_orgs,
                    "active_orgs": active_orgs,
                    "inactive_orgs": inactive_orgs,
                    "total_users": total_users,
                    "active_users": active_users,
                    "total_memberships": total_memberships,
                    "active_memberships": active_memberships,
                    "total_subscriptions": total_subscriptions,
                    "active_subscriptions": active_subscriptions,
                    "total_plans": total_plans,
                    "total_recommendations": total_recommendations,
                    "published_recommendations": published_recommendations,
                    "total_brokers": total_brokers,
                },
                "platform_status_breakdown": platform_status_breakdown,
                "org_growth_chart": org_growth_chart,
                "status_chart": status_chart,
                "recent_orgs": recent_orgs,
                "recent_logs": recent_logs,
                "formatted_recent_logs": formatted_recent_logs,
            },
        )


class SuperAdminOrgListView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/organizations/list.html"

    def get(self, request):
        qs = Organization.objects.annotate(
            member_count=Count("memberships", filter=Q(memberships__is_active=True))
        ).order_by("-created_at", "name")

        q = (request.GET.get("q") or "").strip()
        status_filter = (request.GET.get("status") or "").strip()

        if q:
            qs = qs.filter(
                Q(name__icontains=q)
                | Q(slug__icontains=q)
                | Q(code__icontains=q)
                | Q(contact_email__icontains=q)
            )
        if status_filter == "active":
            qs = qs.filter(is_active=True)
        elif status_filter == "inactive":
            qs = qs.filter(is_active=False)

        page_obj, query_string = paginate_queryset(request, qs, per_page=12)

        org_ids = [org.id for org in page_obj.object_list]
        admins_by_org: dict[int, list[str]] = {}
        for mem in (
            OrganizationMembership.objects.filter(
                organization_id__in=org_ids,
                is_active=True,
                role__role_name__in=ORG_ADMIN_ROLES,
            )
            .select_related("user")
            .order_by("user__email")
        ):
            admins_by_org.setdefault(mem.organization_id, []).append(mem.user.email)

        for org in page_obj.object_list:
            org.admin_emails = admins_by_org.get(org.id, [])

        return render(
            request,
            self.template_name,
            {
                "active_nav": "organizations",
                "page_title": "Organizations",
                "topbar_search_url": reverse("superadmin:org_list"),
                "search_query": q,
                "status_filter": status_filter,
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class SuperAdminOrgCreateView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/organizations/form.html"

    @staticmethod
    def _enquiry(request, *, lock=False):
        query_id = request.GET.get("enquiry") or ""
        post_id = request.POST.get("enquiry_id") or ""
        if query_id and post_id and query_id != post_id:
            raise Http404("Enquiry not found.")
        key = post_id or query_id
        if not key:
            return None
        if not key.isascii() or not key.isdecimal() or len(key) > 18:
            raise Http404("Enquiry not found.")
        rows = OrganizationEnquiry.objects.all()
        if lock:
            rows = rows.select_for_update()
        return get_object_or_404(rows, pk=int(key))

    def _render_form(self, request, form, enquiry):
        response = render(request, self.template_name, {
            "active_nav": "organizations",
            "page_title": "Create Organization",
            "mode": "create",
            "form": form,
            "enquiry": enquiry,
        })
        if enquiry:
            patch_cache_control(response, private=True, no_store=True)
        return response

    def get(self, request):
        enquiry = self._enquiry(request)
        if enquiry and enquiry.created_organization_id:
            return redirect("superadmin:org_detail", org_id=enquiry.created_organization_id)
        if enquiry and enquiry.status == OrganizationEnquiry.Status.REJECTED:
            messages.warning(request, "Reopen the rejected enquiry before creating an organization.")
            return redirect("superadmin:enquiry_list")
        initial = {}
        if enquiry:
            names = enquiry.contact_name.split(maxsplit=1)
            initial = {
                "name": enquiry.organization_name,
                "contact_email": enquiry.email,
                "admin_email": enquiry.email,
                "admin_first_name": names[0][:100] if names else "",
                "admin_last_name": names[1][:100] if len(names) > 1 else "",
            }
        return self._render_form(request, SuperAdminOrgCreateForm(initial=initial), enquiry)

    @transaction.atomic
    def post(self, request):
        enquiry = self._enquiry(request, lock=True)
        if enquiry and enquiry.created_organization_id:
            return redirect("superadmin:org_detail", org_id=enquiry.created_organization_id)
        if enquiry and enquiry.status == OrganizationEnquiry.Status.REJECTED:
            messages.warning(request, "Reopen the rejected enquiry before creating an organization.")
            return redirect("superadmin:enquiry_list")
        form = SuperAdminOrgCreateForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            # Don't accidentally create a second tenant from a repeated request by the same firm.
            if enquiry and Organization.objects.filter(
                name__iexact=cd["name"], contact_email__iexact=cd.get("contact_email") or cd["admin_email"],
            ).exists():
                form.add_error(None, "An organization with this name and contact email already exists. Review the existing organization before creating another.")
                return self._render_form(request, form, enquiry)
            settings_data = {}
            if cd.get("logo_url"):
                settings_data["logo_url"] = cd["logo_url"]
            if cd.get("welcome_message"):
                settings_data["welcome_message"] = cd["welcome_message"]

            try:
                org = org_services.create_organization(
                    name=cd["name"],
                    code=cd["code"],
                    slug=cd.get("slug") or "",
                    contact_email=cd.get("contact_email") or "",
                    description=cd.get("description") or "",
                    is_active=cd.get("is_active", True),
                    settings=settings_data,
                    created_by=request.user,
                    admin_email=cd.get("admin_email") or None,
                    admin_password=cd["admin_password"],
                    admin_first_name=cd.get("admin_first_name") or "",
                    admin_last_name=cd.get("admin_last_name") or "",
                    allow_invite_without_password=False,
                )
            except WiseInvestorError as exc:
                form.add_error(None, exc.message)
            else:
                if enquiry:
                    enquiry.created_organization = org
                    enquiry.status = OrganizationEnquiry.Status.CLOSED
                    enquiry.save(update_fields=["created_organization", "status"])
                log_admin_action(
                    actor=request.user,
                    action="ORGANIZATION_CREATED",
                    entity_type="Organization",
                    entity_id=org.id,
                    organization=org,
                    after_data={"name": org.name, "slug": org.slug, "code": org.code,
                                **({"enquiry_id": enquiry.pk} if enquiry else {})},
                    ip_address=get_client_ip(request),
                )
                messages.success(
                    request,
                    f"Organization '{org.name}' created with portal URL {build_organization_portal_url(request, org)}.",
                )
                return redirect("superadmin:org_detail", org_id=org.id)

        return self._render_form(request, form, enquiry)


class SuperAdminOrgDetailView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/organizations/detail.html"

    def get(self, request, org_id: int):
        org = get_object_or_404(Organization, id=org_id)
        memberships = (
            OrganizationMembership.objects.filter(organization=org)
            .select_related("user", "role")
            .order_by("-is_active", "role__role_name", "user__email")
        )
        brokers = Broker.objects.filter(organization=org).order_by("broker_name")
        recent_logs = AdminAuditLog.objects.filter(organization=org).select_related(
            "organization", "actor"
        )[:10]
        formatted_recent_logs = [
            format_org_activity_log(log) for log in recent_logs
        ]
        portal_url = build_organization_portal_url(request, org)
        research_analysts = get_active_org_research_analysts(org, request=request)
        analysts_directory_path = reverse(
            "org_portal:analyst_list",
            kwargs={"organization_slug": org.slug},
        )

        return render(
            request,
            self.template_name,
            {
                "active_nav": "organizations",
                "page_title": f"{org.name} — Details",
                "org": org,
                "portal_url": portal_url,
                "user_landing_url": build_user_landing_url(request, org) if org.is_active and not org.is_platform_org else "",
                "analysts_directory_url": f"{build_portal_base_url(request)}{analysts_directory_path}",
                "analysts_directory_path": analysts_directory_path,
                "research_analysts": research_analysts,
                "pending_setup": pop_setup_link(request),
                "memberships": memberships,
                "brokers": brokers,
                "recent_logs": recent_logs,
                "formatted_recent_logs": formatted_recent_logs,
                "org_stats": {
                    "member_count": memberships.filter(is_active=True).count(),
                    "broker_count": brokers.count(),
                    "recommendation_count": Recommendation.objects.filter(organization=org).count(),
                    "plan_count": SubscriptionPlan.objects.filter(organization=org).count(),
                },
            },
        )


class SuperAdminOrgEditView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/organizations/form.html"

    def get(self, request, org_id: int):
        org = get_object_or_404(Organization, id=org_id)
        settings_dict = org.settings if isinstance(org.settings, dict) else {}
        form = SuperAdminOrgUpdateForm(
            organization=org,
            initial={
                "name": org.name,
                "slug": org.slug,
                "contact_email": org.contact_email,
                "description": org.description,
                "is_active": org.is_active,
                "logo_url": settings_dict.get("logo_url", ""),
                "welcome_message": settings_dict.get("welcome_message", ""),
            },
        )
        return render(
            request,
            self.template_name,
            {
                "active_nav": "organizations",
                "page_title": f"Edit {org.name}",
                "mode": "edit",
                "org": org,
                "portal_url": build_organization_portal_url(request, org),
                "form": form,
            },
        )

    def post(self, request, org_id: int):
        org = get_object_or_404(Organization, id=org_id)
        form = SuperAdminOrgUpdateForm(request.POST, organization=org)
        if form.is_valid():
            cd = form.cleaned_data
            before_data = {"name": org.name, "slug": org.slug, "is_active": org.is_active}
            settings_dict = dict(org.settings) if isinstance(org.settings, dict) else {}
            if cd.get("logo_url"):
                settings_dict["logo_url"] = cd["logo_url"]
            else:
                settings_dict.pop("logo_url", None)
            if cd.get("welcome_message"):
                settings_dict["welcome_message"] = cd["welcome_message"]
            else:
                settings_dict.pop("welcome_message", None)

            org.name = cd["name"].strip()
            org.slug = cd["slug"]
            org.contact_email = (cd.get("contact_email") or "").strip().lower()
            org.description = (cd.get("description") or "").strip()
            org.is_active = cd.get("is_active", False)
            org.settings = settings_dict
            org.save()

            log_admin_action(
                actor=request.user,
                action="ORGANIZATION_UPDATED",
                entity_type="Organization",
                entity_id=org.id,
                organization=org,
                before_data=before_data,
                after_data={"name": org.name, "slug": org.slug, "is_active": org.is_active},
                ip_address=get_client_ip(request),
            )
            messages.success(request, f"Updated '{org.name}'.")
            return redirect("superadmin:org_detail", org_id=org.id)

        return render(
            request,
            self.template_name,
            {
                "active_nav": "organizations",
                "page_title": f"Edit {org.name}",
                "mode": "edit",
                "org": org,
                "portal_url": build_organization_portal_url(request, org),
                "form": form,
            },
        )


class SuperAdminOrgToggleActiveView(SuperAdminRequiredMixin, View):
    def post(self, request, org_id: int):
        org = get_object_or_404(Organization, id=org_id)
        org.is_active = not org.is_active
        org.save(update_fields=["is_active", "updated_at"])
        log_admin_action(
            actor=request.user,
            action="ORGANIZATION_STATUS_TOGGLED",
            entity_type="Organization",
            entity_id=org.id,
            organization=org,
            after_data={"is_active": org.is_active},
            ip_address=get_client_ip(request),
        )
        state = "activated" if org.is_active else "deactivated"
        messages.success(request, f"Organization '{org.name}' {state}.")
        return redirect(request.POST.get("next") or reverse("superadmin:org_list"))


class SuperAdminOrgDeleteView(SuperAdminRequiredMixin, View):
    """Permanently delete an eligible inactive, non-platform organization."""

    def post(self, request, org_id: int):
        org = get_object_or_404(Organization, id=org_id)
        if org.is_platform_org:
            messages.error(request, "Platform organization cannot be deleted.")
            return redirect(request.POST.get("next") or reverse("superadmin:org_list"))
        if org.is_active:
            messages.error(
                request,
                "Active organizations cannot be deleted. Deactivate the organization first.",
            )
            return redirect(request.POST.get("next") or reverse("superadmin:org_list"))

        snapshot = {
            "id": org.id,
            "name": org.name,
            "code": org.code,
            "slug": org.slug,
        }
        try:
            with transaction.atomic():
                org.delete()
                log_admin_action(
                    actor=request.user,
                    organization=None,
                    action="ORGANIZATION_DELETED",
                    entity_type="Organization",
                    entity_id=str(snapshot["id"]),
                    before_data=snapshot,
                    ip_address=get_client_ip(request),
                )
        except ProtectedError:
            messages.error(
                request,
                f"Cannot delete '{snapshot['name']}' because it has protected historical records.",
            )
        else:
            messages.success(
                request, f"Organization '{snapshot['name']}' permanently deleted."
            )
        return redirect(request.POST.get("next") or reverse("superadmin:org_list"))


class SuperAdminOrgMembersView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/organizations/members.html"

    def get(self, request, org_id: int):
        org = get_object_or_404(Organization, id=org_id)
        qs = (
            OrganizationMembership.objects.filter(organization=org)
            .select_related("user", "role")
            .order_by("-is_active", "role__role_name", "user__email")
        )
        q = (request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(user__email__icontains=q)
                | Q(user__first_name__icontains=q)
                | Q(user__last_name__icontains=q)
            )
        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        attach_analyst_profile_urls(page_obj.object_list, org, request=request)
        return render(
            request,
            self.template_name,
            {
                "active_nav": "organizations",
                "page_title": f"{org.name} — Members",
                "org": org,
                "portal_url": build_organization_portal_url(request, org),
                "research_analysts": get_active_org_research_analysts(org, request=request),
                "pending_setup": pop_setup_link(request),
                "page_obj": page_obj,
                "query_string": query_string,
                "search_query": q,
                "form": MemberCreateForm(),
            },
        )

    def post(self, request, org_id: int):
        org = get_object_or_404(Organization, id=org_id)
        form = MemberCreateForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                user, created = org_services._get_or_create_org_user(
                    organization=org, email=cd["email"],
                    password=cd.get("password") or "",
                    first_name=cd["first_name"],
                    last_name=cd.get("last_name") or "",
                    is_staff=cd["role_name"] in ORG_STAFF_ROLES,
                    allow_invite_without_password=True,
                )
                org_services.add_or_update_member(
                    organization=org,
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
                    action="ORGANIZATION_MEMBER_ASSIGNED",
                    entity_type="OrganizationMembership",
                    entity_id=f"{org.id}:{user.id}",
                    organization=org,
                    after_data={"email": user.email, "role": cd["role_name"]},
                    ip_address=get_client_ip(request),
                )
                if not user.has_usable_password():
                    stash_setup_link(request, user, organization=org)
                    messages.info(request, f"Password setup link generated for {user.email}.")
                messages.success(request, f"Member {user.email} added/updated in {org.name}.")
                return redirect("superadmin:org_members", org_id=org.id)

        qs = (
            OrganizationMembership.objects.filter(organization=org)
            .select_related("user", "role")
            .order_by("-is_active", "role__role_name", "user__email")
        )
        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        attach_analyst_profile_urls(page_obj.object_list, org, request=request)
        return render(
            request,
            self.template_name,
            {
                "active_nav": "organizations",
                "page_title": f"{org.name} — Members",
                "org": org,
                "portal_url": build_organization_portal_url(request, org),
                "research_analysts": get_active_org_research_analysts(org, request=request),
                "pending_setup": pop_setup_link(request),
                "page_obj": page_obj,
                "query_string": query_string,
                "form": form,
            },
        )


class SuperAdminOrgSendSetupView(SuperAdminRequiredMixin, View):
    def post(self, request, org_id: int, user_id: int):
        org = get_object_or_404(Organization, id=org_id)
        membership = get_object_or_404(
            OrganizationMembership.objects.select_related("user"),
            organization=org,
            user_id=user_id,
        )
        stash_setup_link(request, membership.user, organization=org)
        messages.success(
            request,
            f"Generated password setup link for {membership.user.email}. Copy or open it below.",
        )
        return redirect(
            request.POST.get("next")
            or reverse("superadmin:org_members", kwargs={"org_id": org.id})
        )


class SuperAdminBrokerListView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/brokers/list.html"

    def get(self, request):
        qs = Broker.objects.select_related("organization").order_by("organization__name", "broker_name")
        q = (request.GET.get("q") or "").strip()
        org_id = (request.GET.get("org") or "").strip()
        if q:
            qs = qs.filter(
                Q(broker_name__icontains=q)
                | Q(broker_code__icontains=q)
                | Q(organization__name__icontains=q)
            )
        if org_id.isdigit():
            qs = qs.filter(organization_id=int(org_id))

        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        return render(
            request,
            self.template_name,
            {
                "active_nav": "brokers",
                "page_title": "Brokers",
                "topbar_search_url": reverse("superadmin:broker_list"),
                "search_query": q,
                "org_filter": org_id,
                "organizations": Organization.objects.order_by("name"),
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class SuperAdminUserListView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/users/list.html"

    def get(self, request):
        qs = User.objects.prefetch_related(
            "organization_memberships__organization",
            "organization_memberships__role",
            "user_roles__role",
        ).order_by("-created_at")
        q = (request.GET.get("q") or "").strip()
        org_id = (request.GET.get("org") or "").strip()
        status_filter = (request.GET.get("status") or "").strip()
        role_filter = (request.GET.get("role") or "").strip()

        if q:
            qs = qs.filter(
                Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
            )
        if org_id.isdigit():
            qs = qs.filter(organization_memberships__organization_id=int(org_id)).distinct()
        if status_filter == "active":
            qs = qs.filter(is_active=True)
        elif status_filter == "inactive":
            qs = qs.filter(is_active=False)
        if role_filter:
            if role_filter == ROLE_SUPER_ADMIN:
                qs = qs.filter(
                    Q(is_superuser=True)
                    | Q(user_roles__role__role_name__in=[ROLE_SUPER_ADMIN, ROLE_ADMIN])
                ).distinct()
            else:
                qs = qs.filter(
                    Q(organization_memberships__role__role_name=role_filter)
                    | Q(user_roles__role__role_name=role_filter)
                ).distinct()

        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        for u in page_obj.object_list:
            u.is_super_admin_user = is_platform_super_admin(u)
            u.has_password_set = u.has_usable_password()

        return render(
            request,
            self.template_name,
            {
                "active_nav": "users",
                "page_title": "Users",
                "topbar_search_url": reverse("superadmin:user_list"),
                "search_query": q,
                "org_filter": org_id,
                "status_filter": status_filter,
                "role_filter": role_filter,
                "role_choices": Role.RoleName.choices,
                "organizations": Organization.objects.order_by("name"),
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class SuperAdminUserCreateView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/users/form.html"

    def get(self, request):
        form = MemberCreateForm(organizations_qs=Organization.objects.filter(is_active=True).order_by("name"))
        return render(
            request,
            self.template_name,
            {
                "active_nav": "users",
                "page_title": "Create User / Member",
                "mode": "create",
                "form": form,
            },
        )

    def post(self, request):
        form = MemberCreateForm(
            request.POST,
            organizations_qs=Organization.objects.filter(is_active=True).order_by("name"),
        )
        if form.is_valid():
            cd = form.cleaned_data
            org = cd["organization"]
            try:
                user, created = org_services._get_or_create_org_user(
                    organization=org, email=cd["email"],
                    password=cd.get("password") or "",
                    first_name=cd["first_name"],
                    last_name=cd.get("last_name") or "",
                    is_staff=cd["role_name"] in ORG_STAFF_ROLES,
                    allow_invite_without_password=True,
                )
                org_services.add_or_update_member(
                    organization=org,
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
                    action="SUPERADMIN_USER_CREATED",
                    entity_type="User",
                    entity_id=user.id,
                    organization=org,
                    after_data={"email": user.email, "role": cd["role_name"]},
                    ip_address=get_client_ip(request),
                )
                if not user.has_usable_password():
                    stash_setup_link(request, user, organization=org)
                    messages.success(
                        request,
                        f"User {user.email} assigned to {org.name}. Copy their password setup link below.",
                    )
                    return redirect("superadmin:org_members", org_id=org.id)
                messages.success(request, f"User {user.email} assigned to {org.name}.")
                return redirect("superadmin:user_list")

        return render(
            request,
            self.template_name,
            {
                "active_nav": "users",
                "page_title": "Create User / Member",
                "mode": "create",
                "form": form,
            },
        )


class SuperAdminUserEditView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/users/form.html"

    def get(self, request, user_id: int):
        target_user = get_object_or_404(User, id=user_id)
        form = GlobalUserUpdateForm(
            initial={
                "first_name": target_user.first_name,
                "last_name": target_user.last_name,
                "is_active": target_user.is_active,
                "is_verified": target_user.is_verified,
            }
        )
        return render(
            request,
            self.template_name,
            {
                "active_nav": "users",
                "page_title": f"Edit {target_user.email}",
                "mode": "edit",
                "target_user": target_user,
                "form": form,
            },
        )

    def post(self, request, user_id: int):
        target_user = get_object_or_404(User, id=user_id)
        form = GlobalUserUpdateForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            with transaction.atomic():
                target_user.first_name = cd["first_name"].strip()
                target_user.last_name = (cd.get("last_name") or "").strip()
                target_user.is_active = cd.get("is_active", False)
                target_user.is_verified = cd.get("is_verified", False)
                target_user.save(
                    update_fields=["first_name", "last_name", "is_active", "is_verified", "updated_at"]
                )
                if cd.get("organization") and cd.get("role_name"):
                    org_services.add_or_update_member(
                        organization=cd["organization"],
                        user=target_user,
                        role_name=cd["role_name"],
                        invited_by=request.user,
                        is_active=True,
                    )
                log_admin_action(
                    actor=request.user,
                    action="SUPERADMIN_USER_UPDATED",
                    entity_type="User",
                    entity_id=target_user.id,
                    organization=cd.get("organization"),
                    after_data={
                        "email": target_user.email,
                        "is_active": target_user.is_active,
                        "is_verified": target_user.is_verified,
                        "role": cd.get("role_name") or "",
                    },
                    ip_address=get_client_ip(request),
                )
            messages.success(request, f"Updated user {target_user.email}.")
            return redirect("superadmin:user_list")

        return render(
            request,
            self.template_name,
            {
                "active_nav": "users",
                "page_title": f"Edit {target_user.email}",
                "mode": "edit",
                "target_user": target_user,
                "form": form,
            },
        )


class SuperAdminUserToggleActiveView(SuperAdminRequiredMixin, View):
    def post(self, request, user_id: int):
        target_user = get_object_or_404(User, id=user_id)
        if target_user.id == request.user.id:
            messages.error(request, "You cannot deactivate your own Super Admin account.")
            return redirect("superadmin:user_list")
        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=["is_active", "updated_at"])
        log_admin_action(
            actor=request.user,
            action="USER_STATUS_TOGGLED",
            entity_type="User",
            entity_id=target_user.id,
            after_data={"is_active": target_user.is_active},
            ip_address=get_client_ip(request),
        )
        messages.success(request, f"User {target_user.email} status updated.")
        return redirect("superadmin:user_list")


class SuperAdminInstrumentListView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/instruments/list.html"

    def get(self, request):
        qs = Instrument.objects.select_related(
            "exchange", "organization"
        ).order_by("exchange__exchange_code", "trading_symbol")
        q = (request.GET.get("q") or "").strip()
        org_id = (request.GET.get("org") or "").strip()
        if q:
            qs = qs.filter(Q(trading_symbol__icontains=q) | Q(underlying_symbol__icontains=q))
        if org_id.isdigit():
            qs = qs.filter(organization_id=int(org_id))
        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        sync_state = ZerodhaInstrumentSync.objects.filter(pk=1).first()
        return render(
            request,
            self.template_name,
            {
                "active_nav": "instruments",
                "page_title": "Instruments",
                "topbar_search_url": reverse("superadmin:instrument_list"),
                "search_query": q,
                "org_filter": org_id,
                "exchanges": Exchange.objects.all(),
                "organizations": Organization.objects.order_by("name"),
                "page_obj": page_obj,
                "query_string": query_string,
                "zerodha_sync": {
                    "token_ready": bool(sync_state and sync_state.has_valid_token),
                    "token_expires_at": (
                        sync_state.token_expires_at if sync_state else None
                    ),
                    "last_sync_at": sync_state.last_sync_at if sync_state else None,
                    "last_sync_status": (
                        sync_state.get_last_sync_status_display()
                        if sync_state
                        else "Never synced"
                    ),
                    "last_sync_count": sync_state.last_sync_count if sync_state else 0,
                    "last_sync_error": sync_state.last_sync_error if sync_state else "",
                    "credentials_configured": has_zerodha_app_credentials(),
                },
            },
        )


class SuperAdminZerodhaInstrumentConnectView(SuperAdminRequiredMixin, View):
    def post(self, request):
        try:
            callback_url = ZerodhaBrokerAdapter.get_trusted_callback_url(request)
            expected_path = reverse("brokers:broker-callback-relay").rstrip("/")
            if urlsplit(callback_url).path.rstrip("/") != expected_path:
                raise WiseInvestorError(
                    "Set ZERODHA_REDIRECT_URL to the registered "
                    "/api/v1/brokers/callback/relay/ URL for app-wide instrument login."
                )
            login_url = start_zerodha_instrument_authorization(request.user)
        except WiseInvestorError as exc:
            messages.error(request, exc.message)
            return redirect("superadmin:instrument_list")

        log_admin_action(
            actor=request.user,
            action="ZERODHA_INSTRUMENT_AUTH_STARTED",
            entity_type="InstrumentCatalog",
            entity_id="ZERODHA",
            after_data={"provider": "ZERODHA"},
            ip_address=get_client_ip(request),
        )
        return redirect(login_url)


class SuperAdminZerodhaInstrumentSyncView(SuperAdminRequiredMixin, View):
    def post(self, request):
        try:
            count = sync_zerodha_instruments()
        except WiseInvestorError as exc:
            messages.error(request, exc.message)
        else:
            log_admin_action(
                actor=request.user,
                action="ZERODHA_INSTRUMENTS_SYNCED",
                entity_type="InstrumentCatalog",
                entity_id="ZERODHA",
                after_data={"instrument_count": count},
                ip_address=get_client_ip(request),
            )
            messages.success(
                request, f"Synced {count:,} Zerodha instruments into the master."
            )
        return redirect("superadmin:instrument_list")


class SuperAdminSubscriptionListView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/subscriptions/list.html"

    def get(self, request):
        plans_qs = SubscriptionPlan.objects.select_related("organization").order_by("price")
        subs_qs = UserSubscription.objects.select_related(
            "user", "subscription_plan", "subscription_plan__organization"
        ).order_by("-created_at")
        q = (request.GET.get("q") or "").strip()
        org_id = (request.GET.get("org") or "").strip()
        if q:
            plans_qs = plans_qs.filter(Q(plan_name__icontains=q) | Q(plan_code__icontains=q))
            subs_qs = subs_qs.filter(
                Q(user__email__icontains=q) | Q(subscription_plan__plan_name__icontains=q)
            )
        if org_id.isdigit():
            plans_qs = plans_qs.filter(organization_id=int(org_id))
            subs_qs = subs_qs.filter(subscription_plan__organization_id=int(org_id))

        page_obj, query_string = paginate_queryset(request, subs_qs, per_page=12)
        return render(
            request,
            self.template_name,
            {
                "active_nav": "subscriptions",
                "page_title": "Subscriptions",
                "topbar_search_url": reverse("superadmin:subscription_list"),
                "search_query": q,
                "org_filter": org_id,
                "organizations": Organization.objects.order_by("name"),
                "plans": plans_qs[:20],
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class SuperAdminRecommendationListView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/recommendations/list.html"

    def get(self, request):
        qs = Recommendation.objects.select_related("organization", "exchange", "created_by").order_by("-created_at")
        q = (request.GET.get("q") or "").strip()
        org_id = (request.GET.get("org") or "").strip()
        status_filter = (request.GET.get("status") or "").strip()
        if q:
            qs = qs.filter(
                Q(title__icontains=q)
                | Q(recommendation_code__icontains=q)
                | Q(underlying_symbol__icontains=q)
            )
        if org_id.isdigit():
            qs = qs.filter(organization_id=int(org_id))
        if status_filter:
            qs = qs.filter(status=status_filter)

        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        return render(
            request,
            self.template_name,
            {
                "active_nav": "recommendations",
                "page_title": "Recommendations",
                "topbar_search_url": reverse("superadmin:recommendation_list"),
                "search_query": q,
                "org_filter": org_id,
                "status_filter": status_filter,
                "status_choices": Recommendation.Status.choices,
                "organizations": Organization.objects.order_by("name"),
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class SuperAdminResearchListView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/research/list.html"

    def get(self, request):
        qs = ResearchArticle.objects.select_related("organization", "author").order_by("-created_at")
        q = (request.GET.get("q") or "").strip()
        org_id = (request.GET.get("org") or "").strip()
        if q:
            qs = qs.filter(Q(title__icontains=q) | Q(summary__icontains=q))
        if org_id.isdigit():
            qs = qs.filter(organization_id=int(org_id))
        page_obj, query_string = paginate_queryset(request, qs, per_page=15)
        return render(
            request,
            self.template_name,
            {
                "active_nav": "research",
                "page_title": "Research",
                "topbar_search_url": reverse("superadmin:research_list"),
                "search_query": q,
                "org_filter": org_id,
                "organizations": Organization.objects.order_by("name"),
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class SuperAdminAuditListView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/audit/list.html"

    def get(self, request):
        qs = AdminAuditLog.objects.select_related("organization", "actor").order_by("-created_at")
        q = (request.GET.get("q") or "").strip()
        org_id = (request.GET.get("org") or "").strip()
        if q:
            qs = qs.filter(
                Q(action__icontains=q)
                | Q(entity_type__icontains=q)
                | Q(actor__email__icontains=q)
            )
        if org_id.isdigit():
            qs = qs.filter(organization_id=int(org_id))
        page_obj, query_string = paginate_queryset(request, qs, per_page=20)
        return render(
            request,
            self.template_name,
            {
                "active_nav": "audit",
                "page_title": "Audit Logs",
                "topbar_search_url": reverse("superadmin:audit_list"),
                "search_query": q,
                "org_filter": org_id,
                "organizations": Organization.objects.order_by("name"),
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class SuperAdminSettingsListView(SuperAdminRequiredMixin, View):
    template_name = "superadmin/settings/list.html"

    def _context(self, request, form=None):
        settings_qs = SystemSetting.objects.select_related("organization", "updated_by").order_by("setting_key")
        disclosures = RiskDisclosure.objects.select_related("organization").order_by("-effective_from")[:20]
        org_id = (request.GET.get("org") or "").strip()
        if org_id.isdigit():
            settings_qs = settings_qs.filter(organization_id=int(org_id))
        page_obj, query_string = paginate_queryset(request, settings_qs, per_page=15)
        return {
            "active_nav": "settings",
            "page_title": "Settings",
            "org_filter": org_id,
            "organizations": Organization.objects.order_by("name"),
            "disclosures": disclosures,
            "page_obj": page_obj,
            "query_string": query_string,
            "form": form or SystemSettingForm(),
        }

    def get(self, request):
        return render(request, self.template_name, self._context(request))

    def post(self, request):
        form = SystemSettingForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            org = cd.get("organization")
            setting, _ = SystemSetting.objects.update_or_create(
                organization=org,
                setting_key=cd["setting_key"].strip(),
                defaults={
                    "setting_value": cd["setting_value"],
                    "updated_by": request.user,
                },
            )
            log_admin_action(
                actor=request.user,
                action="SYSTEM_SETTING_SAVED",
                entity_type="SystemSetting",
                entity_id=setting.id,
                organization=org,
                after_data={"key": setting.setting_key},
                ip_address=get_client_ip(request),
            )
            messages.success(request, f"Saved setting '{setting.setting_key}'.")
            return redirect("superadmin:settings_list")
        return render(request, self.template_name, self._context(request, form=form))
