"""Server-rendered SuperAdmin & Organization Portal UI views."""
import json

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.db.models import Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from apps.accounts.models import Role, User
from apps.audit.models import AdminAuditLog
from apps.audit.services import log_admin_action
from apps.brokers.models import Broker
from apps.configuration.models import RiskDisclosure, SystemSetting
from apps.instruments.models import Exchange, Instrument
from apps.organizations import services
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.models import Recommendation
from apps.research.models import ResearchArticle
from apps.subscriptions.models import SubscriptionPlan
from common.exceptions import WiseInvestorError
from common.permissions import (
    ROLE_ADMIN,
    ROLE_RESEARCH_ANALYST,
    ROLE_SUPPORT,
    is_platform_super_admin,
)
from common.utilities import get_client_ip


def _staff_memberships_for_user(user):
    return (
        OrganizationMembership.objects.filter(
            user=user,
            is_active=True,
            organization__is_active=True,
            role__role_name__in=[ROLE_ADMIN, ROLE_RESEARCH_ANALYST, ROLE_SUPPORT],
        )
        .select_related("organization", "role")
        .order_by("-is_default", "organization__name")
    )


class PortalLoginView(View):
    template_name = "organizations/login.html"

    def get(self, request):
        if request.user.is_authenticated:
            if is_platform_super_admin(request.user):
                return redirect("org_ui:superadmin-dashboard")
            return redirect("org_ui:org-portal-home")
        return render(
            request,
            self.template_name,
            {"next": request.GET.get("next", "")},
        )

    def post(self, request):
        email = (request.POST.get("email") or "").strip().lower()
        password = request.POST.get("password") or ""
        next_url = (request.POST.get("next") or "").strip()

        user = authenticate(request, username=email, password=password)
        if user is None:
            user = authenticate(request, email=email, password=password)

        if user is None:
            messages.error(request, "Invalid email or password.")
            return render(
                request,
                self.template_name,
                {"email": email, "next": next_url},
                status=401,
            )

        if not user.is_active:
            messages.error(request, "This user account is inactive.")
            return render(
                request,
                self.template_name,
                {"email": email, "next": next_url},
                status=403,
            )

        login(request, user)
        if next_url.startswith("/"):
            return redirect(next_url)
        if is_platform_super_admin(user):
            return redirect("org_ui:superadmin-dashboard")
        return redirect("org_ui:org-portal-home")


class PortalLogoutView(View):
    def post(self, request):
        logout(request)
        return redirect("org_ui:portal-login")

    def get(self, request):
        logout(request)
        return redirect("org_ui:portal-login")


