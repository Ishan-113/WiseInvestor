"""Mock market data provider for local development and testing."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from integrations.brokers.base import QuoteData
from integrations.brokers.mock import MockBrokerAdapter
from integrations.marketdata.base import MarketDataProvider


class MockMarketDataProvider(MarketDataProvider):
    provider_code = "MOCK_FEED"

    def get_indices(self) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        return [
            {
                "symbol": "NIFTY 50",
                "name": "NIFTY 50",
                "exchange_code": "NSE",
                "last_value": Decimal("24512.35"),
                "change": Decimal("118.40"),
                "change_percent": Decimal("0.49"),
                "updated_at": now,
            },
            {
                "symbol": "BANKNIFTY",
                "name": "NIFTY BANK",
                "exchange_code": "NSE",
                "last_value": Decimal("52310.80"),
                "change": Decimal("245.10"),
                "change_percent": Decimal("0.47"),
                "updated_at": now,
            },
            {
                "symbol": "SENSEX",
                "name": "BSE SENSEX",
                "exchange_code": "BSE",
                "last_value": Decimal("80540.25"),
                "change": Decimal("380.15"),
                "change_percent": Decimal("0.47"),
                "updated_at": now,
            },
        ]

    def get_quotes(self, instruments: list[dict[str, str]]) -> dict[str, QuoteData]:
        adapter = MockBrokerAdapter()
        quotes = adapter.get_quotes(instruments)
        return {
            sym: QuoteData(
                exchange=q.exchange,
                trading_symbol=q.trading_symbol,
                last_price=q.last_price,
                open_price=q.open_price,
                high_price=q.high_price,
                low_price=q.low_price,
                close_price=q.close_price,
                bid_price=q.bid_price,
                ask_price=q.ask_price,
                volume=q.volume,
                quote_timestamp=q.quote_timestamp,
                provider=self.provider_code,
            )
            for sym, q in quotes.items()
        }

    def get_historical_candles(
        self,
        *,
        exchange: str,
        trading_symbol: str,
        timeframe: str = "5m",
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        step_minutes = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "1d": 1440}.get(
            timeframe, 5
        )
        base_price = MockBrokerAdapter()._resolve_price(trading_symbol)
        candles = []
        for idx in range(limit):
            offset = (limit - idx) * step_minutes
            ts = now - timedelta(minutes=offset)
            drift = Decimal(str(((idx % 7) - 3) * 0.002))
            open_p = (base_price * (Decimal("1") + drift)).quantize(Decimal("0.05"))
            close_p = (open_p * Decimal("1.0015")).quantize(Decimal("0.05"))
            high_p = max(open_p, close_p) + Decimal("2.50")
            low_p = max(Decimal("0.05"), min(open_p, close_p) - Decimal("2.50"))
            candles.append(
                {
                    "exchange": exchange,
                    "trading_symbol": trading_symbol,
                    "timeframe": timeframe,
                    "candle_timestamp": ts,
                    "open_price": open_p,
                    "high_price": high_p,
                    "low_price": low_p,
                    "close_price": close_p,
                    "volume": 10000 + idx * 350,
                    "source": self.provider_code,
                }
            )
        return candles


def get_market_data_provider(provider_code: str = "MOCK_FEED") -> MarketDataProvider:
    return MockMarketDataProvider()
