"""Views for searching and inspecting exchanges and instruments."""
from django.db.models import Case, When
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.views import APIView

from apps.instruments.models import Exchange, Instrument
from apps.instruments.serializers import ExchangeSerializer, InstrumentSerializer
from common.exceptions import NotFoundError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsAdminOrResearchAnalyst, IsVerifiedUser
from common.utilities import success_response


class ExchangeListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Instruments"], summary="List exchanges", responses={200: ExchangeSerializer(many=True)})
    def get(self, request):
        qs = Exchange.objects.filter(is_active=True)
        return success_response(data=ExchangeSerializer(qs, many=True).data)


class InstrumentListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Instruments"], summary="Search and list instruments", responses={200: InstrumentSerializer(many=True)})
    def get(self, request):
        qs = Instrument.objects.filter(is_active=True).select_related("exchange")
        exchange = request.query_params.get("exchange")
        inst_type = request.query_params.get("instrument_type")
        underlying = request.query_params.get("underlying")
        search = request.query_params.get("search")

        if exchange:
            qs = qs.filter(exchange__exchange_code__iexact=exchange.strip())
        if inst_type:
            qs = qs.filter(instrument_type__iexact=inst_type.strip())
        if underlying:
            qs = qs.filter(underlying_symbol__iexact=underlying.strip())
        if search:
            qs = qs.filter(trading_symbol__icontains=search.strip())

        if request.query_params.get("catalog") == "1":
            featured = ("RELIANCE", "HDFCBANK", "ICICIBANK", "TCS", "INFY", "SBIN",
                        "BHARTIARTL", "ITC", "LT", "AXISBANK", "TATAMOTORS", "MARUTI")
            priority = Case(
                When(exchange__exchange_code="NSE", instrument_type="EQ",
                     trading_symbol__in=featured, then=0),
                When(trading_symbol__regex=r"^[0-9]", then=2),
                default=1,
            )
            qs = qs.order_by(priority, "trading_symbol", "pk")

        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            InstrumentSerializer(page, many=True).data
        )


class InstrumentDetailView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Instruments"], summary="Get instrument details", responses={200: InstrumentSerializer})
    def get(self, request, instrument_id: int):
        inst = (
            Instrument.objects.filter(id=instrument_id)
            .select_related("exchange")
            .first()
        )
        if inst is None:
            raise NotFoundError("Instrument not found.", code="INSTRUMENT_NOT_FOUND")
        return success_response(data=InstrumentSerializer(inst).data)


class AdminInstrumentCreateView(APIView):
    permission_classes = [IsAdminOrResearchAnalyst]

    @extend_schema(tags=["Admin - Instruments"], summary="Create instrument", request=InstrumentSerializer, responses={201: InstrumentSerializer})
    def post(self, request):
        serializer = InstrumentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org = getattr(request, "organization", None)
        inst = serializer.save(organization=org)
        return success_response(
            data=InstrumentSerializer(inst).data,
            message="Instrument created.",
            status_code=status.HTTP_201_CREATED,
        )
