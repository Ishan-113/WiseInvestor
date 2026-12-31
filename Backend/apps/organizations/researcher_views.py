"""Views for Public Research Analyst Directory, Profile Entry, and Researcher Workspace."""
from urllib.parse import urlencode

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from rest_framework.exceptions import ValidationError as DRFValidationError

from apps.accounts.models import Role
from apps.audit.models import AdminAuditLog
from apps.audit.services import log_admin_action
from apps.organizations.forms import (
    RecommendationAuthoringForm,
    RecommendationLegFormSet,
    RecommendationTransitionForm,
    validate_leg_instruments_for_category,
)
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.portal_utils import (
    OrganizationPortalMixin,
    build_org_nav_items,
    build_portal_base_url,
    format_org_activity_log,
    get_analyst_public_identifier,
    is_active_verified_research_analyst,
    is_platform_super_admin,
    paginate_queryset,
    resolve_analyst_by_identifier,
    user_has_any_perm,
)
from common.permissions import ORG_ADMIN_ROLES
from apps.instruments.models import Instrument
from apps.configuration.models import SystemSetting
from apps.recommendations import services as rec_services
from apps.recommendations.models import Recommendation, RecommendationLeg
from apps.recommendations.serializers import AdminRecommendationWriteSerializer
from apps.research.models import ResearchArticle
from common.exceptions import WiseInvestorError
from common.utilities import get_client_ip

PUBLIC_VISIBLE_REC_STATUSES = (
    Recommendation.Status.PUBLISHED,
    Recommendation.Status.ACTIVE,
    Recommendation.Status.PAUSED,
    Recommendation.Status.CLOSED,
)

EDITABLE_REC_STATUSES = (
    Recommendation.Status.DRAFT,
    Recommendation.Status.PUBLISHED,
    Recommendation.Status.ACTIVE,
    Recommendation.Status.PAUSED,
)


def _public_analyst_display_name(membership: OrganizationMembership) -> str:
    return membership.user.full_name or "Research Analyst"


def _optional_portal_nav_context(request, organization: Organization) -> dict:
    """Provide sidebar navigation and role/perm context when an authenticated org member or super admin views a public analyst page."""
    user = getattr(request, "user", None)
    if (
        not user
        or not user.is_authenticated
        or not getattr(user, "is_active", False)
        or not getattr(user, "is_verified", False)
    ):
        return {}
    membership = (
        OrganizationMembership.objects.select_related("role", "organization")
        .filter(organization=organization, user=user, is_active=True)
        .first()
    )
    is_super = is_platform_super_admin(user)
    if membership is None and not is_super:
        return {}
    is_org_admin = is_super or (
        membership is not None and membership.role.role_name in ORG_ADMIN_ROLES
    )
    return {
        "org_nav_items": build_org_nav_items(
            user, organization, membership=membership
        ),
        "membership": membership,
        "is_org_admin": is_org_admin,
        "is_research_analyst": is_active_verified_research_analyst(membership),
        "can_view_member": user_has_any_perm(
            user, ("organizations.view_organizationmembership",), membership=membership
        ),
        "can_change_member": user_has_any_perm(
            user, ("organizations.change_organizationmembership",), membership=membership
        ),
        "can_view_recommendation": user_has_any_perm(
            user,
            (
                "recommendations.view_recommendation",
                "recommendations.add_recommendation",
                "recommendations.change_recommendation",
            ),
            membership=membership,
        ),
        "active_nav": "org_analysts",
    }


def _build_public_analyst_cards(memberships, request, organization: Organization | None = None):
    """Build strictly public-safe analyst directory cards (zero emails/IDs/drafts)."""
    memberships = list(memberships)
    if not memberships:
        return []
    org_ids = {organization.id if organization is not None else m.organization_id for m in memberships}
    user_ids = {m.user_id for m in memberships}
    # Group on the organization AND user, since a legacy analyst can belong to
    # multiple organizations. Only public statuses are counted as before.
    rec_counts = {
        (org_id, user_id): total
        for org_id, user_id, total in Recommendation.objects.filter(
            organization_id__in=org_ids,
            created_by_id__in=user_ids,
            status__in=PUBLIC_VISIBLE_REC_STATUSES,
        ).order_by().values_list("organization_id", "created_by_id").annotate(total=Count("id"))
    }
    article_counts = {
        (org_id, user_id): total
        for org_id, user_id, total in ResearchArticle.objects.filter(
            organization_id__in=org_ids,
            author_id__in=user_ids,
            status=ResearchArticle.Status.PUBLISHED,
        ).order_by().values_list("organization_id", "author_id").annotate(total=Count("id"))
    }
    viewer = getattr(request, "user", None)
    viewer_authenticated = bool(
        viewer
        and viewer.is_authenticated
        and getattr(viewer, "is_active", False)
        and getattr(viewer, "is_verified", False)
    )
    viewer_membership_by_org: dict[int, OrganizationMembership | None] = {}
    if viewer_authenticated:
        for vm in (
            OrganizationMembership.objects.select_related("role", "organization", "user")
            .filter(organization_id__in=org_ids, user=viewer, is_active=True)
        ):
            viewer_membership_by_org[vm.organization_id] = vm

    cards = []
    for m in memberships:
        org = organization or m.organization
        pair = org.id, m.user_id
        pub_rec_count = rec_counts.get(pair, 0)
        pub_art_count = article_counts.get(pair, 0)
        analyst_slug = get_analyst_public_identifier(m)
        profile_path = reverse(
            "org_portal:analyst_profile",
            kwargs={"organization_slug": org.slug, "analyst_slug": analyst_slug},
        )
        workspace_path = reverse(
            "org_portal:researcher_workspace",
            kwargs={"organization_slug": org.slug},
        )
        login_path = reverse(
            "org_portal:login",
            kwargs={"organization_slug": org.slug},
        )
        viewer_mem = viewer_membership_by_org.get(org.id) if viewer_authenticated else None
        viewer_is_org_analyst = is_active_verified_research_analyst(viewer_mem)
        viewer_is_org_member = bool(
            viewer_authenticated and (viewer_mem is not None or is_platform_super_admin(viewer))
        )
        cards.append(
            {
                "display_name": _public_analyst_display_name(m),
                "organization": org,
                "role_label": "Research Analyst",
                "joined_at": m.created_at,
                "published_rec_count": pub_rec_count,
                "published_article_count": pub_art_count,
                "analyst_slug": analyst_slug,
                "profile_url": profile_path,
                "login_workspace_url": f"{login_path}?{urlencode({'next': workspace_path})}",
                "is_current_user": bool(
                    viewer_authenticated and viewer.id == m.user_id
                ),
                "viewer_is_org_analyst": viewer_is_org_analyst,
                "viewer_is_org_member": viewer_is_org_member,
                "workspace_url": workspace_path,
            }
        )
    return cards


