from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.information.models import InformationFAQ
from apps.information.queries import (
    public_announcements,
    public_faqs,
    public_information_pages,
    public_risk_disclosures,
)
from apps.information.serializers import (
    InformationFAQSerializer,
    InformationPageSerializer,
    InformationPageSummarySerializer,
    PublicAnnouncementSerializer,
    PublicRiskDisclosureSerializer,
)
from common.pagination import StandardPageNumberPagination
from common.utilities import success_response


class InformationPageListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Public Information"], summary="List published information pages")
    def get(self, request):
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(public_information_pages(), request, view=self)
        return paginator.get_paginated_response(
            InformationPageSummarySerializer(page, many=True).data
        )


class InformationPageDetailView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Public Information"], summary="Read a published information page")
    def get(self, request, slug: str):
        page = public_information_pages().filter(slug=slug).first()
        if page is None:
            raise NotFound("Information page not found.")
        return success_response(data=InformationPageSerializer(page).data)


class InformationFAQListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Public Information"], summary="List published FAQs")
    def get(self, request):
        faqs = public_faqs()
        category = (request.query_params.get("category") or "").strip()
        if category:
            faqs = faqs.filter(category__iexact=category)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(faqs, request, view=self)
        return paginator.get_paginated_response(
            InformationFAQSerializer(page, many=True).data
        )


class PublicAnnouncementListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Public Information"], summary="List current public announcements")
    def get(self, request):
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(public_announcements(), request, view=self)
        return paginator.get_paginated_response(
            PublicAnnouncementSerializer(page, many=True).data
        )


class PublicRiskDisclosureListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Public Information"], summary="List active global risk disclosures")
    def get(self, request):
        disclosures = public_risk_disclosures()
        return success_response(
            data=PublicRiskDisclosureSerializer(disclosures, many=True).data
        )