class SuperAdminDashboardView(View):
    template_name = "organizations/superadmin_dashboard.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('org_ui:portal-login')}?next={request.path}")
        if not is_platform_super_admin(request.user):
            return redirect("org_ui:org-portal-home")
        return super().dispatch(request, *args, **kwargs)

    def _build_context(self, form_data=None):
        orgs = list(
            Organization.objects.annotate(
                active_member_count=Count(
                    "memberships", filter=Q(memberships__is_active=True), distinct=True
                ),
                admin_count=Count(
                    "memberships",
                    filter=Q(
                        memberships__is_active=True,
                        memberships__role__role_name=ROLE_ADMIN,
                    ),
                    distinct=True,
                ),
                recommendation_count=Count("recommendations", distinct=True),
            ).order_by("-is_platform_org", "name", "id")
        )
        org_admins_map: dict[int, list[str]] = {}
        for m in OrganizationMembership.objects.filter(
            is_active=True, role__role_name=ROLE_ADMIN
        ).select_related("user"):
            org_admins_map.setdefault(m.organization_id, []).append(m.user.email)

        for org in orgs:
            org.admin_emails = org_admins_map.get(org.id, [])

        superadmin_org = next((o for o in orgs if o.is_platform_org), None)
        return {
            "superadmin_org": superadmin_org,
            "organizations": orgs,
            "total_orgs": len(orgs),
            "active_orgs": sum(1 for o in orgs if o.is_active),
            "total_memberships": OrganizationMembership.objects.filter(is_active=True).count(),
            "form_data": form_data or {},
        }

    def get(self, request):
        return render(request, self.template_name, self._build_context())

    def post(self, request):
        action = request.POST.get("action", "create_org")
        if action == "toggle_active":
            org_id = request.POST.get("org_id")
            org = Organization.objects.filter(id=org_id).first()
            if org is None:
                messages.error(request, "Organization not found.")
            elif org.is_platform_org:
                messages.warning(request, "The Platform SuperAdmin organization cannot be deactivated.")
            else:
                org.is_active = not org.is_active
                org.save(update_fields=["is_active", "updated_at"])
                log_admin_action(
                    actor=request.user,
                    organization=org,
                    action="ORGANIZATION_TOGGLE_ACTIVE",
                    entity_type="Organization",
                    entity_id=str(org.id),
                    after_data={"is_active": org.is_active},
                    ip_address=get_client_ip(request),
                )
                messages.success(
                    request,
                    f"Organization '{org.name}' is now {'Active' if org.is_active else 'Inactive'}.",
                )
            return redirect("org_ui:superadmin-dashboard")

        # Default: Create new Organization + its dedicated Admin account
        name = (request.POST.get("name") or "").strip()
        code = (request.POST.get("code") or "").strip().upper()
        slug = (request.POST.get("slug") or "").strip()
        contact_email = (request.POST.get("contact_email") or "").strip()
        description = (request.POST.get("description") or "").strip()
        admin_email = (request.POST.get("admin_email") or "").strip()
        admin_password = request.POST.get("admin_password") or ""
        admin_first_name = (request.POST.get("admin_first_name") or "").strip()
        admin_last_name = (request.POST.get("admin_last_name") or "").strip()

        if not name or not code:
            messages.error(request, "Organization Name and Code are required.")
            return render(
                request,
                self.template_name,
                self._build_context(form_data=request.POST),
                status=400,
            )

        if not admin_email:
            messages.error(request, "An Organization Admin email is required.")
            return render(
                request,
                self.template_name,
                self._build_context(form_data=request.POST),
                status=400,
            )

        try:
            org = services.create_organization(
                name=name,
                code=code,
                slug=slug,
                contact_email=contact_email or admin_email,
                description=description,
                created_by=request.user,
                admin_email=admin_email,
                admin_password=admin_password,
                admin_first_name=admin_first_name,
                admin_last_name=admin_last_name,
            )
            log_admin_action(
                actor=request.user,
                organization=org,
                action="ORGANIZATION_CREATE",
                entity_type="Organization",
                entity_id=str(org.id),
                after_data={
                    "name": org.name,
                    "code": org.code,
                    "admin_email": admin_email,
                },
                ip_address=get_client_ip(request),
            )
            messages.success(
                request,
                f"Created organization '{org.name}' ({org.code}) with admin '{admin_email}'.",
            )
            return redirect("org_ui:org-detail-ui", org_id=org.id)
        except WiseInvestorError as exc:
            messages.error(request, exc.message)
            return render(
                request,
                self.template_name,
                self._build_context(form_data=request.POST),
                status=400,
            )


class OrganizationPortalHomeView(View):
    template_name = "organizations/org_switcher.html"

    def get(self, request):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('org_ui:portal-login')}?next={request.path}")

        if is_platform_super_admin(request.user):
            return redirect("org_ui:superadmin-dashboard")

        memberships = list(_staff_memberships_for_user(request.user))
        if not memberships:
            return render(
                request,
                self.template_name,
                {"memberships": [], "no_access": True},
                status=403,
            )
        if len(memberships) == 1:
            return redirect("org_ui:org-detail-ui", org_id=memberships[0].organization_id)
        return render(
            request,
            self.template_name,
            {"memberships": memberships, "no_access": False},
        )


