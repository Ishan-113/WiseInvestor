"""Abstract market data provider interface."""
from abc import ABC, abstractmethod
from typing import Any

from integrations.brokers.base import QuoteData


class MarketDataProvider(ABC):
    provider_code: str = "BASE"

    @abstractmethod
    def get_indices(self) -> list[dict[str, Any]]:
        """Return latest index snapshots (NIFTY, BANKNIFTY, SENSEX, etc.)."""

    @abstractmethod
    def get_quotes(self, instruments: list[dict[str, str]]) -> dict[str, QuoteData]:
        """Return latest market quotes keyed by trading symbol."""

    @abstractmethod
    def get_historical_candles(
        self,
        *,
        exchange: str,
        trading_symbol: str,
        timeframe: str = "5m",
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Return OHLCV candles ordered chronologically."""
