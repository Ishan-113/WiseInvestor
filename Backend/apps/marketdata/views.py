"""DRF API views for market indices, quotes, candles, watchlists, and price alerts."""
from django.db.models import Prefetch, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.views import APIView

from apps.brokers.models import UserBrokerAccount
from apps.instruments.models import Instrument
from apps.marketdata import services
from apps.marketdata.local_kite_quotes import get_local_kite_quotes
from apps.marketdata.models import PriceAlert, UserWatchlist, WatchlistInstrument
from apps.marketdata.serializers import (
    PriceAlertSerializer,
    UserWatchlistSerializer,
    WatchlistInstrumentSerializer,
)
from apps.organizations.context import resolve_organization_scope
from common import api_schema as schema
from common.exceptions import (
    BrokerIntegrationError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from integrations.brokers.factory import BrokerAdapterFactory


def _zerodha_quote_account(request, organization):
    accounts = UserBrokerAccount.objects.filter(
        user=request.user,
        broker__broker_code__iexact="ZERODHA",
        status__in=[UserBrokerAccount.Status.CONNECTED, UserBrokerAccount.Status.RECONNECT_REQUIRED],
        is_connected=True,
    ).select_related("broker")
    if organization is None:
        accounts = accounts.filter(organization__isnull=True)
    else:
        accounts = accounts.filter(
            Q(organization=organization) | Q(organization__isnull=True)
        )

    reason = None
    for account in accounts.order_by("-is_primary", "-last_authenticated_at"):
        if not account.is_usable:
            reason = reason or "Reconnect Zerodha in Dashboard → Manage Setup, then retry market data."
        elif not account.broker.effective_capabilities["quotes"]:
            reason = "Zerodha quotes are disabled for this broker. Ask your administrator to enable quotes."
        else:
            return account
    if reason:
        raise PermissionDeniedError(message=reason, code="MARKET_DATA_UNAVAILABLE")
    return None


def _raise_market_data_error(error, account):
    if getattr(error, "code", "") == "BROKER_RECONNECT_REQUIRED":
        from django.db import transaction
        from apps.brokers.services import mark_account_session_expired
        with transaction.atomic():
            current = UserBrokerAccount.objects.select_for_update().get(pk=account.pk)
            if current.is_usable and current.access_token_encrypted == account.access_token_encrypted:
                mark_account_session_expired(current)
        raise PermissionDeniedError(
            message="Kite rejected the API session. Reconnect Zerodha in Dashboard → Manage Setup, then retry.",
            code="BROKER_RECONNECT_REQUIRED",
        ) from error
    if getattr(error, "code", "") == "BROKER_PERMISSION_DENIED":
        raise PermissionDeniedError(
            message=(
                "The connected Zerodha API app does not have market quote access. "
                "Enable market-data access for that app, then reconnect it."
            ),
            code="MARKET_DATA_PERMISSION_REQUIRED",
        ) from error
    raise error


def _quote_payload(quote):
    timestamp = quote.quote_timestamp or timezone.now()
    return {
        "last_price": str(quote.last_price),
        "open_price": str(quote.open_price),
        "high_price": str(quote.high_price),
        "low_price": str(quote.low_price),
        "close_price": str(quote.close_price),
        "bid_price": str(quote.bid_price),
        "ask_price": str(quote.ask_price),
        "volume": quote.volume,
        "provider": quote.provider or "ZERODHA",
        "timestamp": timestamp.isoformat(),
    }


class MarketIndicesView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Market Data"], summary="Get major market indices",
        responses={200: schema.success("MarketIndexRowList", inline_serializer(name="MarketIndexRow", fields={
            "symbol": serializers.CharField(),
            "name": serializers.CharField(),
            "exchange_code": serializers.CharField(),
            "last_value": serializers.CharField(),
            "change": serializers.CharField(),
            "change_percent": serializers.CharField(),
            "updated_at": serializers.DateTimeField(),
            "provider": serializers.CharField(),
        }, many=True))},
    )
    def get(self, request):
        organization, _ = resolve_organization_scope(request)
        account = _zerodha_quote_account(request, organization)
        if account is None:
            raise PermissionDeniedError(
                message="Connect a Zerodha account to load live market index quotes.",
                code="MARKET_DATA_ACCOUNT_REQUIRED",
            )

        index_instruments = [
            ("NIFTY 50", "NIFTY 50", "NSE"),
            ("BANKNIFTY", "NIFTY BANK", "NSE"),
            ("SENSEX", "SENSEX", "BSE"),
        ]
        try:
            quotes = BrokerAdapterFactory.get_adapter_for_account(account).get_quotes(
                [
                    {"exchange": exchange, "trading_symbol": broker_symbol}
                    for _, broker_symbol, exchange in index_instruments
                ]
            )
        except BrokerIntegrationError as error:
            _raise_market_data_error(error, account)

        now = timezone.now().isoformat()
        results = []
        for symbol, broker_symbol, exchange in index_instruments:
            quote = quotes.get(f"{exchange}:{broker_symbol}".upper()) or quotes.get(
                broker_symbol.upper()
            )
            if quote is None or quote.last_price <= 0:
                continue
            change = quote.last_price - quote.close_price
            change_percent = (
                change * 100 / quote.close_price if quote.close_price > 0 else 0
            )
            results.append(
                {
                    "symbol": symbol,
                    "name": broker_symbol,
                    "exchange_code": exchange,
                    "last_value": str(quote.last_price),
                    "change": str(change),
                    "change_percent": str(change_percent),
                    "updated_at": now,
                    "provider": quote.provider or "ZERODHA",
                }
            )
        return success_response(data=results)