class OrganizationDetailUIView(View):
    template_name = "organizations/organization_detail.html"

    def _authorize(self, request, org_id: int):
        org = Organization.objects.filter(id=org_id).first()
        if org is None:
            return None, None, False, False

        super_admin = is_platform_super_admin(request.user)
        membership = (
            OrganizationMembership.objects.select_related("role")
            .filter(organization=org, user=request.user, is_active=True)
            .first()
        )
        if super_admin:
            return org, membership, True, True

        if (
            not org.is_active
            or membership is None
            or membership.role.role_name
            not in (ROLE_ADMIN, ROLE_RESEARCH_ANALYST, ROLE_SUPPORT)
        ):
            return org, membership, False, False

        can_manage = membership.role.role_name == ROLE_ADMIN
        return org, membership, True, can_manage

    def _build_context(self, request, org: Organization, membership, can_manage: bool):
        members = (
            OrganizationMembership.objects.filter(organization=org)
            .select_related("user", "role")
            .order_by("role__role_name", "user__email")
        )
        return {
            "org": org,
            "current_membership": membership,
            "is_super_admin": is_platform_super_admin(request.user),
            "can_manage": can_manage,
            "members": members,
            "role_choices": Role.RoleName.choices,
            "brokers": Broker.objects.filter(organization=org).order_by("broker_name"),
            "exchanges": Exchange.objects.filter(organization=org).order_by("exchange_code"),
            "instruments": Instrument.objects.filter(organization=org)
            .select_related("exchange")
            .order_by("trading_symbol")[:50],
            "plans": SubscriptionPlan.objects.filter(organization=org).order_by("price"),
            "settings_list": SystemSetting.objects.filter(organization=org).order_by("setting_key"),
            "disclosures": RiskDisclosure.objects.filter(organization=org).order_by("-effective_from"),
            "recommendations": Recommendation.objects.filter(organization=org)
            .select_related("exchange")
            .order_by("-created_at")[:25],
            "research_articles": ResearchArticle.objects.filter(organization=org)
            .select_related("author")
            .order_by("-created_at")[:25],
            "audit_logs": AdminAuditLog.objects.filter(organization=org)
            .select_related("actor")
            .order_by("-created_at")[:25],
        }

    def get(self, request, org_id: int):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('org_ui:portal-login')}?next={request.path}")

        org, membership, allowed, can_manage = self._authorize(request, org_id)
        if org is None:
            return HttpResponseForbidden("Organization not found.")
        if not allowed:
            return HttpResponseForbidden(
                "You do not have admin/staff permission to access this organization."
            )
        return render(
            request,
            self.template_name,
            self._build_context(request, org, membership, can_manage),
        )

    def post(self, request, org_id: int):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('org_ui:portal-login')}?next={request.path}")

        org, membership, allowed, can_manage = self._authorize(request, org_id)
        if org is None or not allowed:
            return HttpResponseForbidden("Access denied.")
        if not can_manage:
            messages.error(request, "Organization Admin permission required to make changes.")
            return redirect("org_ui:org-detail-ui", org_id=org.id)

        action = request.POST.get("action", "")
        super_admin = is_platform_super_admin(request.user)

        try:
            if action == "update_org":
                org.name = (request.POST.get("name") or org.name).strip()
                org.contact_email = (request.POST.get("contact_email") or "").strip().lower()
                org.description = (request.POST.get("description") or "").strip()
                if super_admin and not org.is_platform_org:
                    org.is_active = request.POST.get("is_active") == "on"
                org.save()
                log_admin_action(
                    actor=request.user,
                    organization=org,
                    action="ORGANIZATION_UPDATE",
                    entity_type="Organization",
                    entity_id=str(org.id),
                    after_data={"name": org.name, "is_active": org.is_active},
                    ip_address=get_client_ip(request),
                )
                messages.success(request, "Organization details updated.")

            elif action == "add_member":
                email = (request.POST.get("email") or "").strip()
                password = request.POST.get("password") or ""
                first_name = (request.POST.get("first_name") or "").strip()
                last_name = (request.POST.get("last_name") or "").strip()
                role_name = request.POST.get("role_name") or Role.RoleName.USER
                is_default = request.POST.get("is_default") == "on"

                if not email:
                    messages.error(request, "Member email is required.")
                    return redirect("org_ui:org-detail-ui", org_id=org.id)

                target_user, created_user = services._get_or_create_org_user(
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    is_staff=role_name in (ROLE_ADMIN, ROLE_RESEARCH_ANALYST, ROLE_SUPPORT),
                )
                mem, created_mem = services.add_or_update_member(
                    organization=org,
                    user=target_user,
                    role_name=role_name,
                    invited_by=request.user,
                    is_active=True,
                    is_default=True if is_default else None,
                )
                log_admin_action(
                    actor=request.user,
                    organization=org,
                    action="ORG_MEMBER_ADD" if created_mem else "ORG_MEMBER_UPDATE",
                    entity_type="OrganizationMembership",
                    entity_id=str(mem.id),
                    after_data={
                        "user_email": target_user.email,
                        "role_name": role_name,
                        "new_user_created": created_user,
                    },
                    ip_address=get_client_ip(request),
                )
                msg = f"Saved {target_user.email} as {role_name}."
                if created_user:
                    msg += " (New account created and verified.)"
                messages.success(request, msg)

            elif action == "update_member_role":
                member_user_id = int(request.POST.get("user_id"))
                role_name = request.POST.get("role_name")
                target_user = User.objects.filter(id=member_user_id).first()
                if target_user:
                    mem, _ = services.add_or_update_member(
                        organization=org,
                        user=target_user,
                        role_name=role_name,
                        invited_by=request.user,
                    )
                    log_admin_action(
                        actor=request.user,
                        organization=org,
                        action="ORG_MEMBER_UPDATE",
                        entity_type="OrganizationMembership",
                        entity_id=str(mem.id),
                        after_data={"user_email": target_user.email, "role_name": role_name},
                        ip_address=get_client_ip(request),
                    )
                    messages.success(request, f"Updated {target_user.email} role to {role_name}.")

            elif action == "toggle_member_active":
                member_user_id = int(request.POST.get("user_id"))
                mem = OrganizationMembership.objects.select_related("user").filter(
                    organization=org, user_id=member_user_id
                ).first()
                if mem:
                    mem.is_active = not mem.is_active
                    mem.save(update_fields=["is_active", "updated_at"])
                    messages.success(
                        request,
                        f"{mem.user.email} is now {'Active' if mem.is_active else 'Inactive'} in {org.code}.",
                    )

            elif action == "remove_member":
                member_user_id = int(request.POST.get("user_id"))
                target_user = User.objects.filter(id=member_user_id).first()
                if target_user:
                    services.remove_member(
                        organization=org,
                        user=target_user,
                        allow_last_admin=super_admin,
                    )
                    messages.success(request, f"Removed {target_user.email} from {org.code}.")

            elif action == "upsert_setting":
                key = (request.POST.get("setting_key") or "").strip()
                raw_val = (request.POST.get("setting_value") or "{}").strip()
                if not key:
                    messages.error(request, "Setting key is required.")
                else:
                    try:
                        parsed_val = json.loads(raw_val)
                    except json.JSONDecodeError:
                        parsed_val = {"value": raw_val}
                    setting, _ = SystemSetting.objects.update_or_create(
                        organization=org,
                        setting_key=key,
                        defaults={"setting_value": parsed_val, "updated_by": request.user},
                    )
                    log_admin_action(
                        actor=request.user,
                        organization=org,
                        action="SYSTEM_SETTING_UPSERT",
                        entity_type="SystemSetting",
                        entity_id=str(setting.id),
                        after_data={"setting_key": key, "setting_value": parsed_val},
                        ip_address=get_client_ip(request),
                    )
                    messages.success(request, f"Saved setting '{key}'.")

        except WiseInvestorError as exc:
            messages.error(request, exc.message)

        return redirect("org_ui:org-detail-ui", org_id=org.id)
