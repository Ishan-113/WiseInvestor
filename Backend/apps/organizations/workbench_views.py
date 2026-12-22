"""Tenant-scoped JSON APIs for the Intelligent Research Analyst Recommendation Workbench."""
import json
from datetime import timedelta

from django.conf import settings

from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views import View

from apps.accounts.models import Role
from apps.instruments.models import Instrument
from apps.recommendations.models import CATEGORY_EXCHANGES
from apps.marketdata.local_kite_quotes import get_local_kite_quote, local_session_path, LOOPBACK
from apps.marketdata.models import MarketQuote
from apps.organizations.portal_utils import OrganizationPortalMixin
from apps.recommendations.analysis_engine import (
    analyze_instrument,
    calculate_strategy_payoff,
    generate_ai_research_summary,
    generate_suggestions,
)

CATEGORY_TO_TYPES = {
    "EQUITY": [Instrument.InstrumentType.EQ],
    "INDEX": [Instrument.InstrumentType.INDEX],
    "FUTURES": [Instrument.InstrumentType.FUT],
    "OPTIONS": [Instrument.InstrumentType.CE, Instrument.InstrumentType.PE],
}


def get_instrument_quantity_unit(inst: Instrument) -> str:
    """Return canonical quantity unit label from instrument type."""
    if inst.instrument_type == Instrument.InstrumentType.EQ:
        return "shares"
    return "units"


def serialize_instrument_meta(inst: Instrument) -> dict:
    """Serialize canonical instrument metadata for search and leg hydration."""
    lot_size = int(inst.lot_size) if inst.lot_size and inst.lot_size >= 1 else None
    requires_whole_lots = inst.instrument_type in (
        Instrument.InstrumentType.FUT,
        Instrument.InstrumentType.CE,
        Instrument.InstrumentType.PE,
    )
    return {
        "id": inst.id,
        "trading_symbol": inst.trading_symbol,
        "underlying_symbol": inst.underlying_symbol,
        "company_name": inst.company_name or inst.underlying_symbol,
        "exchange_code": inst.exchange.exchange_code,
        "instrument_type": inst.instrument_type,
        "segment": inst.segment,
        "series": inst.series,
        "security_code": inst.security_code,
        "isin": inst.isin,
        "expiry_date": inst.expiry_date.isoformat() if inst.expiry_date else None,
        "strike_price": str(inst.strike_price) if inst.strike_price is not None else None,
        "option_type": inst.option_type,
        "lot_size": lot_size,
        "quantity_unit": get_instrument_quantity_unit(inst),
        "requires_whole_lots": requires_whole_lots,
        "tick_size": str(inst.tick_size),
    }


class _WorkbenchAPIBaseView(OrganizationPortalMixin, View):
    require_auth = True
    allowed_org_roles = (Role.RoleName.RESEARCH_ANALYST,)
    required_permissions = ("recommendations.add_recommendation",)


class WorkbenchInstrumentMetaView(_WorkbenchAPIBaseView):
    """Return available categories and supported exchanges from Instrument Master."""

    def get(self, request, organization_slug: str):
        category = (request.GET.get("category") or "").strip().upper()
        base_qs = Instrument.objects.filter(is_active=True).filter(
            Q(organization__isnull=True) | Q(organization=self.organization)
        )

        category_counts = {}
        for cat_key, inst_types in CATEGORY_TO_TYPES.items():
            category_counts[cat_key] = base_qs.filter(
                instrument_type__in=inst_types
            ).count()

        exchanges_qs = base_qs
        if category in CATEGORY_TO_TYPES:
            exchanges_qs = exchanges_qs.filter(
                instrument_type__in=CATEGORY_TO_TYPES[category]
            )

        if category in CATEGORY_EXCHANGES:
            exchanges_qs = exchanges_qs.filter(exchange__exchange_code__in=CATEGORY_EXCHANGES[category])
        exchanges = list(
            exchanges_qs.values("exchange__exchange_code", "exchange__exchange_name")
            .annotate(count=Count("id"))
            .order_by("exchange__exchange_code")
        )

        return JsonResponse(
            {
                "categories": [
                    {"key": k, "label": k.title(), "count": v}
                    for k, v in category_counts.items()
                ],
                "exchanges": [
                    {
                        "code": row["exchange__exchange_code"],
                        "name": row["exchange__exchange_name"],
                        "count": row["count"],
                    }
                    for row in exchanges
                ],
            }
        )


class WorkbenchInstrumentSearchView(_WorkbenchAPIBaseView):
    """Dynamic Category -> Exchange -> Company/Symbol searchable lookup from Instrument Master."""

    def get(self, request, organization_slug: str):
        category = (request.GET.get("category") or "").strip().upper()
        exchange = (request.GET.get("exchange") or "").strip().upper()
        query = (request.GET.get("q") or "").strip()
        underlying = (request.GET.get("underlying") or "").strip().upper()
        try:
            limit = min(max(int(request.GET.get("limit", 40)), 1), 100)
        except (TypeError, ValueError):
            limit = 40

        qs = (
            Instrument.objects.filter(is_active=True)
            .filter(Q(organization__isnull=True) | Q(organization=self.organization))
            .select_related("exchange")
        )

        if category in CATEGORY_TO_TYPES:
            qs = qs.filter(instrument_type__in=CATEGORY_TO_TYPES[category])
        if category in CATEGORY_EXCHANGES:
            qs = qs.filter(exchange__exchange_code__in=CATEGORY_EXCHANGES[category])
        if exchange:
            qs = qs.filter(exchange__exchange_code__iexact=exchange)
        if underlying:
            qs = qs.filter(underlying_symbol__iexact=underlying)
        if query:
            qs = qs.filter(
                Q(trading_symbol__icontains=query)
                | Q(underlying_symbol__icontains=query)
                | Q(company_name__icontains=query)
            ).annotate(
                match_rank=Case(
                    When(
                        Q(trading_symbol__istartswith=query)
                        | Q(company_name__istartswith=query),
                        then=Value(0),
                    ),
                    default=Value(1),
                    output_field=IntegerField(),
                )
            )
            instruments = list(qs.order_by("match_rank", "company_name", "trading_symbol")[:limit])
        else:
            instruments = list(qs.order_by("company_name", "trading_symbol")[:limit])
        return JsonResponse(
            {
                "count": len(instruments),
                "results": [serialize_instrument_meta(inst) for inst in instruments],
            }
        )