class MarketQuotesView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Market Data"], summary="Get instrument market quotes",
        responses={200: schema.success("MarketQuoteRowList", inline_serializer(name="MarketQuoteRow", fields={
            "instrument_id": serializers.IntegerField(),
            "exchange_code": serializers.CharField(),
            "trading_symbol": serializers.CharField(),
            "last_price": serializers.CharField(),
            "quote_timestamp": serializers.DateTimeField(),
        }, many=True))},
    )
    def get(self, request):
        ids_param = request.query_params.get("instruments", "")
        symbols_param = request.query_params.get("symbols", "")
        instrument_ids = [
            int(x) for x in ids_param.split(",") if x.strip().isdigit()
        ]
        symbols = [s.strip() for s in symbols_param.split(",") if s.strip()]
        organization, _ = resolve_organization_scope(request)
        scope = Q(organization__isnull=True)
        if organization is not None:
            scope |= Q(organization=organization)
        instruments = Instrument.objects.filter(scope, is_active=True).select_related("exchange")
        if instrument_ids:
            instruments = instruments.filter(id__in=instrument_ids[:50])
        elif symbols:
            instruments = instruments.filter(trading_symbol__in=[s.upper() for s in symbols[:50]])
        instruments = list(instruments.order_by("id")[:50])
        account = _zerodha_quote_account(request, organization)
        if account is None:
            # An importer login does not confer investor market-data rights.
            from apps.organizations.portal_utils import is_valid_superadmin_user
            quotes = (get_local_kite_quotes(request, instruments)
                      if organization is None and is_valid_superadmin_user(request.user) else {})
        else:
            payload = [
                {
                    "exchange": instrument.exchange.exchange_code,
                    "trading_symbol": instrument.trading_symbol,
                }
                for instrument in instruments
            ]
            try:
                provider_quotes = BrokerAdapterFactory.get_adapter_for_account(account).get_quotes(payload)
            except BrokerIntegrationError as error:
                _raise_market_data_error(error, account)
            quotes = {}
            for instrument in instruments:
                key = (
                    f"{instrument.exchange.exchange_code}:"
                    f"{instrument.trading_symbol}"
                ).upper()
                quote = provider_quotes.get(key) or provider_quotes.get(
                    instrument.trading_symbol.upper()
                )
                if quote is not None and quote.last_price > 0:
                    quotes[instrument.pk] = _quote_payload(quote)
        results = []
        for instrument in instruments:
            quote = quotes.get(instrument.pk)
            if quote:
                results.append({
                    **quote,
                    "instrument_id": instrument.pk,
                    "exchange_code": instrument.exchange.exchange_code,
                    "trading_symbol": instrument.trading_symbol,
                    "quote_timestamp": quote["timestamp"],
                })
        response = success_response(data=results)
        response["Cache-Control"] = "private, no-store"
        return response


class MarketCandlesView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Market Data"], summary="Get OHLCV candles and indicators",
        responses={200: schema.success("MarketCandles",
            instrument_id=serializers.IntegerField(),
            trading_symbol=serializers.CharField(),
            timeframe=serializers.CharField(),
            indicators=serializers.DictField(),
            candles=serializers.ListField(child=serializers.DictField()))},
    )
    def get(self, request):
        inst_id = request.query_params.get("instrument_id")
        if not inst_id or not inst_id.isdigit():
            raise ValidationError(
                message="Query parameter `instrument_id` (integer) is required.",
                code="MISSING_INSTRUMENT_ID",
            )
        inst = (
            Instrument.objects.filter(id=int(inst_id))
            .select_related("exchange")
            .first()
        )
        if inst is None:
            raise NotFoundError("Instrument not found.", code="INSTRUMENT_NOT_FOUND")
        timeframe = request.query_params.get("timeframe", "5m")
        limit = min(200, max(5, int(request.query_params.get("limit", 50))))
        return success_response(
            data=services.get_candles_with_indicators(
                instrument=inst, timeframe=timeframe, limit=limit
            )
        )


