"""
Broker-independent adapter interface and canonical DTO definitions.

All broker integrations (MockBrokerAdapter, and future Zerodha/AngelOne/Upstox/Dhan
adapters) must translate provider-specific payloads into these canonical types.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class BrokerAuthResult:
    client_id: str
    access_token: str
    refresh_token: str | None = None
    expires_at: datetime | None = None
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BrokerProfileData:
    client_id: str
    name: str
    email: str = ""
    broker_name: str = ""
    exchanges: list[str] = field(default_factory=list)
    products: list[str] = field(default_factory=list)
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FundsData:
    available_cash: Decimal
    utilized_margin: Decimal
    total_balance: Decimal
    collateral: Decimal = Decimal("0.00")
    currency: str = "INR"
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class QuoteData:
    exchange: str
    trading_symbol: str
    last_price: Decimal
    open_price: Decimal = Decimal("0.00")
    high_price: Decimal = Decimal("0.00")
    low_price: Decimal = Decimal("0.00")
    close_price: Decimal = Decimal("0.00")
    bid_price: Decimal = Decimal("0.00")
    ask_price: Decimal = Decimal("0.00")
    volume: int = 0
    quote_timestamp: datetime | None = None
    provider: str = ""


@dataclass(frozen=True)
class PositionData:
    exchange: str
    trading_symbol: str
    product_type: str
    net_quantity: int
    average_buy_price: Decimal
    average_sell_price: Decimal
    last_price: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class HoldingData:
    exchange: str
    trading_symbol: str
    quantity: int
    average_price: Decimal
    current_price: Decimal
    investment_value: Decimal
    current_value: Decimal
    unrealized_pnl: Decimal
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class OrderRequest:
    exchange: str
    trading_symbol: str
    broker_instrument_token: str
    transaction_type: str  # BUY / SELL
    quantity: int
    order_type: str = "MARKET"  # MARKET / LIMIT / SL / SL-M
    product_type: str = "MIS"  # MIS / NRML / CNC
    price: Decimal | None = None
    trigger_price: Decimal | None = None
    order_tag: str = ""
    simulation_mode: str | None = None


@dataclass(frozen=True)
class OrderResponse:
    broker_order_id: str
    exchange_order_id: str | None
    order_status: str  # PENDING / OPEN / PARTIAL / COMPLETE / REJECTED / CANCELLED
    filled_quantity: int
    pending_quantity: int
    average_price: Decimal
    rejection_reason: str = ""
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class OrderBookEntry:
    broker_order_id: str
    exchange_order_id: str | None
    trading_symbol: str
    transaction_type: str
    order_type: str
    product_type: str
    quantity: int
    filled_quantity: int
    pending_quantity: int
    price: Decimal | None
    average_price: Decimal
    order_status: str
    rejection_reason: str = ""
    updated_at: datetime | None = None
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TradeBookEntry:
    broker_order_id: str
    broker_trade_id: str
    trading_symbol: str
    transaction_type: str
    fill_quantity: int
    fill_price: Decimal
    exchange_timestamp: datetime
    brokerage: Decimal = Decimal("0.00")
    charges: Decimal = Decimal("0.00")
    raw_response: dict[str, Any] = field(default_factory=dict)


class BrokerAdapter(ABC):
    """
    Canonical interface implemented by every broker integration adapter.
    Business services depend strictly on this interface rather than broker SDKs.
    """

    broker_code: str = "BASE"

    def __init__(
        self,
        *,
        client_id: str = "",
        access_token: str = "",
        refresh_token: str = "",
        configuration: dict[str, Any] | None = None,
    ) -> None:
        self.client_id = client_id
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.configuration = configuration or {}

    @abstractmethod
    def authenticate(self, user: Any, credentials: dict[str, Any]) -> BrokerAuthResult:
        """Authenticate or exchange an OAuth request token for broker access tokens."""

    @abstractmethod
    def get_profile(self) -> BrokerProfileData:
        """Fetch normalized broker account profile details."""

    @abstractmethod
    def get_funds(self) -> FundsData:
        """Fetch available cash and margin utilization."""

    @abstractmethod
    def get_quotes(self, instruments: list[dict[str, str]]) -> dict[str, QuoteData]:
        """Fetch latest quotes keyed by canonical trading symbol."""

    @abstractmethod
    def get_positions(self) -> list[PositionData]:
        """Fetch normalized open/intraday/F&O positions."""

    @abstractmethod
    def get_holdings(self) -> list[HoldingData]:
        """Fetch normalized equity delivery holdings."""

    @abstractmethod
    def place_order(self, order_data: OrderRequest) -> OrderResponse:
        """Submit a single order leg and return normalized broker order response."""

    @abstractmethod
    def modify_order(self, order_id: str, order_data: dict[str, Any]) -> OrderResponse:
        """Modify an open or partially filled broker order."""

    @abstractmethod
    def cancel_order(self, order_id: str) -> OrderResponse:
        """Cancel an open or pending broker order."""

    @abstractmethod
    def get_order_book(self) -> list[OrderBookEntry]:
        """Fetch normalized broker order book."""

    @abstractmethod
    def get_trade_book(self) -> list[TradeBookEntry]:
        """Fetch normalized fill/trade records."""
