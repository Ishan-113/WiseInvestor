from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views import View

from apps.information.queries import (
    public_announcements,
    public_faqs,
    public_information_pages,
    public_risk_disclosures,
    resolve_public_organization,
)
from common.exceptions import WiseInvestorError

INFORMATION_PAGE_CATALOG = (
    ("about-us", "About Us"),
    ("how-it-works", "How It Works"),
    ("contact-us", "Contact Us"),
    ("terms-and-conditions", "Terms & Conditions"),
    ("privacy-policy", "Privacy Policy"),
    ("cookie-policy", "Cookie & Browser Storage Policy"),
    ("investor-charter", "Investor Charter"),
    ("disclaimer", "Disclaimer"),
    ("refund-cancellation-policy", "Refund & Cancellation Policy"),
    ("grievance-redressal", "Grievance Redressal"),
    ("help-support", "Help & Support"),
    ("subscription-information", "Subscription Information"),
    ("broker-connection-guide", "Broker Connection Guide"),
)
_INFORMATION_PAGE_TITLES = dict(INFORMATION_PAGE_CATALOG)


def _resolve_web_org(request):
    return resolve_public_organization(request, required=False)


def _org_template_context(organization) -> dict:
    return {
        "selected_organization": organization,
        "org_query": (
            f"?organization_slug={organization.slug}"
            if organization is not None
            else ""
        ),
    }


def _render_unavailable_org(request, exc: WiseInvestorError):
    return render(
        request,
        "information/unavailable.html",
        {
            "page_title": "Organization unavailable",
            "unavailable_title": "Organization unavailable",
            "is_known_page": False,
            "error_message": exc.message,
            "selected_organization": None,
            "org_query": "",
        },
        status=exc.status_code,
    )


class InformationIndexView(View):
    def get(self, request):
        try:
            organization = _resolve_web_org(request)
        except WiseInvestorError as exc:
            return _render_unavailable_org(request, exc)

        pages = list(public_information_pages(organization=organization))
        pages_by_slug = {page.slug: page for page in pages}
        catalog_slugs = {slug for slug, _ in INFORMATION_PAGE_CATALOG}
        return render(
            request,
            "information/index.html",
            {
                "page_title": "Information",
                **_org_template_context(organization),
                "catalog_pages": [
                    {
                        "slug": slug,
                        "title": pages_by_slug[slug].title
                        if slug in pages_by_slug
                        else title,
                        "summary": pages_by_slug[slug].summary
                        if slug in pages_by_slug
                        else "",
                        "is_published": slug in pages_by_slug,
                    }
                    for slug, title in INFORMATION_PAGE_CATALOG
                ],
                "other_pages": [
                    page for page in pages if page.slug not in catalog_slugs
                ],
            },
        )


class InformationPageView(View):
    def get(self, request, slug: str):
        try:
            organization = _resolve_web_org(request)
        except WiseInvestorError as exc:
            return _render_unavailable_org(request, exc)

        page = (
            public_information_pages(organization=organization)
            .filter(slug=slug)
            .first()
        )
        if page is None:
            title = _INFORMATION_PAGE_TITLES.get(
                slug,
                "Information page not found",
            )
            return render(
                request,
                "information/unavailable.html",
                {
                    "page_title": title,
                    "unavailable_title": title,
                    "is_known_page": slug in _INFORMATION_PAGE_TITLES,
                    **_org_template_context(organization),
                },
                status=404,
            )
        return render(
            request,
            "information/page_detail.html",
            {
                "page_title": page.title,
                "meta_description": page.summary,
                **_org_template_context(organization),
                "page": page,
            },
        )


class InformationFAQView(View):
    def get(self, request):
        try:
            organization = _resolve_web_org(request)
        except WiseInvestorError as exc:
            return _render_unavailable_org(request, exc)

        faqs = public_faqs(organization=organization)
        category = (request.GET.get("category") or "").strip()
        if category:
            faqs = faqs.filter(category__iexact=category)
        page_obj = Paginator(faqs, 30).get_page(request.GET.get("page"))
        return render(
            request,
            "information/faq_list.html",
            {
                "page_title": "FAQs",
                **_org_template_context(organization),
                "page_obj": page_obj,
                "selected_category": category,
            },
        )


class PublicAnnouncementListView(View):
    def get(self, request):
        try:
            organization = _resolve_web_org(request)
        except WiseInvestorError as exc:
            return _render_unavailable_org(request, exc)

        page_obj = Paginator(
            public_announcements(organization=organization), 20
        ).get_page(request.GET.get("page"))
        return render(
            request,
            "information/announcement_list.html",
            {
                "page_title": "Announcements",
                **_org_template_context(organization),
                "page_obj": page_obj,
            },
        )


class PublicAnnouncementDetailView(View):
    def get(self, request, announcement_id: int):
        try:
            organization = _resolve_web_org(request)
        except WiseInvestorError as exc:
            return _render_unavailable_org(request, exc)

        announcement = get_object_or_404(
            public_announcements(organization=organization),
            pk=announcement_id,
        )
        return render(
            request,
            "information/announcement_detail.html",
            {
                "page_title": announcement.title,
                **_org_template_context(organization),
                "announcement": announcement,
            },
        )


class PublicRiskDisclosureView(View):
    def get(self, request):
        try:
            organization = _resolve_web_org(request)
        except WiseInvestorError as exc:
            return _render_unavailable_org(request, exc)

        return render(
            request,
            "information/risk_disclosure.html",
            {
                "page_title": "Risk Disclosure",
                **_org_template_context(organization),
                "disclosures": public_risk_disclosures(organization=organization),
                "today": timezone.localdate(),
            },
        )