def _portal_transition(*, recommendation, target_status, actor, reason, publish_requested):
    # A review form opened before auto-publish was enabled must still go to review.
    if (publish_requested and recommendation.status == Recommendation.Status.DRAFT
            and target_status == Recommendation.Status.REVIEW
            and recommendation.recommendation_type == Recommendation.RecommendationType.LIVE
            and SystemSetting.auto_publish_enabled(recommendation.organization)):
        target_status = Recommendation.Status.PUBLISHED
        reason = ("Auto-published by organization policy. " + reason).strip()
    return rec_services.transition_recommendation_status(
        recommendation=recommendation, target_status=target_status, actor=actor, reason=reason,
    )


def _allowed_portal_transitions(
    rec: Recommendation, *, is_approver: bool
) -> list[dict[str, str]]:
    """
    Return permitted next status actions for `rec` based on `ALLOWED_STATUS_TRANSITIONS`
    and role approval governance (non-approvers cannot directly publish).
    """
    allowed_targets = rec_services.ALLOWED_STATUS_TRANSITIONS.get(rec.status, set())
    actions: list[dict[str, str]] = []

    if rec.status == Recommendation.Status.DRAFT:
        if Recommendation.Status.REVIEW in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.REVIEW,
                    "auto_publish": rec.recommendation_type == Recommendation.RecommendationType.LIVE
                    and SystemSetting.auto_publish_enabled(rec.organization),
                    "label": "Submit for Review",
                    "tone": "primary",
                }
            )
        if (
            is_approver
            and Recommendation.Status.PUBLISHED in allowed_targets
            and rec.recommendation_type != Recommendation.RecommendationType.HISTORICAL
        ):
            actions.append(
                {
                    "status": Recommendation.Status.PUBLISHED,
                    "label": "Approve & Publish",
                    "tone": "success",
                }
            )
        if Recommendation.Status.CANCELLED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.CANCELLED,
                    "label": "Cancel Draft",
                    "tone": "danger",
                }
            )
    elif rec.status == Recommendation.Status.REVIEW:
        if (
            is_approver
            and Recommendation.Status.PUBLISHED in allowed_targets
            and rec.recommendation_type != Recommendation.RecommendationType.HISTORICAL
        ):
            actions.append(
                {
                    "status": Recommendation.Status.PUBLISHED,
                    "label": "Approve & Publish",
                    "tone": "success",
                }
            )
        if Recommendation.Status.DRAFT in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.DRAFT,
                    "label": "Return to Draft" if is_approver else "Withdraw to Draft",
                    "tone": "ghost",
                }
            )
        if Recommendation.Status.CANCELLED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.CANCELLED,
                    "label": "Cancel Submission",
                    "tone": "danger",
                }
            )
    elif rec.status == Recommendation.Status.PUBLISHED:
        if Recommendation.Status.ACTIVE in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.ACTIVE,
                    "label": "Mark Active",
                    "tone": "success",
                }
            )
        if Recommendation.Status.PAUSED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.PAUSED,
                    "label": "Pause",
                    "tone": "ghost",
                }
            )
        if Recommendation.Status.CLOSED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.CLOSED,
                    "label": "Close Strategy",
                    "tone": "ghost",
                }
            )
        if Recommendation.Status.CANCELLED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.CANCELLED,
                    "label": "Cancel",
                    "tone": "danger",
                }
            )
    elif rec.status == Recommendation.Status.ACTIVE:
        if Recommendation.Status.PAUSED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.PAUSED,
                    "label": "Pause",
                    "tone": "ghost",
                }
            )
        if Recommendation.Status.CLOSED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.CLOSED,
                    "label": "Close Strategy",
                    "tone": "ghost",
                }
            )
        if Recommendation.Status.CANCELLED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.CANCELLED,
                    "label": "Cancel",
                    "tone": "danger",
                }
            )
    elif rec.status == Recommendation.Status.PAUSED:
        if Recommendation.Status.ACTIVE in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.ACTIVE,
                    "label": "Resume Active",
                    "tone": "success",
                }
            )
        if Recommendation.Status.CLOSED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.CLOSED,
                    "label": "Close Strategy",
                    "tone": "ghost",
                }
            )
        if Recommendation.Status.CANCELLED in allowed_targets:
            actions.append(
                {
                    "status": Recommendation.Status.CANCELLED,
                    "label": "Cancel",
                    "tone": "danger",
                }
            )

    return actions


def _is_transition_permitted_for_actor(
    current_status: str, target_status: str, *, is_approver: bool
) -> bool:
    if target_status not in rec_services.ALLOWED_STATUS_TRANSITIONS.get(
        current_status, set()
    ):
        return False
    if target_status == Recommendation.Status.PUBLISHED and not is_approver:
        return False
    return True


def _build_leg_instrument_meta(leg_formset) -> dict:
    """Serialize metadata only for instruments currently selected/bound in `leg_formset`."""
    selected_ids: set[int] = set()
    for lf in leg_formset.forms:
        val = None
        if lf.is_bound:
            val = lf.data.get(lf.add_prefix("instrument"))
        elif isinstance(lf.initial, dict):
            val = lf.initial.get("instrument")
        if val:
            try:
                selected_ids.add(int(val))
            except (TypeError, ValueError):
                pass
    if not selected_ids:
        return {}
    from apps.organizations.workbench_views import serialize_instrument_meta

    qs = leg_formset.empty_form.fields["instrument"].queryset.filter(
        id__in=selected_ids
    ).select_related("exchange")
    return {str(inst.id): serialize_instrument_meta(inst) for inst in qs}