class WorkbenchInstrumentQuoteView(_WorkbenchAPIBaseView):
    """Return the last observed price for one visible instrument, never a simulation."""

    def get(self, request, organization_slug: str, instrument_id: int):
        instrument = get_object_or_404(
            Instrument.objects.select_related("exchange").filter(
                Q(organization__isnull=True) | Q(organization=self.organization),
                is_active=True,
            ),
            id=instrument_id,
        )
        provider = settings.WORKBENCH_QUOTE_PROVIDER
        quote = None
        if provider and provider.upper() != "MOCK_FEED":
            now = timezone.now()
            stored = MarketQuote.objects.filter(
                instrument=instrument, provider=provider, last_price__gt=0,
                quote_timestamp__lte=now,
            ).first()
            if stored:
                quote = {
                    "last_price": str(stored.last_price),
                    "timestamp": stored.quote_timestamp.isoformat(),
                    "provider": stored.provider,
                    "stale": now - stored.quote_timestamp > timedelta(minutes=2),
                }
        if not provider:
            quote = get_local_kite_quote(request, instrument, org_id=self.organization.pk)
        local_login = not provider and bool(local_session_path()) and request.META.get("REMOTE_ADDR") in LOOPBACK
        result = JsonResponse({"instrument": serialize_instrument_meta(instrument), "quote": quote,
                               "kite_admin_managed": local_login and not quote})
        result["Cache-Control"] = "private, no-store"
        return result


class WorkbenchInstrumentAnalyzeView(_WorkbenchAPIBaseView):
    """Run Market Data + Technical Analysis Engine + Intelligent Suggestion Engine."""

    def get(self, request, organization_slug: str, instrument_id: int):
        timeframe = (request.GET.get("timeframe") or "5m").strip()
        if timeframe not in ("1m", "5m", "15m", "1h", "1d"):
            timeframe = "5m"
        instrument = get_object_or_404(
            Instrument.objects.select_related("exchange").filter(
                Q(organization__isnull=True) | Q(organization=self.organization),
                is_active=True,
            ),
            id=instrument_id,
        )
        analysis_payload = analyze_instrument(instrument, timeframe=timeframe, limit=60)
        suggestions = generate_suggestions(
            instrument,
            analysis_payload["market_data"],
            analysis_payload["analysis"],
        )
        return JsonResponse(
            {
                **analysis_payload,
                "suggestions": suggestions,
            }
        )


class WorkbenchPayoffView(_WorkbenchAPIBaseView):
    """Calculate Multi-Leg strategy Net Premium, Max Profit/Loss, Breakevens, and Payoff Curve."""

    def post(self, request, organization_slug: str):
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"detail": "Invalid JSON payload."}, status=400)

        legs = payload.get("legs") or []
        spot_price = payload.get("spot_price")
        try:
            spot_val = float(spot_price) if spot_price is not None else None
        except (TypeError, ValueError):
            spot_val = None

        result = calculate_strategy_payoff(legs, spot_price=spot_val)
        return JsonResponse(result)


class WorkbenchAIAssistView(_WorkbenchAPIBaseView):
    """AI Research Assistant providing structured, data-grounded explanations."""

    def post(self, request, organization_slug: str):
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"detail": "Invalid JSON payload."}, status=400)

        instrument_id = payload.get("instrument_id")
        if not instrument_id:
            return JsonResponse({"detail": "instrument_id is required."}, status=400)

        instrument = get_object_or_404(
            Instrument.objects.select_related("exchange").filter(
                Q(organization__isnull=True) | Q(organization=self.organization),
                is_active=True,
            ),
            id=instrument_id,
        )
        timeframe = payload.get("timeframe") or "5m"
        if timeframe not in ("1m", "5m", "15m", "1h", "1d"):
            timeframe = "5m"
        analysis_payload = analyze_instrument(instrument, timeframe=timeframe, limit=60)
        suggestions = generate_suggestions(
            instrument,
            analysis_payload["market_data"],
            analysis_payload["analysis"],
        )
        legs = payload.get("legs") or []
        strategy_payoff = (
            calculate_strategy_payoff(
                legs, spot_price=analysis_payload["market_data"].get("last_price")
            )
            if legs
            else None
        )
        question = str(payload.get("question") or "")
        ai_summary = generate_ai_research_summary(
            analysis_payload=analysis_payload,
            suggestions=suggestions,
            strategy_payoff=strategy_payoff,
            question=question,
        )
        return JsonResponse(ai_summary)
