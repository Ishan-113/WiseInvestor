"""Market data services: quotes, indices, candles, and technical indicators."""
from datetime import datetime, timezone
from decimal import Decimal

from django.core.cache import cache

from apps.instruments.models import Exchange, Instrument
from apps.marketdata.models import MarketIndex, MarketQuote
from integrations.marketdata.mock import get_market_data_provider


def get_market_indices() -> list[dict]:
    """Return latest index prices using cache + provider abstraction."""
    cache_key = "wiseinvestor:market:indices"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    provider = get_market_data_provider()
    indices = provider.get_indices()

    exchanges = {e.exchange_code: e for e in Exchange.objects.all()}
    serialized = []
    for idx in indices:
        exch = exchanges.get(idx["exchange_code"])
        if exch is not None:
            MarketIndex.objects.update_or_create(
                symbol=idx["symbol"],
                defaults={
                    "name": idx["name"],
                    "exchange": exch,
                    "last_value": idx["last_value"],
                    "change": idx["change"],
                    "change_percent": idx["change_percent"],
                },
            )
        serialized.append(
            {
                "symbol": idx["symbol"],
                "name": idx["name"],
                "exchange_code": idx["exchange_code"],
                "last_value": str(idx["last_value"]),
                "change": str(idx["change"]),
                "change_percent": str(idx["change_percent"]),
                "updated_at": idx["updated_at"].isoformat(),
                "provider": provider.provider_code,
            }
        )

    cache.set(cache_key, serialized, timeout=15)
    return serialized


def get_quotes(
    *,
    instrument_ids: list[int] | None = None,
    symbols: list[str] | None = None,
) -> list[dict]:
    """
    Fetch latest quotes for requested instruments/symbols, caching latest prices
    rather than persisting every raw tick directly into relational storage.
    """
    qs = Instrument.objects.filter(is_active=True).select_related("exchange")
    if instrument_ids:
        qs = qs.filter(id__in=instrument_ids)
    elif symbols:
        qs = qs.filter(trading_symbol__in=[s.strip().upper() for s in symbols])
    else:
        qs = qs[:20]

    instruments = list(qs)
    if not instruments:
        return []

    provider = get_market_data_provider()
    payload = [
        {
            "exchange": inst.exchange.exchange_code,
            "trading_symbol": inst.trading_symbol,
        }
        for inst in instruments
    ]
    provider_quotes = provider.get_quotes(payload)

    now = datetime.now(timezone.utc)
    results = []
    for inst in instruments:
        q = provider_quotes.get(inst.trading_symbol)
        if q is None:
            continue
        ts = q.quote_timestamp or now
        MarketQuote.objects.update_or_create(
            instrument=inst,
            defaults={
                "last_price": q.last_price,
                "bid_price": q.bid_price,
                "ask_price": q.ask_price,
                "open_price": q.open_price,
                "high_price": q.high_price,
                "low_price": q.low_price,
                "close_price": q.close_price,
                "volume": q.volume,
                "provider": q.provider or provider.provider_code,
                "quote_timestamp": ts,
            },
        )
        quote_dict = {
            "instrument_id": inst.id,
            "exchange_code": inst.exchange.exchange_code,
            "trading_symbol": inst.trading_symbol,
            "last_price": str(q.last_price),
            "open_price": str(q.open_price),
            "high_price": str(q.high_price),
            "low_price": str(q.low_price),
            "close_price": str(q.close_price),
            "bid_price": str(q.bid_price),
            "ask_price": str(q.ask_price),
            "volume": q.volume,
            "provider": q.provider or provider.provider_code,
            "quote_timestamp": ts.isoformat(),
        }
        cache.set(f"wiseinvestor:quote:{inst.id}", quote_dict, timeout=10)
        results.append(quote_dict)
    return results


def compute_basic_indicators(closes: list[Decimal], period: int = 14) -> dict:
    """Compute SMA, EMA, and RSI from a chronological list of closing prices."""
    if not closes:
        return {}
    sma_slice = closes[-period:]
    sma = (sum(sma_slice) / Decimal(len(sma_slice))).quantize(Decimal("0.0001"))

    k = Decimal("2") / Decimal(period + 1)
    ema = closes[0]
    for price in closes[1:]:
        ema = (price * k) + (ema * (Decimal("1") - k))
    ema = ema.quantize(Decimal("0.0001"))

    gains: list[Decimal] = []
    losses: list[Decimal] = []
    for prev, curr in zip(closes[-period - 1 : -1], closes[-period:]):
        diff = curr - prev
        if diff >= 0:
            gains.append(diff)
            losses.append(Decimal("0"))
        else:
            gains.append(Decimal("0"))
            losses.append(abs(diff))

    if gains:
        avg_gain = sum(gains) / Decimal(len(gains))
        avg_loss = sum(losses) / Decimal(len(losses))
        if avg_loss == 0:
            rsi = Decimal("100.00")
        else:
            rs = avg_gain / avg_loss
            rsi = (Decimal("100") - (Decimal("100") / (Decimal("1") + rs))).quantize(
                Decimal("0.01")
            )
    else:
        rsi = Decimal("50.00")

    return {
        f"sma_{period}": str(sma),
        f"ema_{period}": str(ema),
        f"rsi_{period}": str(rsi),
    }


def get_candles_with_indicators(
    *, instrument: Instrument, timeframe: str = "5m", limit: int = 50
) -> dict:
    provider = get_market_data_provider()
    candles = provider.get_historical_candles(
        exchange=instrument.exchange.exchange_code,
        trading_symbol=instrument.trading_symbol,
        timeframe=timeframe,
        limit=limit,
    )
    closes = [c["close_price"] for c in candles]
    indicators = compute_basic_indicators(closes, period=14)
    serialized_candles = [
        {
            "timestamp": c["candle_timestamp"].isoformat(),
            "open": str(c["open_price"]),
            "high": str(c["high_price"]),
            "low": str(c["low_price"]),
            "close": str(c["close_price"]),
            "volume": c["volume"],
            "source": c["source"],
        }
        for c in candles
    ]
    return {
        "instrument_id": instrument.id,
        "trading_symbol": instrument.trading_symbol,
        "timeframe": timeframe,
        "indicators": indicators,
        "candles": serialized_candles,
    }