def _form_payload_to_serializer_dict(form: RecommendationAuthoringForm, leg_formset) -> dict:
    cd = form.cleaned_data
    legs_payload: list[dict] = []
    auto_idx = 1
    first_leg_instrument = None
    for leg_form in leg_formset.forms:
        lcd = getattr(leg_form, "cleaned_data", None) or {}
        if not lcd or lcd.get("DELETE") or not lcd.get("instrument"):
            continue
        if first_leg_instrument is None:
            first_leg_instrument = lcd["instrument"]
        legs_payload.append(
            {
                "leg_number": lcd.get("leg_number") or auto_idx,
                "instrument": lcd["instrument"].id,
                "transaction_type": lcd["transaction_type"],
                "product_type": lcd["product_type"],
                "quantity_type": (
                    RecommendationLeg.QuantityType.UNITS
                    if cd["category"] == Recommendation.Category.EQUITY
                    or lcd["instrument"].instrument_type == Instrument.InstrumentType.EQ
                    else lcd["quantity_type"]
                ),
                "recommended_quantity": lcd["recommended_quantity"],
                "entry_price_min": lcd.get("entry_price_min"),
                "entry_price_max": lcd.get("entry_price_max"),
                "target_price": lcd.get("target_price"),
                "stop_loss_price": lcd.get("stop_loss_price"),
                "notes": (lcd.get("notes") or "").strip(),
            }
        )
        auto_idx += 1

    underlying_symbol = (cd.get("underlying_symbol") or "").strip().upper()
    if not underlying_symbol and first_leg_instrument is not None:
        underlying_symbol = (
            first_leg_instrument.underlying_symbol or first_leg_instrument.trading_symbol
        ).upper()

    return {
        "title": cd["title"],
        "description": (cd.get("description") or "").strip(),
        "strategy_type": cd["strategy_type"],
        "category": cd["category"],
        "underlying_symbol": underlying_symbol,
        "exchange": cd["exchange"].id,
        "expiry_date": cd["expiry_date"].isoformat() if cd.get("expiry_date") else None,
        "entry_start": cd["entry_start"].isoformat() if cd.get("entry_start") else None,
        "entry_end": cd["entry_end"].isoformat() if cd.get("entry_end") else None,
        "target_value": cd.get("target_value"),
        "stop_loss_value": cd.get("stop_loss_value"),
        "risk_level": cd["risk_level"],
        "estimated_capital": cd.get("estimated_capital"),
        "capital_source": (cd.get("capital_source") or "").strip(),
        "validity": cd["validity"],
        "recommendation_type": cd["recommendation_type"],
        "visibility": cd["visibility"],
        "required_plan_code": cd.get("required_plan_code") or "",
        "change_reason": (cd.get("change_reason") or "").strip(),
        "legs": legs_payload,
    }


def _attach_drf_validation_errors(form: RecommendationAuthoringForm, detail) -> None:
    if isinstance(detail, dict):
        for field, msgs in detail.items():
            text = "; ".join(str(m) for m in (msgs if isinstance(msgs, list) else [msgs]))
            if field in form.fields:
                form.add_error(field, text)
            else:
                form.add_error(None, f"{field}: {text}" if field != "non_field_errors" else text)
    elif isinstance(detail, list):
        for msg in detail:
            form.add_error(None, str(msg))
    else:
        form.add_error(None, str(detail))


def _emit_authoring_error_message(request, form: RecommendationAuthoringForm, leg_formset) -> None:
    """Ensure server-side validation failures always surface a top-level error banner."""
    error_snippets: list[str] = []
    for err in form.non_field_errors():
        error_snippets.append(str(err))
    for field_name, errs in form.errors.items():
        if field_name == "__all__":
            continue
        label = form.fields[field_name].label if field_name in form.fields else field_name
        for err in errs:
            error_snippets.append(f"{label}: {err}")
    for err in leg_formset.non_form_errors():
        error_snippets.append(str(err))
    for idx, leg_form in enumerate(leg_formset.forms, start=1):
        for err in leg_form.non_field_errors():
            error_snippets.append(f"Leg #{idx}: {err}")
        for field_name, errs in leg_form.errors.items():
            if field_name == "__all__":
                continue
            label = leg_form.fields[field_name].label if field_name in leg_form.fields else field_name
            for err in errs:
                error_snippets.append(f"Leg #{idx} {label}: {err}")

    if error_snippets:
        preview = " | ".join(error_snippets[:3])
        if len(error_snippets) > 3:
            preview += f" (+{len(error_snippets) - 3} more)"
        messages.error(request, f"Could not save recommendation: {preview}")
    else:
        messages.error(
            request,
            "Could not save recommendation. Please verify all required fields and legs.",
        )


# ==============================================================================
# Public Research Analyst Directory & Profile Views
# ==============================================================================


class PublicPlatformAnalystDirectoryView(View):
    """Public platform directory (`/analysts/`) listing active Research Analysts across active orgs."""

    template_name = "organization/analysts/platform_directory.html"

    def get(self, request):
        qs = (
            OrganizationMembership.objects.select_related("user", "role", "organization")
            .filter(
                is_active=True,
                organization__is_active=True,
                role__role_name=Role.RoleName.RESEARCH_ANALYST,
                user__is_active=True,
                user__is_verified=True,
            )
            .order_by("organization__name", "user__first_name", "user__last_name", "id")
        )
        org_slug = (request.GET.get("organization") or "").strip()
        q = (request.GET.get("q") or "").strip()
        if org_slug:
            qs = qs.filter(organization__slug=org_slug)
        if q:
            qs = qs.filter(
                Q(user__first_name__icontains=q)
                | Q(user__last_name__icontains=q)
                | Q(organization__name__icontains=q)
            )

        page_obj, query_string = paginate_queryset(request, qs, per_page=18)
        analyst_cards = _build_public_analyst_cards(page_obj.object_list, request)
        orgs = Organization.objects.filter(
            is_active=True,
            memberships__is_active=True,
            memberships__role__role_name=Role.RoleName.RESEARCH_ANALYST,
        ).distinct().order_by("name")

        return render(
            request,
            self.template_name,
            {
                "page_title": "Research Analysts Directory",
                "search_query": q,
                "selected_org": org_slug,
                "organizations": orgs,
                "analyst_cards": analyst_cards,
                "page_obj": page_obj,
                "query_string": query_string,
            },
        )


