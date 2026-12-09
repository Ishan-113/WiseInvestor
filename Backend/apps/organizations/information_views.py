"""Tenant-safe information management views for the Organization Portal."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View

from apps.audit.models import AdminAuditLog
from apps.audit.services import log_admin_action
from apps.configuration.models import RiskDisclosure
from apps.information.forms import (
    InformationFAQForm,
    InformationPageForm,
    PublicAnnouncementForm,
    RiskDisclosureForm,
)
from apps.information.models import (
    InformationFAQ,
    InformationPage,
    PublicationStatus,
    PublicAnnouncement,
)
from apps.organizations.portal_utils import (
    OrganizationPortalMixin,
    paginate_queryset,
    user_has_any_perm,
)
from common.utilities import get_client_ip

# Exact 11 entries and order required on the Organization Portal Information page.
ORG_PORTAL_INFORMATION_PAGE_CATALOG = (
    ("about-us", "About Us"),
    ("how-it-works", "How It Works"),
    ("contact-us", "Contact Us"),
    ("terms-and-conditions", "Terms & Conditions"),
    ("refund-cancellation-policy", "Refund & Cancellation Policy"),
    ("privacy-policy", "Privacy Policy"),
    ("disclaimer", "Disclaimer"),
    ("grievance-redressal", "Grievance Redressal"),
    ("help-support", "Help & Support"),
    ("subscription-information", "Subscription Information"),
    ("broker-connection-guide", "Broker Connection Guide"),
)
INFORMATION_PAGE_TITLES = dict(ORG_PORTAL_INFORMATION_PAGE_CATALOG)

PAGE_VIEW_PERMISSIONS = (
    "information.view_informationpage",
    "information.add_informationpage",
    "information.change_informationpage",
)
PAGE_MANAGE_PERMISSIONS = (
    "information.add_informationpage",
    "information.change_informationpage",
)

FAQ_VIEW_PERMISSIONS = (
    "information.view_informationfaq",
    "information.add_informationfaq",
    "information.change_informationfaq",
)
FAQ_MANAGE_PERMISSIONS = (
    "information.add_informationfaq",
    "information.change_informationfaq",
)

ANNOUNCEMENT_VIEW_PERMISSIONS = (
    "information.view_publicannouncement",
    "information.add_publicannouncement",
    "information.change_publicannouncement",
)
ANNOUNCEMENT_MANAGE_PERMISSIONS = (
    "information.add_publicannouncement",
    "information.change_publicannouncement",
)

RISK_VIEW_PERMISSIONS = (
    "configuration.view_riskdisclosure",
    "configuration.add_riskdisclosure",
    "configuration.change_riskdisclosure",
)
RISK_MANAGE_PERMISSIONS = (
    "configuration.add_riskdisclosure",
    "configuration.change_riskdisclosure",
)


def _validation_message(exc: ValidationError) -> str:
    messages_list = getattr(exc, "messages", None) or [str(exc)]
    return " ".join(str(message) for message in messages_list)


def _deny_permission(request, organization, detail: str):
    return render(
        request,
        "authentication/organization_access_denied.html",
        {
            "organization": organization,
            "detail": detail,
        },
        status=403,
    )


def _log_information_action(
    request,
    organization,
    action: str,
    entity_type: str,
    entity_id,
    *,
    after_data: dict | None = None,
):
    log_admin_action(
        actor=request.user,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        organization=organization,
        after_data=after_data,
        ip_address=get_client_ip(request),
    )


def _latest_page(organization, slug: str):
    return (
        InformationPage.objects.filter(organization=organization, slug=slug)
        .order_by("-version")
        .first()
    )


def _is_risk_disclosure_immutable(organization, disclosure: RiskDisclosure) -> bool:
    if disclosure.is_active or disclosure.acceptances.exists():
        return True
    logs = AdminAuditLog.objects.filter(
        organization=organization,
        entity_type="RiskDisclosure",
        entity_id=str(disclosure.pk),
    ).only("after_data")
    return any(
        isinstance(log.after_data, dict) and bool(log.after_data.get("is_active"))
        for log in logs
    )


class OrganizationInformationIndexView(OrganizationPortalMixin, View):
    """Central, tenant-scoped Information management page with all 14 entries."""

    require_auth = True
    required_permissions = (
        *PAGE_VIEW_PERMISSIONS,
        *FAQ_VIEW_PERMISSIONS,
        *ANNOUNCEMENT_VIEW_PERMISSIONS,
        *RISK_VIEW_PERMISSIONS,
    )
    template_name = "organization/information/index.html"

    def get(self, request, organization_slug: str):
        can_access_pages = user_has_any_perm(
            request.user, PAGE_VIEW_PERMISSIONS, membership=self.membership
        )
        can_manage_pages = user_has_any_perm(
            request.user, PAGE_MANAGE_PERMISSIONS, membership=self.membership
        )
        can_access_faqs = user_has_any_perm(
            request.user, FAQ_VIEW_PERMISSIONS, membership=self.membership
        )
        can_manage_faqs = user_has_any_perm(
            request.user, FAQ_MANAGE_PERMISSIONS, membership=self.membership
        )
        can_access_announcements = user_has_any_perm(
            request.user, ANNOUNCEMENT_VIEW_PERMISSIONS, membership=self.membership
        )
        can_manage_announcements = user_has_any_perm(
            request.user, ANNOUNCEMENT_MANAGE_PERMISSIONS, membership=self.membership
        )
        can_access_risk_disclosures = user_has_any_perm(
            request.user, RISK_VIEW_PERMISSIONS, membership=self.membership
        )
        can_manage_risk_disclosures = user_has_any_perm(
            request.user, RISK_MANAGE_PERMISSIONS, membership=self.membership
        )

        pages = list(
            InformationPage.objects.filter(organization=self.organization).order_by(
                "slug", "-version"
            )
        )
        latest_by_slug = {}
        current_by_slug = {}
        for page in pages:
            latest_by_slug.setdefault(page.slug, page)
            if page.status == PublicationStatus.PUBLISHED and page.is_current:
                current_by_slug.setdefault(page.slug, page)

        page_entries = []
        for slug, title in ORG_PORTAL_INFORMATION_PAGE_CATALOG:
            latest = latest_by_slug.get(slug)
            current = current_by_slug.get(slug)
            if latest is None:
                status_label = "Not created"
                status_tone = "neutral"
            elif latest.status == PublicationStatus.DRAFT:
                status_label = "Draft"
                status_tone = "warning"
            elif latest.status == PublicationStatus.PUBLISHED:
                status_label = "Published"
                status_tone = "success"
            else:
                status_label = "Archived"
                status_tone = "neutral"

            can_open_page = can_access_pages and (
                latest is not None
                or user_has_any_perm(
                    request.user,
                    ("information.add_informationpage",),
                    membership=self.membership,
                )
            )
            page_entries.append(
                {
                    "slug": slug,
                    "title": title,
                    "status_label": status_label,
                    "status_tone": status_tone,
                    "latest_version": latest.version if latest else None,
                    "current_version": current.version if current else None,
                    "updated_at": latest.updated_at if latest else None,
                    "can_open": can_open_page,
                    "can_manage": can_manage_pages,
                    "editor_url": reverse(
                        "org_portal:information_page",
                        kwargs={
                            "organization_slug": self.organization.slug,
                            "slug": slug,
                        },
                    ),
                }
            )

        now = timezone.now()
        faq_qs = InformationFAQ.objects.filter(organization=self.organization)
        announcement_qs = PublicAnnouncement.objects.filter(
            organization=self.organization
        )
        risk_qs = RiskDisclosure.objects.filter(organization=self.organization)
        resource_entries = [
            {
                "key": "faqs",
                "label": "FAQs",
                "total": faq_qs.count(),
                "published": faq_qs.filter(
                    status=PublicationStatus.PUBLISHED, published_at__lte=now
                ).count(),
                "can_access": can_access_faqs,
                "can_manage": can_manage_faqs,
                "url": reverse(
                    "org_portal:information_faq_list",
                    kwargs={"organization_slug": self.organization.slug},
                ),
            },
            {
                "key": "announcements",
                "label": "Announcements",
                "total": announcement_qs.count(),
                "published": announcement_qs.filter(
                    status=PublicationStatus.PUBLISHED, published_at__lte=now
                ).count(),
                "can_access": can_access_announcements,
                "can_manage": can_manage_announcements,
                "url": reverse(
                    "org_portal:information_announcement_list",
                    kwargs={"organization_slug": self.organization.slug},
                ),
            },
            {
                "key": "risk-disclosure",
                "label": "Risk Disclosure",
                "total": risk_qs.count(),
                "published": risk_qs.filter(
                    is_active=True, effective_from__lte=timezone.localdate()
                ).count(),
                "can_access": can_access_risk_disclosures,
                "can_manage": can_manage_risk_disclosures,
                "url": reverse(
                    "org_portal:information_risk_disclosure_list",
                    kwargs={"organization_slug": self.organization.slug},
                ),
            },
        ]

        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_information",
                "page_title": f"Information - {self.organization.name}",
                "page_entries": page_entries,
                "resource_entries": resource_entries,
                "can_access_pages": can_access_pages,
                "can_manage_pages": can_manage_pages,
                "public_hub_url": (
                    reverse("information_web:index")
                    + f"?organization_slug={self.organization.slug}"
                ),
            },
        )


class OrganizationInformationPageView(OrganizationPortalMixin, View):
    """Create/edit the draft version of one catalog information page."""

    require_auth = True
    required_permissions = PAGE_VIEW_PERMISSIONS
    template_name = "organization/information/page_form.html"

    def _catalog_title(self, slug: str) -> str:
        title = INFORMATION_PAGE_TITLES.get(slug)
        if title is None:
            raise Http404("Unknown information page.")
        return title

    def _render(self, request, slug: str, form):
        latest = _latest_page(self.organization, slug)
        current = (
            InformationPage.objects.filter(
                organization=self.organization,
                slug=slug,
                status=PublicationStatus.PUBLISHED,
                is_current=True,
            )
            .order_by("-version")
            .first()
        )
        draft = (
            latest
            if latest is not None and latest.status == PublicationStatus.DRAFT
            else None
        )
        versions = InformationPage.objects.filter(
            organization=self.organization, slug=slug
        ).order_by("-version")

        if latest is None:
            can_save_page = user_has_any_perm(
                request.user,
                ("information.add_informationpage",),
                membership=self.membership,
            )
        elif latest.status == PublicationStatus.DRAFT:
            can_save_page = user_has_any_perm(
                request.user,
                ("information.change_informationpage",),
                membership=self.membership,
            )
        else:
            can_save_page = user_has_any_perm(
                request.user,
                PAGE_MANAGE_PERMISSIONS,
                membership=self.membership,
            )

        can_change_page = user_has_any_perm(
            request.user,
            ("information.change_informationpage",),
            membership=self.membership,
        )

        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_information",
                "page_title": f"{INFORMATION_PAGE_TITLES[slug]} - {self.organization.name}",
                "entry_slug": slug,
                "entry_title": INFORMATION_PAGE_TITLES[slug],
                "form": form,
                "latest": latest,
                "draft": draft,
                "current": current,
                "versions": versions,
                "can_save_page": can_save_page,
                "can_change_page": can_change_page,
                "public_url": (
                    reverse("information_web:page", kwargs={"slug": slug})
                    + f"?organization_slug={self.organization.slug}"
                ),
            },
        )

    def get(self, request, organization_slug: str, slug: str):
        self._catalog_title(slug)
        latest = _latest_page(self.organization, slug)
        instance = latest or InformationPage(
            organization=self.organization,
            slug=slug,
            version=1,
            title=INFORMATION_PAGE_TITLES[slug],
        )
        return self._render(request, slug, InformationPageForm(instance=instance))

    def post(self, request, organization_slug: str, slug: str):
        title = self._catalog_title(slug)
        latest = _latest_page(self.organization, slug)
        user = request.user

        if latest is None:
            if not user_has_any_perm(
                user, ("information.add_informationpage",), membership=self.membership
            ):
                return _deny_permission(
                    request,
                    self.organization,
                    "You do not have permission to create information pages.",
                )
            target = InformationPage(
                organization=self.organization,
                slug=slug,
                version=1,
                title=title,
                created_by=user,
                updated_by=user,
            )
            form = InformationPageForm(request.POST, instance=target)
            if form.is_valid():
                page = form.save(commit=False)
                page.organization = self.organization
                page.slug = slug
                page.created_by = user
                page.updated_by = user
                page.save()
                _log_information_action(
                    request,
                    self.organization,
                    "ORG_INFORMATION_PAGE_SAVED",
                    "InformationPage",
                    page.id,
                    after_data={"slug": slug, "version": page.version, "title": page.title},
                )
                messages.success(request, f"Created draft v{page.version} for {title}.")
                return redirect(
                    "org_portal:information_page",
                    organization_slug=self.organization.slug,
                    slug=slug,
                )
            return self._render(request, slug, form)

        if latest.status == PublicationStatus.DRAFT:
            if not user_has_any_perm(
                user, ("information.change_informationpage",), membership=self.membership
            ):
                return _deny_permission(
                    request,
                    self.organization,
                    "You do not have permission to update information pages.",
                )
            form = InformationPageForm(request.POST, instance=latest)
            if form.is_valid():
                page = form.save(commit=False)
                page.organization = self.organization
                page.slug = slug
                page.updated_by = user
                page.save()
                _log_information_action(
                    request,
                    self.organization,
                    "ORG_INFORMATION_PAGE_SAVED",
                    "InformationPage",
                    page.id,
                    after_data={"slug": slug, "version": page.version, "title": page.title},
                )
                messages.success(request, f"Saved draft v{page.version} for {title}.")
                return redirect(
                    "org_portal:information_page",
                    organization_slug=self.organization.slug,
                    slug=slug,
                )
            return self._render(request, slug, form)

        if not user_has_any_perm(
            user, PAGE_MANAGE_PERMISSIONS, membership=self.membership
        ):
            return _deny_permission(
                request,
                self.organization,
                "You do not have permission to create a new draft version.",
            )

        # Published/archived versions are immutable. Validate submitted fields
        # against a temporary next-version instance, then reuse the model's
        # existing create_next_draft_version() workflow.
        target = InformationPage(
            organization=self.organization,
            slug=slug,
            version=latest.version + 1,
            title=latest.title,
            summary=latest.summary,
            content_blocks=latest.content_blocks,
            status=PublicationStatus.DRAFT,
            effective_from=latest.effective_from,
            display_order=latest.display_order,
            created_by=user,
            updated_by=user,
        )
        form = InformationPageForm(request.POST, instance=target)
        if form.is_valid():
            draft = latest.create_next_draft_version(actor=user)
            for field in (
                "title",
                "summary",
                "content_blocks",
                "effective_from",
                "display_order",
            ):
                setattr(draft, field, form.cleaned_data[field])
            draft.updated_by = user
            draft.save()
            _log_information_action(
                request,
                self.organization,
                "ORG_INFORMATION_PAGE_VERSION_CREATED",
                "InformationPage",
                draft.id,
                after_data={"slug": slug, "version": draft.version, "title": draft.title},
            )
            messages.success(request, f"Created draft v{draft.version} for {title}.")
            return redirect(
                "org_portal:information_page",
                organization_slug=self.organization.slug,
                slug=slug,
            )
        return self._render(request, slug, form)


class OrganizationInformationPageActionView(OrganizationPortalMixin, View):
    """Publish or archive an information page using the existing model rules."""

    require_auth = True
    required_permissions = ("information.change_informationpage",)

    def post(self, request, organization_slug: str, slug: str, action: str):
        title = INFORMATION_PAGE_TITLES.get(slug)
        if title is None:
            raise Http404("Unknown information page.")
        if action not in {"publish", "archive"}:
            raise Http404("Unknown information action.")

        try:
            if action == "publish":
                draft = (
                    InformationPage.objects.filter(
                        organization=self.organization,
                        slug=slug,
                        status=PublicationStatus.DRAFT,
                    )
                    .order_by("-version")
                    .first()
                )
                if draft is None:
                    raise ValidationError(
                        "Save a draft version before publishing this page."
                    )
                draft.publish_as_current(actor=request.user)
                entity_id = draft.id
                audit_action = "ORG_INFORMATION_PAGE_PUBLISHED"
                after_data = {"slug": slug, "version": draft.version, "status": draft.status}
                success_msg = f"Published v{draft.version} of {title}."
            else:
                current = InformationPage.objects.filter(
                    organization=self.organization,
                    slug=slug,
                    status=PublicationStatus.PUBLISHED,
                    is_current=True,
                ).first()
                if current is None:
                    raise ValidationError(
                        "This page does not have a published version to archive."
                    )
                current.archive(actor=request.user)
                entity_id = current.id
                audit_action = "ORG_INFORMATION_PAGE_ARCHIVED"
                after_data = {"slug": slug, "version": current.version, "status": current.status}
                success_msg = f"Archived v{current.version} of {title}."
        except ValidationError as exc:
            messages.error(request, _validation_message(exc))
        else:
            _log_information_action(
                request,
                self.organization,
                audit_action,
                "InformationPage",
                entity_id,
                after_data=after_data,
            )
            messages.success(request, success_msg)
        return redirect(
            "org_portal:information_page",
            organization_slug=self.organization.slug,
            slug=slug,
        )


class OrganizationInformationFAQListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = FAQ_VIEW_PERMISSIONS
    template_name = "organization/information/faqs.html"

    def _render(self, request, form=None):
        qs = InformationFAQ.objects.filter(
            organization=self.organization
        ).order_by("category", "display_order", "id")
        page_obj, query_string = paginate_queryset(request, qs, per_page=20)
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_information",
                "page_title": f"FAQs - {self.organization.name}",
                "form": form or InformationFAQForm(),
                "page_obj": page_obj,
                "query_string": query_string,
                "can_add_faq": user_has_any_perm(
                    request.user,
                    ("information.add_informationfaq",),
                    membership=self.membership,
                ),
                "can_change_faq": user_has_any_perm(
                    request.user,
                    ("information.change_informationfaq",),
                    membership=self.membership,
                ),
                "public_url": (
                    reverse("information_web:faqs")
                    + f"?organization_slug={self.organization.slug}"
                ),
            },
        )

    def get(self, request, organization_slug: str):
        return self._render(request)

    def post(self, request, organization_slug: str):
        if not user_has_any_perm(
            request.user,
            ("information.add_informationfaq",),
            membership=self.membership,
        ):
            return _deny_permission(
                request,
                self.organization,
                "You do not have permission to create FAQs.",
            )
        form = InformationFAQForm(request.POST)
        if form.is_valid():
            faq = form.save(commit=False)
            faq.organization = self.organization
            faq.created_by = request.user
            faq.updated_by = request.user
            faq.save()
            _log_information_action(
                request,
                self.organization,
                "ORG_INFORMATION_FAQ_SAVED",
                "InformationFAQ",
                faq.id,
                after_data={"question": faq.question, "status": faq.status},
            )
            messages.success(request, "Saved FAQ draft.")
            return redirect(
                "org_portal:information_faq_list",
                organization_slug=self.organization.slug,
            )
        return self._render(request, form=form)


class OrganizationInformationFAQEditView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = FAQ_VIEW_PERMISSIONS
    template_name = "organization/information/faq_form.html"

    def _get_faq(self, item_id: int):
        return get_object_or_404(
            InformationFAQ, pk=item_id, organization=self.organization
        )

    def _render(self, request, faq, form):
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_information",
                "page_title": f"Edit FAQ - {self.organization.name}",
                "faq": faq,
                "form": form,
                "can_change_faq": user_has_any_perm(
                    request.user,
                    ("information.change_informationfaq",),
                    membership=self.membership,
                ),
            },
        )

    def get(self, request, organization_slug: str, item_id: int):
        faq = self._get_faq(item_id)
        return self._render(request, faq, InformationFAQForm(instance=faq))

    def post(self, request, organization_slug: str, item_id: int):
        if not user_has_any_perm(
            request.user,
            ("information.change_informationfaq",),
            membership=self.membership,
        ):
            return _deny_permission(
                request,
                self.organization,
                "You do not have permission to update FAQs.",
            )
        faq = self._get_faq(item_id)
        form = InformationFAQForm(request.POST, instance=faq)
        if form.is_valid():
            faq = form.save(commit=False)
            faq.organization = self.organization
            faq.updated_by = request.user
            faq.save()
            _log_information_action(
                request,
                self.organization,
                "ORG_INFORMATION_FAQ_SAVED",
                "InformationFAQ",
                faq.id,
                after_data={"question": faq.question, "status": faq.status},
            )
            messages.success(request, "Updated FAQ.")
            return redirect(
                "org_portal:information_faq_list",
                organization_slug=self.organization.slug,
            )
        return self._render(request, faq, form)


class OrganizationInformationFAQActionView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("information.change_informationfaq",)

    def post(self, request, organization_slug: str, item_id: int, action: str):
        faq = get_object_or_404(
            InformationFAQ, pk=item_id, organization=self.organization
        )
        if action not in {"publish", "archive"}:
            raise Http404("Unknown FAQ action.")
        try:
            if action == "publish":
                faq.publish(actor=request.user)
                audit_action = "ORG_INFORMATION_FAQ_PUBLISHED"
                success_msg = "Published FAQ."
            else:
                faq.archive(actor=request.user)
                audit_action = "ORG_INFORMATION_FAQ_ARCHIVED"
                success_msg = "Archived FAQ."
        except ValidationError as exc:
            messages.error(request, _validation_message(exc))
        else:
            _log_information_action(
                request,
                self.organization,
                audit_action,
                "InformationFAQ",
                faq.id,
                after_data={"question": faq.question, "status": faq.status},
            )
            messages.success(request, success_msg)
        return redirect(
            "org_portal:information_faq_list",
            organization_slug=self.organization.slug,
        )


class OrganizationInformationAnnouncementListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ANNOUNCEMENT_VIEW_PERMISSIONS
    template_name = "organization/information/announcements.html"

    def _render(self, request, form=None):
        qs = PublicAnnouncement.objects.filter(
            organization=self.organization
        ).order_by("display_order", "-published_at", "id")
        page_obj, query_string = paginate_queryset(request, qs, per_page=20)
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_information",
                "page_title": f"Announcements - {self.organization.name}",
                "form": form or PublicAnnouncementForm(),
                "page_obj": page_obj,
                "query_string": query_string,
                "can_add_announcement": user_has_any_perm(
                    request.user,
                    ("information.add_publicannouncement",),
                    membership=self.membership,
                ),
                "can_change_announcement": user_has_any_perm(
                    request.user,
                    ("information.change_publicannouncement",),
                    membership=self.membership,
                ),
                "public_url": (
                    reverse("information_web:announcements")
                    + f"?organization_slug={self.organization.slug}"
                ),
            },
        )

    def get(self, request, organization_slug: str):
        return self._render(request)

    def post(self, request, organization_slug: str):
        if not user_has_any_perm(
            request.user,
            ("information.add_publicannouncement",),
            membership=self.membership,
        ):
            return _deny_permission(
                request,
                self.organization,
                "You do not have permission to create announcements.",
            )
        form = PublicAnnouncementForm(request.POST)
        if form.is_valid():
            announcement = form.save(commit=False)
            announcement.organization = self.organization
            announcement.created_by = request.user
            announcement.updated_by = request.user
            announcement.save()
            _log_information_action(
                request,
                self.organization,
                "ORG_INFORMATION_ANNOUNCEMENT_SAVED",
                "PublicAnnouncement",
                announcement.id,
                after_data={"title": announcement.title, "status": announcement.status},
            )
            messages.success(request, "Saved announcement draft.")
            return redirect(
                "org_portal:information_announcement_list",
                organization_slug=self.organization.slug,
            )
        return self._render(request, form=form)


class OrganizationInformationAnnouncementEditView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ANNOUNCEMENT_VIEW_PERMISSIONS
    template_name = "organization/information/announcement_form.html"

    def _get_announcement(self, item_id: int):
        return get_object_or_404(
            PublicAnnouncement, pk=item_id, organization=self.organization
        )

    def _render(self, request, announcement, form):
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_information",
                "page_title": f"Edit Announcement - {self.organization.name}",
                "announcement": announcement,
                "form": form,
                "can_change_announcement": user_has_any_perm(
                    request.user,
                    ("information.change_publicannouncement",),
                    membership=self.membership,
                ),
            },
        )

    def get(self, request, organization_slug: str, item_id: int):
        announcement = self._get_announcement(item_id)
        return self._render(
            request, announcement, PublicAnnouncementForm(instance=announcement)
        )

    def post(self, request, organization_slug: str, item_id: int):
        if not user_has_any_perm(
            request.user,
            ("information.change_publicannouncement",),
            membership=self.membership,
        ):
            return _deny_permission(
                request,
                self.organization,
                "You do not have permission to update announcements.",
            )
        announcement = self._get_announcement(item_id)
        form = PublicAnnouncementForm(request.POST, instance=announcement)
        if form.is_valid():
            announcement = form.save(commit=False)
            announcement.organization = self.organization
            announcement.updated_by = request.user
            announcement.save()
            _log_information_action(
                request,
                self.organization,
                "ORG_INFORMATION_ANNOUNCEMENT_SAVED",
                "PublicAnnouncement",
                announcement.id,
                after_data={"title": announcement.title, "status": announcement.status},
            )
            messages.success(request, "Updated announcement.")
            return redirect(
                "org_portal:information_announcement_list",
                organization_slug=self.organization.slug,
            )
        return self._render(request, announcement, form)


class OrganizationInformationAnnouncementActionView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("information.change_publicannouncement",)

    def post(self, request, organization_slug: str, item_id: int, action: str):
        announcement = get_object_or_404(
            PublicAnnouncement, pk=item_id, organization=self.organization
        )
        if action not in {"publish", "archive"}:
            raise Http404("Unknown announcement action.")
        try:
            if action == "publish":
                announcement.publish(actor=request.user)
                audit_action = "ORG_INFORMATION_ANNOUNCEMENT_PUBLISHED"
                success_msg = "Published announcement."
            else:
                announcement.archive(actor=request.user)
                audit_action = "ORG_INFORMATION_ANNOUNCEMENT_ARCHIVED"
                success_msg = "Archived announcement."
        except ValidationError as exc:
            messages.error(request, _validation_message(exc))
        else:
            _log_information_action(
                request,
                self.organization,
                audit_action,
                "PublicAnnouncement",
                announcement.id,
                after_data={"title": announcement.title, "status": announcement.status},
            )
            messages.success(request, success_msg)
        return redirect(
            "org_portal:information_announcement_list",
            organization_slug=self.organization.slug,
        )


class OrganizationInformationRiskDisclosureListView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = RISK_VIEW_PERMISSIONS
    template_name = "organization/information/risk_disclosures.html"

    def _render(self, request, form=None):
        disclosures = list(
            RiskDisclosure.objects.filter(organization=self.organization)
            .prefetch_related("acceptances")
            .order_by("-effective_from", "-id")
        )
        rows = [
            {
                "disclosure": disclosure,
                "is_immutable": _is_risk_disclosure_immutable(
                    self.organization, disclosure
                ),
            }
            for disclosure in disclosures
        ]
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_information",
                "page_title": f"Risk Disclosure - {self.organization.name}",
                "form": form or RiskDisclosureForm(organization=self.organization),
                "disclosure_rows": rows,
                "can_add_risk": user_has_any_perm(
                    request.user,
                    ("configuration.add_riskdisclosure",),
                    membership=self.membership,
                ),
                "can_change_risk": user_has_any_perm(
                    request.user,
                    ("configuration.change_riskdisclosure",),
                    membership=self.membership,
                ),
                "public_url": (
                    reverse("information_web:risk-disclosure")
                    + f"?organization_slug={self.organization.slug}"
                ),
            },
        )

    def get(self, request, organization_slug: str):
        return self._render(request)

    def post(self, request, organization_slug: str):
        if not user_has_any_perm(
            request.user,
            ("configuration.add_riskdisclosure",),
            membership=self.membership,
        ):
            return _deny_permission(
                request,
                self.organization,
                "You do not have permission to create risk disclosures.",
            )
        form = RiskDisclosureForm(request.POST, organization=self.organization)
        if form.is_valid():
            disclosure = form.save(commit=False)
            disclosure.organization = self.organization
            disclosure.save()
            _log_information_action(
                request,
                self.organization,
                "ORG_INFORMATION_RISK_DISCLOSURE_SAVED",
                "RiskDisclosure",
                disclosure.id,
                after_data={
                    "version": disclosure.version,
                    "title": disclosure.title,
                    "is_active": disclosure.is_active,
                },
            )
            if disclosure.is_active:
                messages.success(
                    request,
                    f"Saved and activated risk disclosure v{disclosure.version}.",
                )
            else:
                messages.success(
                    request,
                    f"Saved draft risk disclosure v{disclosure.version}.",
                )
            return redirect(
                "org_portal:information_risk_disclosure_list",
                organization_slug=self.organization.slug,
            )
        return self._render(request, form=form)


class OrganizationInformationRiskDisclosureEditView(OrganizationPortalMixin, View):
    """Edit an unapproved/draft RiskDisclosure while keeping approved records immutable."""

    require_auth = True
    required_permissions = RISK_VIEW_PERMISSIONS
    template_name = "organization/information/risk_disclosure_form.html"

    def _get_disclosure(self, item_id: int) -> RiskDisclosure:
        return get_object_or_404(
            RiskDisclosure, pk=item_id, organization=self.organization
        )

    def _render(self, request, disclosure: RiskDisclosure, form, is_immutable: bool):
        return render(
            request,
            self.template_name,
            {
                **self.get_context_data(),
                "active_nav": "org_information",
                "page_title": f"Risk Disclosure v{disclosure.version} - {self.organization.name}",
                "disclosure": disclosure,
                "form": form,
                "is_immutable": is_immutable,
                "can_change_risk": user_has_any_perm(
                    request.user,
                    ("configuration.change_riskdisclosure",),
                    membership=self.membership,
                ),
            },
        )

    def get(self, request, organization_slug: str, item_id: int):
        disclosure = self._get_disclosure(item_id)
        is_immutable = _is_risk_disclosure_immutable(self.organization, disclosure)
        form = RiskDisclosureForm(instance=disclosure, organization=self.organization)
        return self._render(request, disclosure, form, is_immutable)

    def post(self, request, organization_slug: str, item_id: int):
        if not user_has_any_perm(
            request.user,
            ("configuration.change_riskdisclosure",),
            membership=self.membership,
        ):
            return _deny_permission(
                request,
                self.organization,
                "You do not have permission to update risk disclosures.",
            )
        disclosure = self._get_disclosure(item_id)
        if _is_risk_disclosure_immutable(self.organization, disclosure):
            messages.error(
                request,
                "Approved or accepted risk disclosure versions are immutable. Create a new version instead.",
            )
            return redirect(
                "org_portal:information_risk_disclosure_edit",
                organization_slug=self.organization.slug,
                item_id=disclosure.id,
            )

        form = RiskDisclosureForm(
            request.POST, instance=disclosure, organization=self.organization
        )
        if form.is_valid():
            updated = form.save(commit=False)
            updated.organization = self.organization
            updated.save()
            _log_information_action(
                request,
                self.organization,
                "ORG_INFORMATION_RISK_DISCLOSURE_SAVED",
                "RiskDisclosure",
                updated.id,
                after_data={
                    "version": updated.version,
                    "title": updated.title,
                    "is_active": updated.is_active,
                },
            )
            if updated.is_active:
                messages.success(
                    request,
                    f"Updated and activated risk disclosure v{updated.version}.",
                )
            else:
                messages.success(
                    request,
                    f"Updated draft risk disclosure v{updated.version}.",
                )
            return redirect(
                "org_portal:information_risk_disclosure_list",
                organization_slug=self.organization.slug,
            )
        return self._render(request, disclosure, form, False)


class OrganizationInformationRiskDisclosureToggleView(OrganizationPortalMixin, View):
    require_auth = True
    required_permissions = ("configuration.change_riskdisclosure",)

    def post(self, request, organization_slug: str, item_id: int):
        disclosure = get_object_or_404(
            RiskDisclosure, pk=item_id, organization=self.organization
        )
        target_active = not disclosure.is_active
        if target_active:
            missing = []
            if not (disclosure.content or "").strip():
                missing.append("Disclosure content is required before activating.")
            if not (disclosure.title or "").strip():
                missing.append("A disclosure title is required before activating.")
            if not (disclosure.document_reference or "").strip():
                missing.append("A document reference is required before activating.")
            if not (disclosure.version or "").strip():
                missing.append("A version is required before activating.")
            if missing:
                messages.error(request, " ".join(missing))
                return redirect(
                    "org_portal:information_risk_disclosure_list",
                    organization_slug=self.organization.slug,
                )

        disclosure.is_active = target_active
        disclosure.save(update_fields=["is_active"])
        _log_information_action(
            request,
            self.organization,
            "ORG_INFORMATION_RISK_DISCLOSURE_TOGGLED",
            "RiskDisclosure",
            disclosure.id,
            after_data={"version": disclosure.version, "is_active": disclosure.is_active},
        )
        if disclosure.is_active:
            messages.success(
                request, f"Activated risk disclosure v{disclosure.version}."
            )
        else:
            messages.success(
                request, f"Deactivated risk disclosure v{disclosure.version}."
            )
        return redirect(
            "org_portal:information_risk_disclosure_list",
            organization_slug=self.organization.slug,
        )
