from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from apps.information.queries import (
    public_announcements,
    public_faqs,
    public_information_pages,
    public_risk_disclosures,
    resolve_public_organization,
)
from apps.information.serializers import (
    InformationFAQSerializer,
    InformationPageSerializer,
    InformationPageSummarySerializer,
    PublicAnnouncementSerializer,
    PublicRiskDisclosureSerializer,
)
from common import api_schema as schema
from common.pagination import StandardPageNumberPagination
from common.utilities import success_response


class InformationPageListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Public Information"], summary="List published information pages",
        operation_id="information_pages_list",
        responses={200: schema.page(InformationPageSummarySerializer)},
    )
    def get(self, request):
        organization = resolve_public_organization(request, required=False)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(
            public_information_pages(organization=organization), request, view=self
        )
        return paginator.get_paginated_response(
            InformationPageSummarySerializer(page, many=True).data
        )


class InformationPageDetailView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Public Information"], summary="Read a published information page",
        responses={200: schema.success("InformationPage", InformationPageSerializer())},
    )
    def get(self, request, slug: str):
        organization = resolve_public_organization(request, required=False)
        page = (
            public_information_pages(organization=organization)
            .filter(slug=slug)
            .first()
        )
        if page is None:
            raise NotFound("Information page not found.")
        return success_response(data=InformationPageSerializer(page).data)


class InformationFAQListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Public Information"], summary="List published FAQs",
        responses={200: schema.page(InformationFAQSerializer)},
    )
    def get(self, request):
        organization = resolve_public_organization(request, required=False)
        faqs = public_faqs(organization=organization)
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

    @extend_schema(
        tags=["Public Information"], summary="List current public announcements",
        responses={200: schema.page(PublicAnnouncementSerializer)},
    )
    def get(self, request):
        organization = resolve_public_organization(request, required=False)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(
            public_announcements(organization=organization), request, view=self
        )
        return paginator.get_paginated_response(
            PublicAnnouncementSerializer(page, many=True).data
        )


class PublicRiskDisclosureListView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Public Information"], summary="List active risk disclosures",
        responses={200: schema.success("PublicDisclosures", PublicRiskDisclosureSerializer(many=True))},
    )
    def get(self, request):
        organization = resolve_public_organization(request, required=False)
        disclosures = public_risk_disclosures(organization=organization)
        return success_response(
            data=PublicRiskDisclosureSerializer(disclosures, many=True).data
        )