class OrganizationAnalystDirectoryView(OrganizationPortalMixin, View):
    """Public organization-scoped Research Analyst directory (`/o/<slug>/analysts/`)."""

    require_auth = False
    template_name = "organization/analysts/directory.html"

    def get(self, request, organization_slug: str):
        qs = (
            OrganizationMembership.objects.select_related("user", "role", "organization")
            .filter(
                organization=self.organization,
                is_active=True,
                role__role_name=Role.RoleName.RESEARCH_ANALYST,
                user__is_active=True,
                user__is_verified=True,
            )
            .order_by("user__first_name", "user__last_name", "id")
        )
        q = (request.GET.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q))

        page_obj, query_string = paginate_queryset(request, qs, per_page=18)
        analyst_cards = _build_public_analyst_cards(
            page_obj.object_list, request, organization=self.organization
        )
        workspace_url = reverse(
            "org_portal:researcher_workspace",
            kwargs={"organization_slug": self.organization.slug},
        )
        login_url = reverse(
            "org_portal:login",
            kwargs={"organization_slug": self.organization.slug},
        )
        nav_ctx = _optional_portal_nav_context(request, self.organization)
        return render(
            request,
            self.template_name,
            {
                "organization": self.organization,
                "page_title": f"Research Analysts — {self.organization.name}",
                "search_query": q,
                "analyst_cards": analyst_cards,
                "page_obj": page_obj,
                "query_string": query_string,
                "analyst_login_url": f"{login_url}?{urlencode({'next': workspace_url})}",
                "workspace_url": workspace_url,
                "viewer_is_org_analyst": bool(nav_ctx.get("is_research_analyst")),
                **nav_ctx,
            },
        )


class OrganizationAnalystProfileView(OrganizationPortalMixin, View):
    """Public profile & entry page for a specific Research Analyst (`/o/<slug>/analysts/<analyst_slug>/`)."""

    require_auth = False
    template_name = "organization/analysts/profile.html"

    def get(self, request, organization_slug: str, analyst_slug: str):
        analyst_membership = resolve_analyst_by_identifier(self.organization, analyst_slug)
        if analyst_membership is None:
            raise Http404("Research Analyst not found.")

        published_recs = (
            Recommendation.objects.filter(
                organization=self.organization,
                created_by=analyst_membership.user,
                status__in=PUBLIC_VISIBLE_REC_STATUSES,
            )
            .select_related("exchange")
            .annotate(leg_count=Count("legs"))
            .order_by("-published_at", "-created_at")
        )
        published_articles = ResearchArticle.objects.filter(
            organization=self.organization,
            author=analyst_membership.user,
            status=ResearchArticle.Status.PUBLISHED,
        ).order_by("-published_at", "-created_at")

        canonical_slug = get_analyst_public_identifier(analyst_membership)
        profile_path = reverse(
            "org_portal:analyst_profile",
            kwargs={
                "organization_slug": self.organization.slug,
                "analyst_slug": canonical_slug,
            },
        )
        dashboard_path = reverse(
            "org_portal:dashboard",
            kwargs={"organization_slug": self.organization.slug},
        )
        login_path = reverse(
            "org_portal:login",
            kwargs={"organization_slug": self.organization.slug},
        )
        nav_ctx = _optional_portal_nav_context(request, self.organization)
        viewer_is_org_analyst = bool(nav_ctx.get("is_research_analyst"))
        viewer_is_org_member = bool(nav_ctx)

        category_labels = dict(Recommendation.Category.choices)
        spec_list: list[str] = []
        for cat in published_recs.order_by().values_list("category", flat=True).distinct():
            lbl = category_labels.get(cat, cat)
            if lbl and lbl not in spec_list:
                spec_list.append(lbl)

        public_multi_leg_count = published_recs.filter(leg_count__gt=1).count()

        return render(
            request,
            self.template_name,
            {
                "organization": self.organization,
                "page_title": f"{_public_analyst_display_name(analyst_membership)} — {self.organization.name}",
                "analyst_name": _public_analyst_display_name(analyst_membership),
                "analyst_designation": analyst_membership.role.get_role_name_display() or "Research Analyst",
                "analyst_specialization": ", ".join(spec_list) if spec_list else "General Research",
                "analyst_joined_at": analyst_membership.created_at,
                "analyst_slug": canonical_slug,
                "shareable_profile_url": f"{build_portal_base_url(request)}{profile_path}",
                "published_recs": published_recs[:20],
                "published_rec_count": published_recs.count(),
                "multi_leg_count": public_multi_leg_count,
                "published_articles": published_articles[:10],
                "published_article_count": published_articles.count(),
                "viewer_is_org_analyst": viewer_is_org_analyst,
                "viewer_is_org_member": viewer_is_org_member,
                "researcher_dashboard_url": dashboard_path,
                "login_dashboard_url": f"{login_path}?{urlencode({'next': dashboard_path})}",
                **nav_ctx,
            },
        )


# ==============================================================================
# Researcher Workspace & Authoring Views
# ==============================================================================


class _ResearcherWorkspaceBaseView(OrganizationPortalMixin, View):
    require_auth = True
    allowed_org_roles = (
        Role.RoleName.RESEARCH_ANALYST,
        Role.RoleName.ORG_ADMIN,
        Role.RoleName.ADMIN,
    )

    def _is_approver(self) -> bool:
        return bool(self.is_org_admin)

    def _scoped_recommendations_qs(self, *, org_wide_for_approver: bool = False):
        qs = (
            Recommendation.objects.filter(organization=self.organization)
            .select_related("exchange", "created_by")
            .prefetch_related("legs__instrument__exchange")
            .annotate(leg_count=Count("legs"))
            .order_by("-updated_at", "-created_at")
        )
        if org_wide_for_approver and self._is_approver():
            return qs
        return qs.filter(created_by=self.request.user)

    def _get_rec_or_forbidden(self, rec_id: int) -> Recommendation | None:
        rec = get_object_or_404(
            Recommendation.objects.select_related("exchange", "created_by").prefetch_related(
                "legs__instrument__exchange", "history__changed_by"
            ),
            id=rec_id,
            organization=self.organization,
        )
        if not self._is_approver() and rec.created_by_id != self.request.user.id:
            return None
        return rec

    def _forbidden_response(self, detail: str):
        return HttpResponseForbidden(
            render(
                self.request,
                "authentication/organization_access_denied.html",
                {"organization": self.organization, "detail": detail},
            ).content
        )


