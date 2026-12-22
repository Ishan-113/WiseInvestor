"""
MockBrokerAdapter for local development, sandbox testing, and automated tests.

Simulates realistic full fills, partial fills, open orders, rejections,
modifications, cancellations, quotes, funds, positions, and holdings without
connecting to any live external broker API.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import threading
import uuid
from typing import Any

from integrations.brokers.base import (
    BrokerAdapter,
    BrokerAuthResult,
    BrokerCapabilities,
    BrokerProfileData,
    FundsData,
    HoldingData,
    OrderBookEntry,
    OrderRequest,
    OrderResponse,
    PositionData,
    QuoteData,
    TradeBookEntry,
)


class MockBrokerAdapter(BrokerAdapter):
    """
    Stateful in-memory mock broker implementation.

    Simulation modes (checked via `order_data.simulation_mode`, `order_data.order_tag`
    hint such as `SIM:PARTIAL` / `SIM:REJECT` / `SIM:OPEN`, or adapter
    `configuration["default_simulation_mode"]`):
    - COMPLETE (default): fills 100% immediately and generates a TradeBookEntry.
    - PARTIAL: fills `partial_fill_ratio` (default 50%, minimum 1 unit) immediately.
    - OPEN: accepts order as OPEN (0 filled) awaiting fill/sync/cancel.
    - REJECT: rejects order with a simulated margin/RMS error.
    """

    broker_code = "MOCK"

    @classmethod
    def build_authorization_url(
        cls,
        *,
        state: str,
        login_url: str = "",
        api_key: str = "",
        configuration: dict[str, Any] | None = None,
    ) -> str:
        # Sandbox authorization is always internal, even on legacy catalog rows.
        return super().build_authorization_url(state=state)

    @classmethod
    def get_capabilities(
        cls, configuration: dict[str, Any] | None = None
    ) -> BrokerCapabilities:
        return BrokerCapabilities(
            authentication=True,
            profile=True,
            funds=True,
            holdings=True,
            positions=True,
            quotes=True,
            historical_data=False,
            websocket=False,
            orders=True,
            order_modify=True,
            order_cancel=True,
            position_convert=False,
            holdings_authorize=False,
        )

    _lock = threading.Lock()
    _account_stores: dict[str, dict[str, Any]] = {}

    _DEFAULT_PRICES: dict[str, Decimal] = {
        "NIFTY": Decimal("24500.00"),
        "BANKNIFTY": Decimal("52300.00"),
        "SENSEX": Decimal("80500.00"),
        "RELIANCE": Decimal("2890.50"),
        "TCS": Decimal("4120.75"),
        "INFY": Decimal("1845.20"),
        "HDFCBANK": Decimal("1725.40"),
        "NIFTY26NOV24500CE": Decimal("245.50"),
        "NIFTY26NOV24700CE": Decimal("142.25"),
        "NIFTY26NOV24300PE": Decimal("188.00"),
    }

    def _get_store(self) -> dict[str, Any]:
        key = self.client_id or "MOCK-DEFAULT"
        with self._lock:
            if key not in self._account_stores:
                self._account_stores[key] = {
                    "orders": {},
                    "trades": [],
                    "positions": {},
                    "holdings": [
                        {
                            "exchange": "NSE",
                            "trading_symbol": "RELIANCE",
                            "quantity": 10,
                            "average_price": Decimal("2750.00"),
                            "current_price": Decimal("2890.50"),
                        },
                        {
                            "exchange": "NSE",
                            "trading_symbol": "TCS",
                            "quantity": 5,
                            "average_price": Decimal("3980.00"),
                            "current_price": Decimal("4120.75"),
                        },
                    ],
                }
            return self._account_stores[key]

    @classmethod
    def reset_mock_stores(cls) -> None:
        """Helper for tests to clear accumulated mock broker state."""
        with cls._lock:
            cls._account_stores.clear()

    def _resolve_price(self, symbol: str, order_price: Decimal | None = None) -> Decimal:
        if order_price is not None and order_price > 0:
            return Decimal(str(order_price))
        configured = self.configuration.get("simulated_prices", {})
        if symbol in configured:
            return Decimal(str(configured[symbol]))
        return self._DEFAULT_PRICES.get(symbol, Decimal("100.00"))

    def _resolve_simulation_mode(self, order_data: OrderRequest) -> str:
        if order_data.simulation_mode:
            return order_data.simulation_mode.upper()
        tag = (order_data.order_tag or "").upper()
        for mode in ("REJECT", "PARTIAL", "OPEN", "COMPLETE"):
            if f"SIM:{mode}" in tag:
                return mode
        return str(self.configuration.get("default_simulation_mode", "COMPLETE")).upper()

    def authenticate(self, user: Any, credentials: dict[str, Any]) -> BrokerAuthResult:
        now = datetime.now(timezone.utc)
        _ = credentials.get("request_token") or "sandbox_request_token"
        client_id = (
            credentials.get("client_id")
            or credentials.get("expected_client_id")
            or f"MOCK-{user.id}"
        )
        access_token = f"mock-access-{uuid.uuid4().hex}"
        refresh_token = f"mock-refresh-{uuid.uuid4().hex}"
        return BrokerAuthResult(
            client_id=client_id,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=now + timedelta(hours=24),
            raw_response={"status": "ok", "provider": "MOCK", "client_id": client_id},
        )

    def get_profile(self) -> BrokerProfileData:
        return BrokerProfileData(
            client_id=self.client_id or "MOCK-0001",
            name="Mock Sandbox Trader",
            email="sandbox@wiseinvestor.local",
            broker_name="Mock Broker (Sandbox)",
            exchanges=["NSE", "BSE", "NFO"],
            products=["MIS", "NRML", "CNC"],
            raw_response={"mock": True},
        )

    def get_funds(self) -> FundsData:
        available = Decimal(str(self.configuration.get("available_cash", "500000.00")))
        utilized = Decimal(str(self.configuration.get("utilized_margin", "45000.00")))
        return FundsData(
            available_cash=available,
            utilized_margin=utilized,
            total_balance=available + utilized,
            collateral=Decimal("0.00"),
            currency="INR",
            raw_response={"mock": True},
        )

    def get_quotes(self, instruments: list[dict[str, str]]) -> dict[str, QuoteData]:
        now = datetime.now(timezone.utc)
        quotes: dict[str, QuoteData] = {}
        for item in instruments:
            symbol = item.get("trading_symbol", "")
            exchange = item.get("exchange", "NSE")
            ltp = self._resolve_price(symbol)
            quotes[symbol] = QuoteData(
                exchange=exchange,
                trading_symbol=symbol,
                last_price=ltp,
                open_price=(ltp * Decimal("0.99")).quantize(Decimal("0.05")),
                high_price=(ltp * Decimal("1.015")).quantize(Decimal("0.05")),
                low_price=(ltp * Decimal("0.985")).quantize(Decimal("0.05")),
                close_price=(ltp * Decimal("0.995")).quantize(Decimal("0.05")),
                bid_price=(ltp - Decimal("0.05")).max(Decimal("0.05")),
                ask_price=ltp + Decimal("0.05"),
                volume=125000,
                quote_timestamp=now,
                provider=self.broker_code,
            )
        return quotes

    def get_positions(self) -> list[PositionData]:
        store = self._get_store()
        with self._lock:
            result: list[PositionData] = []
            for pos in store["positions"].values():
                ltp = self._resolve_price(pos["trading_symbol"])
                net_qty = pos["net_quantity"]
                avg_buy = pos["average_buy_price"]
                avg_sell = pos["average_sell_price"]
                if net_qty > 0:
                    unrealized = (ltp - avg_buy) * net_qty
                elif net_qty < 0:
                    unrealized = (avg_sell - ltp) * abs(net_qty)
                else:
                    unrealized = Decimal("0.00")
                result.append(
                    PositionData(
                        exchange=pos["exchange"],
                        trading_symbol=pos["trading_symbol"],
                        product_type=pos["product_type"],
                        net_quantity=net_qty,
                        average_buy_price=avg_buy,
                        average_sell_price=avg_sell,
                        last_price=ltp,
                        realized_pnl=pos["realized_pnl"],
                        unrealized_pnl=unrealized.quantize(Decimal("0.01")),
                        raw_response={"mock": True},
                    )
                )
            return result

    def get_holdings(self) -> list[HoldingData]:
        store = self._get_store()
        holdings: list[HoldingData] = []
        for item in store["holdings"]:
            inv = (item["average_price"] * item["quantity"]).quantize(Decimal("0.01"))
            cur = (item["current_price"] * item["quantity"]).quantize(Decimal("0.01"))
            holdings.append(
                HoldingData(
                    exchange=item["exchange"],
                    trading_symbol=item["trading_symbol"],
                    quantity=item["quantity"],
                    average_price=item["average_price"],
                    current_price=item["current_price"],
                    investment_value=inv,
                    current_value=cur,
                    unrealized_pnl=(cur - inv).quantize(Decimal("0.01")),
                    raw_response={"mock": True},
                )
            )
        return holdings

    def _record_fill_to_position(
        self,
        store: dict[str, Any],
        order_data: OrderRequest,
        fill_qty: int,
        fill_price: Decimal,
    ) -> None:
        pos_key = f"{order_data.exchange}:{order_data.trading_symbol}:{order_data.product_type}"
        pos = store["positions"].get(pos_key)
        if pos is None:
            pos = {
                "exchange": order_data.exchange,
                "trading_symbol": order_data.trading_symbol,
                "product_type": order_data.product_type,
                "net_quantity": 0,
                "buy_qty": 0,
                "sell_qty": 0,
                "average_buy_price": Decimal("0.00"),
                "average_sell_price": Decimal("0.00"),
                "realized_pnl": Decimal("0.00"),
            }
            store["positions"][pos_key] = pos

        if order_data.transaction_type == "BUY":
            prev_cost = pos["average_buy_price"] * pos["buy_qty"]
            pos["buy_qty"] += fill_qty
            pos["average_buy_price"] = (
                (prev_cost + fill_price * fill_qty) / pos["buy_qty"]
            ).quantize(Decimal("0.01"))
            pos["net_quantity"] += fill_qty
        else:
            prev_val = pos["average_sell_price"] * pos["sell_qty"]
            pos["sell_qty"] += fill_qty
            pos["average_sell_price"] = (
                (prev_val + fill_price * fill_qty) / pos["sell_qty"]
            ).quantize(Decimal("0.01"))
            pos["net_quantity"] -= fill_qty

        matched = min(pos["buy_qty"], pos["sell_qty"])
        if matched > 0:
            pos["realized_pnl"] = (
                (pos["average_sell_price"] - pos["average_buy_price"]) * matched
            ).quantize(Decimal("0.01"))

    def place_order(self, order_data: OrderRequest) -> OrderResponse:
        now = datetime.now(timezone.utc)
        broker_order_id = f"MOCKORD-{uuid.uuid4().hex[:12].upper()}"
        mode = self._resolve_simulation_mode(order_data)
        fill_price = self._resolve_price(order_data.trading_symbol, order_data.price)
        store = self._get_store()

        if mode == "REJECT":
            reason = "Simulated RMS rejection: insufficient margin or price band breach."
            entry = OrderBookEntry(
                broker_order_id=broker_order_id,
                exchange_order_id=None,
                trading_symbol=order_data.trading_symbol,
                transaction_type=order_data.transaction_type,
                order_type=order_data.order_type,
                product_type=order_data.product_type,
                quantity=order_data.quantity,
                filled_quantity=0,
                pending_quantity=0,
                price=order_data.price,
                average_price=Decimal("0.00"),
                order_status="REJECTED",
                rejection_reason=reason,
                updated_at=now,
                raw_response={"simulation_mode": mode, "reason": reason},
            )
            with self._lock:
                store["orders"][broker_order_id] = entry
            return OrderResponse(
                broker_order_id=broker_order_id,
                exchange_order_id=None,
                order_status="REJECTED",
                filled_quantity=0,
                pending_quantity=0,
                average_price=Decimal("0.00"),
                rejection_reason=reason,
                raw_response=entry.raw_response,
            )

        exchange_order_id = f"EXCH-{uuid.uuid4().hex[:10].upper()}"
        if mode == "OPEN":
            filled_qty = 0
            pending_qty = order_data.quantity
            status = "OPEN"
            avg_price = Decimal("0.00")
        elif mode == "PARTIAL" and order_data.quantity > 1:
            ratio = Decimal(str(self.configuration.get("partial_fill_ratio", "0.5")))
            filled_qty = max(1, min(order_data.quantity - 1, int(order_data.quantity * ratio)))
            pending_qty = order_data.quantity - filled_qty
            status = "PARTIAL"
            avg_price = fill_price
        else:
            filled_qty = order_data.quantity
            pending_qty = 0
            status = "COMPLETE"
            avg_price = fill_price

        raw = {
            "simulation_mode": mode,
            "broker_order_id": broker_order_id,
            "exchange_order_id": exchange_order_id,
            "status": status,
        }
        entry = OrderBookEntry(
            broker_order_id=broker_order_id,
            exchange_order_id=exchange_order_id,
            trading_symbol=order_data.trading_symbol,
            transaction_type=order_data.transaction_type,
            order_type=order_data.order_type,
            product_type=order_data.product_type,
            quantity=order_data.quantity,
            filled_quantity=filled_qty,
            pending_quantity=pending_qty,
            price=order_data.price,
            average_price=avg_price,
            order_status=status,
            updated_at=now,
            raw_response=raw,
        )

        with self._lock:
            store["orders"][broker_order_id] = entry
            if filled_qty > 0:
                trade_id = f"MOCKTRD-{uuid.uuid4().hex[:12].upper()}"
                trade = TradeBookEntry(
                    broker_order_id=broker_order_id,
                    broker_trade_id=trade_id,
                    trading_symbol=order_data.trading_symbol,
                    transaction_type=order_data.transaction_type,
                    fill_quantity=filled_qty,
                    fill_price=fill_price,
                    exchange_timestamp=now,
                    brokerage=Decimal("20.00"),
                    charges=Decimal("5.50"),
                    raw_response={"simulation_mode": mode, "trade_id": trade_id},
                )
                store["trades"].append(trade)
                self._record_fill_to_position(store, order_data, filled_qty, fill_price)

        return OrderResponse(
            broker_order_id=broker_order_id,
            exchange_order_id=exchange_order_id,
            order_status=status,
            filled_quantity=filled_qty,
            pending_quantity=pending_qty,
            average_price=avg_price,
            raw_response=raw,
        )

    def modify_order(self, order_id: str, order_data: dict[str, Any]) -> OrderResponse:
        store = self._get_store()
        now = datetime.now(timezone.utc)
        with self._lock:
            existing = store["orders"].get(order_id)
            if existing is None:
                return OrderResponse(
                    broker_order_id=order_id,
                    exchange_order_id=None,
                    order_status="REJECTED",
                    filled_quantity=0,
                    pending_quantity=0,
                    average_price=Decimal("0.00"),
                    rejection_reason="Order not found in mock order book.",
                )
            new_qty = int(order_data.get("quantity", existing.quantity))
            new_price = (
                Decimal(str(order_data["price"]))
                if order_data.get("price") is not None
                else existing.price
            )
            pending = max(0, new_qty - existing.filled_quantity)
            updated = OrderBookEntry(
                broker_order_id=existing.broker_order_id,
                exchange_order_id=existing.exchange_order_id,
                trading_symbol=existing.trading_symbol,
                transaction_type=existing.transaction_type,
                order_type=order_data.get("order_type", existing.order_type),
                product_type=existing.product_type,
                quantity=new_qty,
                filled_quantity=existing.filled_quantity,
                pending_quantity=pending,
                price=new_price,
                average_price=existing.average_price,
                order_status="COMPLETE" if pending == 0 else existing.order_status,
                updated_at=now,
                raw_response={"modified": True},
            )
            store["orders"][order_id] = updated
            return OrderResponse(
                broker_order_id=updated.broker_order_id,
                exchange_order_id=updated.exchange_order_id,
                order_status=updated.order_status,
                filled_quantity=updated.filled_quantity,
                pending_quantity=updated.pending_quantity,
                average_price=updated.average_price,
                raw_response=updated.raw_response,
            )

    def cancel_order(self, order_id: str) -> OrderResponse:
        store = self._get_store()
        now = datetime.now(timezone.utc)
        with self._lock:
            existing = store["orders"].get(order_id)
            if existing is None:
                return OrderResponse(
                    broker_order_id=order_id,
                    exchange_order_id=None,
                    order_status="REJECTED",
                    filled_quantity=0,
                    pending_quantity=0,
                    average_price=Decimal("0.00"),
                    rejection_reason="Order not found.",
                )
            if existing.order_status == "COMPLETE":
                return OrderResponse(
                    broker_order_id=existing.broker_order_id,
                    exchange_order_id=existing.exchange_order_id,
                    order_status="COMPLETE",
                    filled_quantity=existing.filled_quantity,
                    pending_quantity=0,
                    average_price=existing.average_price,
                    rejection_reason="Completed order cannot be cancelled.",
                )
            cancelled = OrderBookEntry(
                broker_order_id=existing.broker_order_id,
                exchange_order_id=existing.exchange_order_id,
                trading_symbol=existing.trading_symbol,
                transaction_type=existing.transaction_type,
                order_type=existing.order_type,
                product_type=existing.product_type,
                quantity=existing.quantity,
                filled_quantity=existing.filled_quantity,
                pending_quantity=0,
                price=existing.price,
                average_price=existing.average_price,
                order_status="CANCELLED",
                updated_at=now,
                raw_response={"cancelled": True},
            )
            store["orders"][order_id] = cancelled
            return OrderResponse(
                broker_order_id=cancelled.broker_order_id,
                exchange_order_id=cancelled.exchange_order_id,
                order_status="CANCELLED",
                filled_quantity=cancelled.filled_quantity,
                pending_quantity=0,
                average_price=cancelled.average_price,
                raw_response=cancelled.raw_response,
            )

    def get_order_book(self) -> list[OrderBookEntry]:
        store = self._get_store()
        with self._lock:
            return list(store["orders"].values())

    def get_trade_book(self) -> list[TradeBookEntry]:
        store = self._get_store()
        with self._lock:
            return list(store["trades"])