def _watchlist_instruments(request):
    # Watchlists belong to users. Instruments follow the same shared catalog
    # and active workspace as quotes, including when a user changes workspace.
    organization, _ = resolve_organization_scope(request)
    scope = Q(organization__isnull=True)
    if organization is not None:
        scope |= Q(organization=organization)
    return Instrument.objects.filter(scope)


class WatchlistListCreateView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Market Data"], summary="List user watchlists",
        responses={200: schema.success("Watchlists", UserWatchlistSerializer(many=True))},
    )
    def get(self, request):
        items = WatchlistInstrument.objects.filter(
            instrument__in=_watchlist_instruments(request)
        ).select_related("instrument__exchange")
        qs = UserWatchlist.objects.filter(user=request.user).prefetch_related(
            Prefetch("items", queryset=items)
        )
        return success_response(data=UserWatchlistSerializer(qs, many=True).data)

    @extend_schema(
        tags=["Market Data"], summary="Create watchlist", request=UserWatchlistSerializer,
        responses={201: schema.success("WatchlistCreated", UserWatchlistSerializer())},
    )
    def post(self, request):
        serializer = UserWatchlistSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        wl = UserWatchlist.objects.create(
            user=request.user, name=serializer.validated_data["name"].strip()
        )
        return success_response(
            data=UserWatchlistSerializer(wl).data,
            status_code=status.HTTP_201_CREATED,
        )


class WatchlistInstrumentView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Market Data"], summary="Add instrument to watchlist", request=WatchlistInstrumentSerializer,
        responses={201: schema.success("WatchlistItem", WatchlistInstrumentSerializer())},
    )
    def post(self, request, watchlist_id: int):
        wl = UserWatchlist.objects.filter(id=watchlist_id, user=request.user).first()
        if wl is None:
            raise NotFoundError("Watchlist not found.", code="WATCHLIST_NOT_FOUND")
        serializer = WatchlistInstrumentSerializer(data=request.data)
        serializer.fields["instrument"].queryset = _watchlist_instruments(request).filter(is_active=True)
        serializer.is_valid(raise_exception=True)
        item, _ = WatchlistInstrument.objects.get_or_create(
            watchlist=wl,
            instrument=serializer.validated_data["instrument"],
            defaults={"sequence": serializer.validated_data.get("sequence", 1)},
        )
        return success_response(
            data=WatchlistInstrumentSerializer(item).data,
            status_code=status.HTTP_201_CREATED,
        )

    @extend_schema(
        tags=["Market Data"], summary="Remove instrument from watchlist",
        responses={200: schema.success("WatchlistRemoval",
            removed=serializers.BooleanField())},
    )
    def delete(self, request, watchlist_id: int, instrument_id: int):
        item = WatchlistInstrument.objects.filter(
            watchlist_id=watchlist_id,
            watchlist__user=request.user,
            instrument__in=_watchlist_instruments(request),
            instrument_id=instrument_id,
        ).first()
        if item is None:
            raise NotFoundError(
                "Watchlist instrument not found.",
                code="WATCHLIST_INSTRUMENT_NOT_FOUND",
            )
        item.delete()
        return success_response(data={"removed": True})


class PriceAlertListCreateView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Market Data"], summary="List user price alerts", responses={200: PriceAlertSerializer(many=True)})
    def get(self, request):
        qs = PriceAlert.objects.filter(user=request.user).select_related("instrument")
        return success_response(data=PriceAlertSerializer(qs, many=True).data)

    @extend_schema(tags=["Market Data"], summary="Create price alert", request=PriceAlertSerializer, responses={201: PriceAlertSerializer})
    def post(self, request):
        serializer = PriceAlertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        alert = PriceAlert.objects.create(
            user=request.user,
            instrument=serializer.validated_data["instrument"],
            condition=serializer.validated_data["condition"],
            threshold=serializer.validated_data["threshold"],
        )
        return success_response(
            data=PriceAlertSerializer(alert).data,
            status_code=status.HTTP_201_CREATED,
        )