def _render_recommendation_list_or_workspace(
    view: _ResearcherWorkspaceBaseView,
    request,
    *,
    org_wide_for_approver: bool,
    active_nav: str,
    template_name: str,
    page_title: str,
):
    base_qs = view._scoped_recommendations_qs(org_wide_for_approver=org_wide_for_approver)
    raw_counts = dict(
        base_qs.values_list("status").annotate(total=Count("id"))
    )
    status_counts = {
        "ALL": sum(raw_counts.values()),
        "DRAFT": raw_counts.get(Recommendation.Status.DRAFT, 0),
        "REVIEW": raw_counts.get(Recommendation.Status.REVIEW, 0),
        "PUBLISHED": raw_counts.get(Recommendation.Status.PUBLISHED, 0),
        "ACTIVE": raw_counts.get(Recommendation.Status.ACTIVE, 0),
        "PAUSED": raw_counts.get(Recommendation.Status.PAUSED, 0),
        "CLOSED": raw_counts.get(Recommendation.Status.CLOSED, 0),
        "CANCELLED": raw_counts.get(Recommendation.Status.CANCELLED, 0),
    }

    qs = base_qs
    q = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip().upper()
    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(recommendation_code__icontains=q)
            | Q(underlying_symbol__icontains=q)
        )
    if status_filter:
        qs = qs.filter(status=status_filter)

    pending_review_org_count = 0
    if view._is_approver():
        pending_review_org_count = Recommendation.objects.filter(
            organization=view.organization,
            status=Recommendation.Status.REVIEW,
        ).count()

    page_obj, query_string = paginate_queryset(request, qs, per_page=15)
    analyst_recent_logs = []
    if active_nav == "org_workspace":
        logs_qs = (
            AdminAuditLog.objects.filter(
                organization=view.organization,
                actor=request.user,
            )
            .select_related("actor", "organization")
            .order_by("-created_at")[:8]
        )
        analyst_recent_logs = [format_org_activity_log(log) for log in logs_qs]

    return render(
        request,
        template_name,
        {
            **view.get_context_data(),
            "active_nav": active_nav,
            "page_title": page_title,
            "search_query": q,
            "status_filter": status_filter,
            "status_choices": Recommendation.Status.choices,
            "status_counts": status_counts,
            "pending_review_org_count": pending_review_org_count,
            "editable_statuses": set(EDITABLE_REC_STATUSES),
            "author_editable_statuses": {Recommendation.Status.DRAFT},
            "page_obj": page_obj,
            "query_string": query_string,
            "analyst_recent_logs": analyst_recent_logs,
        },
    )


def _apply_add_leg_post(request, organization: Organization):
    post_data = request.POST.copy()
    max_legs = max(1, min(rec_services._get_max_legs(organization=organization), 50))
    bounded_max_forms = min(max_legs + 10, 60)
    try:
        total = int(post_data.get("legs-TOTAL_FORMS", 1))
    except (TypeError, ValueError):
        total = 0
    if total < 0:
        total = 0
    if total > bounded_max_forms:
        total = bounded_max_forms

    post_data["legs-TOTAL_FORMS"] = str(total)
    if not str(post_data.get("legs-INITIAL_FORMS", "")).isdigit():
        post_data["legs-INITIAL_FORMS"] = "0"

    active_count = 0
    for idx in range(total):
        del_val = str(post_data.get(f"legs-{idx}-DELETE", "")).strip().lower()
        if del_val not in ("on", "true", "1"):
            active_count += 1

    if active_count < max_legs and total < bounded_max_forms:
        post_data["legs-TOTAL_FORMS"] = str(total + 1)
        post_data[f"legs-{total}-leg_number"] = str(active_count + 1)
        post_data[f"legs-{total}-transaction_type"] = "BUY"
        post_data[f"legs-{total}-product_type"] = "MIS"
        is_equity = str(post_data.get("category") or "").strip().upper() == "EQUITY"
        post_data[f"legs-{total}-quantity_type"] = "UNITS" if is_equity else "LOTS"
        post_data[f"legs-{total}-recommended_quantity"] = "1"
    else:
        messages.warning(request, f"Maximum {max_legs} legs allowed.")
    return post_data


class ResearcherWorkspaceView(_ResearcherWorkspaceBaseView):
    """Dedicated Researcher Workspace (`/o/<slug>/workspace/`) scoped to logged-in user's strategies."""

    allowed_org_roles = (Role.RoleName.RESEARCH_ANALYST,)
    required_permissions = (
        "recommendations.add_recommendation",
        "recommendations.change_recommendation",
    )
    template_name = "organization/recommendations/workspace.html"

    def get(self, request, organization_slug: str):
        return _render_recommendation_list_or_workspace(
            self,
            request,
            org_wide_for_approver=False,
            active_nav="org_workspace",
            template_name=self.template_name,
            page_title=f"My Researcher Workspace — {self.organization.name}",
        )


class OrganizationRecommendationListView(_ResearcherWorkspaceBaseView):
    """
    Upgraded `/o/<slug>/recommendations/` view:
      - Research Analysts see strictly their own recommendations (including drafts/review).
      - Org Admins / Super Admins see all organization recommendations (including review queue).
    """

    required_permissions = (
        "recommendations.view_recommendation",
        "recommendations.add_recommendation",
        "recommendations.change_recommendation",
    )
    template_name = "organization/recommendations/list.html"

    def get(self, request, organization_slug: str):
        return _render_recommendation_list_or_workspace(
            self,
            request,
            org_wide_for_approver=True,
            active_nav="org_recommendations",
            template_name=self.template_name,
            page_title=f"Recommendations — {self.organization.name}",
        )


