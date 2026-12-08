from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views import View

from apps.information.queries import (
    public_announcements,
    public_faqs,
    public_information_pages,
    public_risk_disclosures,
)

INFORMATION_PAGE_CATALOG = (
    ("about-us", "About Us"),
    ("how-it-works", "How It Works"),
    ("contact-us", "Contact Us"),
    ("terms-and-conditions", "Terms & Conditions"),
    ("privacy-policy", "Privacy Policy"),
    ("disclaimer", "Disclaimer"),
    ("refund-cancellation-policy", "Refund & Cancellation Policy"),
    ("grievance-redressal", "Grievance Redressal"),
    ("help-support", "Help & Support"),
    ("subscription-information", "Subscription Information"),
    ("broker-connection-guide", "Broker Connection Guide"),
)
_INFORMATION_PAGE_TITLES = dict(INFORMATION_PAGE_CATALOG)


class InformationIndexView(View):
    def get(self, request):
        pages = list(public_information_pages())
        pages_by_slug = {page.slug: page for page in pages}
        catalog_slugs = {slug for slug, _ in INFORMATION_PAGE_CATALOG}
        return render(
            request,
            "information/index.html",
            {
                "page_title": "Information",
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
        page = public_information_pages().filter(slug=slug).first()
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
                },
                status=404,
            )
        return render(
            request,
            "information/page_detail.html",
            {
                "page_title": page.title,
                "meta_description": page.summary,
                "page": page,
            },
        )


class InformationFAQView(View):
    def get(self, request):
        faqs = public_faqs()
        category = (request.GET.get("category") or "").strip()
        if category:
            faqs = faqs.filter(category__iexact=category)
        page_obj = Paginator(faqs, 30).get_page(request.GET.get("page"))
        return render(
            request,
            "information/faq_list.html",
            {
                "page_title": "FAQs",
                "page_obj": page_obj,
                "selected_category": category,
            },
        )


class PublicAnnouncementListView(View):
    def get(self, request):
        page_obj = Paginator(public_announcements(), 20).get_page(
            request.GET.get("page")
        )
        return render(
            request,
            "information/announcement_list.html",
            {"page_title": "Announcements", "page_obj": page_obj},
        )


class PublicAnnouncementDetailView(View):
    def get(self, request, announcement_id: int):
        announcement = get_object_or_404(
            public_announcements(),
            pk=announcement_id,
        )
        return render(
            request,
            "information/announcement_detail.html",
            {
                "page_title": announcement.title,
                "announcement": announcement,
            },
        )


class PublicRiskDisclosureView(View):
    def get(self, request):
        return render(
            request,
            "information/risk_disclosure.html",
            {
                "page_title": "Risk Disclosure",
                "disclosures": public_risk_disclosures(),
                "today": timezone.localdate(),
            },
        )