class OrganizationRecommendationCreateView(_ResearcherWorkspaceBaseView):
    """Author a new single-leg or multi-leg recommendation with auto-generated Suggestion ID."""

    allowed_org_roles = (Role.RoleName.RESEARCH_ANALYST,)
    required_permissions = ("recommendations.add_recommendation",)
    template_name = "organization/recommendations/form.html"

    def _render_form(self, request, form, leg_formset):
        has_active_instruments = (
            leg_formset.empty_form.fields["instrument"].queryset.exists()
        )
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_recommendations",
                "page_title": f"New Recommendation — {self.organization.name}",
                "mode": "create",
                "form": form,
                "auto_publish": SystemSetting.auto_publish_enabled(self.organization),
                "leg_formset": leg_formset,
                "has_active_instruments": has_active_instruments,
                "leg_instrument_meta": _build_leg_instrument_meta(leg_formset),
            },
        )

    def get(self, request, organization_slug: str):
        form = RecommendationAuthoringForm(organization=self.organization, is_edit=False)
        leg_formset = RecommendationLegFormSet(
            organization=self.organization,
            prefix="legs",
            initial=[{"leg_number": 1}],
        )
        return self._render_form(request, form, leg_formset)

    def post(self, request, organization_slug: str):
        # Progressive-enhancement no-JS fallback: "+ Add Leg" re-renders form with 1 more blank row
        if "add_leg" in request.POST:
            post_data = _apply_add_leg_post(request, self.organization)
            form = RecommendationAuthoringForm(
                post_data, request.FILES, organization=self.organization, is_edit=False
            )
            leg_formset = RecommendationLegFormSet(
                post_data,
                organization=self.organization,
                category=post_data.get("category"),
                prefix="legs",
            )
            form.errors.clear()
            for lf in leg_formset.forms:
                lf.errors.clear()
            return self._render_form(request, form, leg_formset)

        post_data = request.POST.copy()
        investor_defined = (post_data.get("investor_defined_quantity") == "1" and
                            post_data.get("recommendation_type") == Recommendation.RecommendationType.LIVE)
        if investor_defined:
            try:
                total_forms = min(60, max(0, int(post_data.get("legs-TOTAL_FORMS", 0))))
            except (TypeError, ValueError):
                total_forms = 0
            active = [i for i in range(total_forms) if post_data.get(f"legs-{i}-instrument") and not post_data.get(f"legs-{i}-DELETE")]
            for i in active:
                key = f"legs-{i}-recommended_quantity"
                if len(active) == 1:
                    post_data[key] = "1"
                    post_data[f"legs-{i}-quantity_type"] = "UNITS" if post_data.get("category") == "EQUITY" else "LOTS"
                elif not post_data.get(key):
                    post_data[key] = "1"
        form = RecommendationAuthoringForm(
            post_data, request.FILES, organization=self.organization, is_edit=False
        )
        leg_formset = RecommendationLegFormSet(
            post_data,
            organization=self.organization,
            category=post_data.get("category"),
            prefix="legs",
        )

        if form.is_valid() and leg_formset.is_valid() and validate_leg_instruments_for_category(form.cleaned_data["category"], leg_formset, form.cleaned_data["exchange"]):
            payload = _form_payload_to_serializer_dict(form, leg_formset)
            payload["status"] = Recommendation.Status.DRAFT
            serializer = AdminRecommendationWriteSerializer(data=payload)
            try:
                serializer.is_valid(raise_exception=True)
                s_data = dict(serializer.validated_data)
                # Existing/generated recommendations remain fixed; a new LIVE RA form is investor-sized.
                s_data["investor_defined_quantity"] = investor_defined
                legs_data = s_data.pop("legs", [])
                s_data.pop("change_reason", None)
                submit_action = (request.POST.get("submit_action") or "draft").strip().lower()
                with transaction.atomic():
                    rec = rec_services.create_recommendation(
                        created_by=request.user,
                        validated_data=s_data,
                        legs_data=legs_data,
                        organization=self.organization,
                    )
                    if form.cleaned_data.get("analysis_report"):
                        rec.analysis_report = form.cleaned_data["analysis_report"]
                        rec.save(update_fields=["analysis_report"])
                    if submit_action in ("review", "publish"):
                        rec = _portal_transition(
                            publish_requested=submit_action == "publish",
                            recommendation=rec,
                            target_status=Recommendation.Status.REVIEW,
                            actor=request.user,
                            reason="Submitted for review upon creation",
                        )
            except DRFValidationError as exc:
                _attach_drf_validation_errors(form, exc.detail)
            except WiseInvestorError as exc:
                form.add_error(None, exc.message)
            else:
                log_admin_action(
                    actor=request.user,
                    organization=self.organization,
                    action="ORG_PORTAL_RECOMMENDATION_CREATED",
                    entity_type="Recommendation",
                    entity_id=str(rec.id),
                    after_data=rec_services.serialize_recommendation_snapshot(rec),
                    ip_address=get_client_ip(request),
                )
                messages.success(
                    request,
                    f"Created recommendation {rec.recommendation_code} ({rec.get_status_display()}).",
                )
                return redirect(
                    "org_portal:researcher_workspace",
                    organization_slug=self.organization.slug,
                )

        _emit_authoring_error_message(request, form, leg_formset)
        return self._render_form(request, form, leg_formset)


class OrganizationRecommendationDetailView(_ResearcherWorkspaceBaseView):
    """Detailed strategy view with legs, workflow transitions, and history preview."""

    required_permissions = (
        "recommendations.view_recommendation",
        "recommendations.add_recommendation",
        "recommendations.change_recommendation",
    )
    template_name = "organization/recommendations/detail.html"

    def get(self, request, organization_slug: str, rec_id: int):
        rec = self._get_rec_or_forbidden(rec_id)
        if rec is None:
            return self._forbidden_response(
                "You do not have permission to view another analyst's recommendation."
            )

        is_approver = self._is_approver()
        can_transition = user_has_any_perm(
            request.user,
            ("recommendations.change_recommendation",),
            membership=self.membership,
        )
        can_edit_rec = can_transition and (
            (
                rec.status == Recommendation.Status.DRAFT
                and (is_approver or rec.created_by_id == request.user.id)
            )
            or (is_approver and rec.status in EDITABLE_REC_STATUSES)
        )
        transition_actions = (
            _allowed_portal_transitions(rec, is_approver=is_approver)
            if can_transition
            else []
        )
        recent_history = rec.history.select_related("changed_by")[:5]

        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_workspace",
                "page_title": f"{rec.recommendation_code} — {rec.title}",
                "rec": rec,
                "legs": rec.legs.select_related("instrument__exchange").order_by("leg_number"),
                "can_edit_rec": can_edit_rec,
                "transition_actions": transition_actions,
                "recent_history": recent_history,
            },
        )


class OrganizationRecommendationEditView(_ResearcherWorkspaceBaseView):
    """Edit an existing owned draft or admin-adjustable recommendation strategy and legs."""

    required_permissions = ("recommendations.change_recommendation",)
    template_name = "organization/recommendations/form.html"

    def _editable_check(self, rec: Recommendation):
        if rec.status in (
            Recommendation.Status.CLOSED,
            Recommendation.Status.CANCELLED,
        ):
            messages.error(self.request, "Closed or cancelled recommendations cannot be edited.")
            return False
        if rec.status == Recommendation.Status.REVIEW and not self._is_approver():
            messages.error(
                self.request,
                "Recommendations in Review cannot be edited directly. Withdraw to Draft first.",
            )
            return False
        if not self._is_approver() and rec.status != Recommendation.Status.DRAFT:
            messages.error(
                self.request,
                "Only Draft recommendations can be edited by Research Analysts. Published, active, or paused strategies require admin modification.",
            )
            return False
        return True

    def get(self, request, organization_slug: str, rec_id: int):
        rec = self._get_rec_or_forbidden(rec_id)
        if rec is None:
            return self._forbidden_response(
                "You cannot edit another analyst's recommendation."
            )
        if not self._editable_check(rec):
            return redirect(
                "org_portal:recommendation_detail",
                organization_slug=self.organization.slug,
                rec_id=rec.id,
            )

        form = RecommendationAuthoringForm(
            organization=self.organization,
            is_edit=True,
            initial={
                "title": rec.title,
                "description": rec.description,
                "strategy_type": rec.strategy_type,
                "category": rec.category,
                "underlying_symbol": rec.underlying_symbol,
                "exchange": rec.exchange_id,
                "expiry_date": rec.expiry_date,
                "entry_start": rec.entry_start,
                "entry_end": rec.entry_end,
                "target_value": rec.target_value,
                "stop_loss_value": rec.stop_loss_value,
                "risk_level": rec.risk_level,
                "estimated_capital": rec.estimated_capital,
                "capital_source": rec.capital_source,
                "validity": rec.validity,
                "recommendation_type": rec.recommendation_type,
                "visibility": rec.visibility,
                "required_plan_code": rec.required_plan_code,
            },
        )
        leg_initial = [
            {
                "leg_number": leg.leg_number,
                "instrument": leg.instrument_id,
                "transaction_type": leg.transaction_type,
                "product_type": leg.product_type,
                "quantity_type": (
                    RecommendationLeg.QuantityType.UNITS
                    if rec.category == Recommendation.Category.EQUITY
                    else leg.quantity_type
                ),
                "recommended_quantity": leg.recommended_quantity,
                "entry_price_min": leg.entry_price_min,
                "entry_price_max": leg.entry_price_max,
                "target_price": leg.target_price,
                "stop_loss_price": leg.stop_loss_price,
                "notes": leg.notes,
            }
            for leg in rec.legs.order_by("leg_number")
        ] or [{"leg_number": 1}]
        leg_formset = RecommendationLegFormSet(
            organization=self.organization,
            category=rec.category,
            prefix="legs",
            initial=leg_initial,
        )
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_workspace",
                "page_title": f"Edit {rec.recommendation_code}",
                "mode": "edit",
                "rec": rec,
                "form": form,
                "auto_publish": SystemSetting.auto_publish_enabled(self.organization),
                "leg_formset": leg_formset,
                "has_active_instruments": leg_formset.empty_form.fields["instrument"].queryset.exists(),
                "leg_instrument_meta": _build_leg_instrument_meta(leg_formset),
            },
        )

    def post(self, request, organization_slug: str, rec_id: int):
        rec = self._get_rec_or_forbidden(rec_id)
        if rec is None:
            return self._forbidden_response(
                "You cannot edit another analyst's recommendation."
            )
        if not self._editable_check(rec):
            if not self._is_approver() and rec.status in (
                Recommendation.Status.PUBLISHED,
                Recommendation.Status.ACTIVE,
                Recommendation.Status.PAUSED,
            ):
                return self._forbidden_response(
                    "Published, active, or paused recommendations cannot be modified by a Research Analyst."
                )
            return redirect(
                "org_portal:recommendation_detail",
                organization_slug=self.organization.slug,
                rec_id=rec.id,
            )

        if "add_leg" in request.POST:
            post_data = _apply_add_leg_post(request, self.organization)
            form = RecommendationAuthoringForm(
                post_data, request.FILES, organization=self.organization, is_edit=True
            )
            leg_formset = RecommendationLegFormSet(
                post_data,
                organization=self.organization,
                category=post_data.get("category"),
                prefix="legs",
            )
            form.errors.clear()
            for lf in leg_formset.forms:
                lf.errors.clear()
            return render(
                request,
                self.template_name,
                {
                    **self.get_context_data(),
                    "active_nav": "org_workspace",
                    "page_title": f"Edit {rec.recommendation_code}",
                    "mode": "edit",
                    "rec": rec,
                    "form": form,
                    "auto_publish": SystemSetting.auto_publish_enabled(self.organization),
                    "leg_formset": leg_formset,
                    "has_active_instruments": leg_formset.empty_form.fields["instrument"].queryset.exists(),
                    "leg_instrument_meta": _build_leg_instrument_meta(leg_formset),
                },
            )

        post_data = request.POST.copy()
        if rec.investor_defined_quantity:
            try:
                total_forms = min(60, max(0, int(post_data.get("legs-TOTAL_FORMS", 0))))
            except (TypeError, ValueError):
                total_forms = 0
            active = [i for i in range(total_forms) if post_data.get(f"legs-{i}-instrument") and not post_data.get(f"legs-{i}-DELETE")]
            for i in active:
                key = f"legs-{i}-recommended_quantity"
                if len(active) == 1:
                    post_data[key] = "1"
                    post_data[f"legs-{i}-quantity_type"] = "UNITS" if post_data.get("category") == "EQUITY" else "LOTS"
                elif not post_data.get(key):
                    post_data[key] = "1"
        form = RecommendationAuthoringForm(
            post_data, request.FILES, organization=self.organization, is_edit=True
        )
        leg_formset = RecommendationLegFormSet(
            post_data,
            organization=self.organization,
            category=post_data.get("category"),
            prefix="legs",
        )

        if form.is_valid() and leg_formset.is_valid() and validate_leg_instruments_for_category(form.cleaned_data["category"], leg_formset, form.cleaned_data["exchange"]):
            payload = _form_payload_to_serializer_dict(form, leg_formset)
            payload["status"] = rec.status
            serializer = AdminRecommendationWriteSerializer(rec, data=payload, partial=True)
            before = rec_services.serialize_recommendation_snapshot(rec)
            try:
                serializer.is_valid(raise_exception=True)
                s_data = dict(serializer.validated_data)
                legs_data = s_data.pop("legs", None)
                reason = s_data.pop("change_reason", "")
                submit_action = (request.POST.get("submit_action") or "save").strip().lower()
                with transaction.atomic():
                    rec = rec_services.update_recommendation(
                        recommendation=rec,
                        updated_by=request.user,
                        validated_data=s_data,
                        legs_data=legs_data,
                        change_reason=reason,
                    )
                    if form.cleaned_data.get("analysis_report"):
                        rec.analysis_report = form.cleaned_data["analysis_report"]
                        rec.save(update_fields=["analysis_report"])
                    if (
                        submit_action in ("review", "publish")
                        and rec.status == Recommendation.Status.DRAFT
                    ):
                        rec = _portal_transition(
                            publish_requested=submit_action == "publish",
                            recommendation=rec,
                            target_status=Recommendation.Status.REVIEW,
                            actor=request.user,
                            reason=reason or "Submitted for review",
                        )
            except DRFValidationError as exc:
                _attach_drf_validation_errors(form, exc.detail)
            except WiseInvestorError as exc:
                form.add_error(None, exc.message)
            else:
                log_admin_action(
                    actor=request.user,
                    organization=self.organization,
                    action="ORG_PORTAL_RECOMMENDATION_UPDATED",
                    entity_type="Recommendation",
                    entity_id=str(rec.id),
                    before_data=before,
                    after_data=rec_services.serialize_recommendation_snapshot(rec),
                    ip_address=get_client_ip(request),
                )
                messages.success(
                    request,
                    f"Updated {rec.recommendation_code} (v{rec.version}, {rec.get_status_display()}).",
                )
                return redirect(
                    "org_portal:recommendation_detail",
                    organization_slug=self.organization.slug,
                    rec_id=rec.id,
                )

        _emit_authoring_error_message(request, form, leg_formset)
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_workspace",
                "page_title": f"Edit {rec.recommendation_code}",
                "mode": "edit",
                "rec": rec,
                "form": form,
                "auto_publish": SystemSetting.auto_publish_enabled(self.organization),
                "leg_formset": leg_formset,
                "has_active_instruments": leg_formset.empty_form.fields["instrument"].queryset.exists(),
                "leg_instrument_meta": _build_leg_instrument_meta(leg_formset),
            },
        )


class OrganizationRecommendationTransitionView(_ResearcherWorkspaceBaseView):
    """Transition recommendation status enforcing role approval rules."""

    required_permissions = ("recommendations.change_recommendation",)

    def post(self, request, organization_slug: str, rec_id: int):
        rec = self._get_rec_or_forbidden(rec_id)
        if rec is None:
            return self._forbidden_response(
                "You cannot change the status of another analyst's recommendation."
            )

        t_form = RecommendationTransitionForm(request.POST)
        if not t_form.is_valid():
            messages.error(request, "Invalid status transition request.")
            return redirect(
                "org_portal:recommendation_detail",
                organization_slug=self.organization.slug,
                rec_id=rec.id,
            )

        target_status = t_form.cleaned_data["target_status"]
        reason = t_form.cleaned_data.get("reason") or ""
        is_approver = self._is_approver()

        if (
            target_status == Recommendation.Status.PUBLISHED
            and not is_approver
        ):
            return self._forbidden_response(
                "Direct publishing requires Organization Admin approval. Submit your draft for review instead."
            )

        if not _is_transition_permitted_for_actor(
            rec.status, target_status, is_approver=is_approver
        ):
            messages.error(
                request,
                f"Transition from {rec.status} to {target_status} is not permitted.",
            )
            return redirect(
                "org_portal:recommendation_detail",
                organization_slug=self.organization.slug,
                rec_id=rec.id,
            )

        before = rec_services.serialize_recommendation_snapshot(rec)
        try:
            rec = _portal_transition(
                publish_requested=request.POST.get("auto_publish") == "1",
                recommendation=rec,
                target_status=target_status,
                actor=request.user,
                reason=reason,
            )
        except WiseInvestorError as exc:
            messages.error(request, exc.message)
        else:
            log_admin_action(
                actor=request.user,
                organization=self.organization,
                action=f"ORG_PORTAL_RECOMMENDATION_STATUS_{rec.status}",
                entity_type="Recommendation",
                entity_id=str(rec.id),
                before_data=before,
                after_data=rec_services.serialize_recommendation_snapshot(rec),
                ip_address=get_client_ip(request),
            )
            messages.success(
                request,
                f"{rec.recommendation_code} transitioned to {rec.get_status_display()} (v{rec.version}).",
            )

        return redirect(
            "org_portal:recommendation_detail",
            organization_slug=self.organization.slug,
            rec_id=rec.id,
        )


class OrganizationRecommendationHistoryView(_ResearcherWorkspaceBaseView):
    """Display immutable `RecommendationHistory` version audit trail."""

    required_permissions = (
        "recommendations.view_recommendation",
        "recommendations.add_recommendation",
        "recommendations.change_recommendation",
    )
    template_name = "organization/recommendations/history.html"

    def get(self, request, organization_slug: str, rec_id: int):
        rec = self._get_rec_or_forbidden(rec_id)
        if rec is None:
            return self._forbidden_response(
                "You do not have permission to inspect history for another analyst's recommendation."
            )

        history_entries = rec.history.select_related("changed_by").order_by(
            "-version_number", "-changed_at"
        )
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_recommendations",
                "page_title": f"Version History — {rec.recommendation_code}",
                "rec": rec,
                "history_entries": history_entries,
            },
        )


class OrganizationRecommendationDeleteView(_ResearcherWorkspaceBaseView):
    """Delete a cancelled (or draft) recommendation without execution records."""

    required_permissions = (
        "recommendations.change_recommendation",
        "recommendations.delete_recommendation",
    )

    def post(self, request, organization_slug: str, rec_id: int):
        rec = self._get_rec_or_forbidden(rec_id)
        if rec is None:
            return self._forbidden_response(
                "You do not have permission to delete this recommendation."
            )

        if rec.status not in (
            Recommendation.Status.CANCELLED,
            Recommendation.Status.DRAFT,
        ):
            messages.error(
                request,
                f"Only Cancelled or Draft recommendations can be deleted (current status: {rec.status}).",
            )
            return redirect(
                "org_portal:recommendation_detail",
                organization_slug=self.organization.slug,
                rec_id=rec.id,
            )

        if rec.executions.exists():
            messages.error(
                request,
                "Cannot delete this recommendation because execution records are linked to it.",
            )
            return redirect(
                "org_portal:recommendation_detail",
                organization_slug=self.organization.slug,
                rec_id=rec.id,
            )

        code = rec.recommendation_code
        with transaction.atomic():
            log_admin_action(
                actor=request.user,
                organization=self.organization,
                action="ORG_PORTAL_RECOMMENDATION_DELETED",
                entity_type="Recommendation",
                entity_id=rec.id,
                before_data={"recommendation_code": code, "status": rec.status},
                ip_address=get_client_ip(request),
            )
            rec.delete()

        messages.success(request, f"Recommendation {code} deleted.")
        next_target = request.POST.get("next") or ""
        if next_target == "dashboard":
            return redirect(
                "org_portal:dashboard", organization_slug=self.organization.slug
            )
        return redirect(
            "org_portal:recommendation_list", organization_slug=self.organization.slug
        )
