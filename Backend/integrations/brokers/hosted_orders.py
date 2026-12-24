"""Limit-order transport for operator-approved accounts; disabled by default."""
import hashlib
import re
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import requests

from common.exceptions import BrokerIntegrationError
from integrations.brokers.base import OrderBookEntry, OrderResponse, TradeBookEntry
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.hosted_portfolio import _number, _quantity, _rows, _symbol


class BrokerOrderSubmissionUnknown(BrokerIntegrationError):
    default_code = "BROKER_ORDER_SUBMISSION_UNKNOWN"
    default_message = "Order status is unconfirmed. Check the broker order book before attempting again."


def _post_once(url, *, headers, body):
    try:
        response = requests.post(url, headers=headers, json=body, timeout=10, allow_redirects=False)
        if response.status_code >= 500 or 300 <= response.status_code < 400 or response.status_code == 408:
            raise BrokerOrderSubmissionUnknown()
        if not 200 <= response.status_code < 300:
            raise BrokerIntegrationError(message="The broker did not accept the order request.")
        data = response.json()
        if not isinstance(data, dict):
            raise BrokerOrderSubmissionUnknown()
        return data
    except (requests.RequestException, ValueError):
        raise BrokerOrderSubmissionUnknown() from None


def _ack(order_id, order):
    if not isinstance(order_id, str) or not order_id or len(order_id) > 100:
        raise BrokerOrderSubmissionUnknown()
    return OrderResponse(
        broker_order_id=order_id, exchange_order_id=None, order_status="PENDING",
        filled_quantity=0, pending_quantity=order.quantity, average_price=Decimal(0),
    )


def _tag(value):
    return "WI" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _status(value, filled, qty):
    status = str(value).strip().lower()
    if status in {"rejected", "failed"}:
        return "REJECTED"
    if status in {"cancelled", "canceled"}:
        return "CANCELLED"
    if qty > 0 and filled == qty:
        return "COMPLETE"
    if filled > 0:
        return "PARTIAL"
    return "OPEN" if status in {"open", "trigger pending"} else "PENDING"


def _date(value):
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            try:
                parsed = datetime.strptime(value, "%d-%b-%Y %H:%M:%S")
            except ValueError:
                try:
                    parsed = datetime.strptime(value, "%H:%M:%S %d-%m-%Y")
                except ValueError:
                    parsed = None
        if parsed is not None:
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
    raise BrokerIntegrationError(message="The broker trade book is missing a usable execution timestamp.")


def _order_book(row, *, provider):
    upstox = provider == "UPSTOX"
    qty = _quantity(row, "quantity")
    filled = _quantity(row, "filled_quantity" if upstox else "filledshares")
    state = _status(row.get("status" if upstox else "orderstatus"), filled, qty)
    return OrderBookEntry(
        broker_order_id=_symbol(row, "order_id" if upstox else "orderid"),
        exchange_order_id=row.get("exchange_order_id" if upstox else "exchangeorderid") or None,
        trading_symbol=_symbol(row, "trading_symbol" if upstox else "tradingsymbol"),
        transaction_type=_symbol(row, "transaction_type" if upstox else "transactiontype"),
        order_type=_symbol(row, "order_type" if upstox else "ordertype"),
        product_type=_symbol(row, "product" if upstox else "producttype"),
        quantity=qty, filled_quantity=filled,
        pending_quantity=_quantity(row, "pending_quantity" if upstox else "unfilledshares", default=max(0, qty - filled)),
        price=_number(row, "price", default=0),
        average_price=_number(row, "average_price" if upstox else "averageprice", default=0),
        order_status=state,
        rejection_reason="The broker rejected this order. Check the broker order book." if state == "REJECTED" else "",
    )


def _trade_book(row, *, provider):
    upstox = provider == "UPSTOX"
    return TradeBookEntry(
        broker_order_id=_symbol(row, "order_id" if upstox else "orderid"),
        broker_trade_id=_symbol(row, "trade_id" if upstox else "fillid"),
        trading_symbol=_symbol(row, "trading_symbol" if upstox else "tradingsymbol"),
        transaction_type=_symbol(row, "transaction_type" if upstox else "transactiontype"),
        fill_quantity=_quantity(row, "quantity" if upstox else "fillsize"),
        fill_price=_number(row, "average_price" if upstox else "fillprice"),
        exchange_timestamp=_date(row.get("exchange_timestamp" if upstox else "filltime")),
    )


class HostedOrders:
    # The deployment operator adds only accounts approved for this platform
    # and its broker-registered egress. Empty by default and never user writable.
    requires_broker_instrument_mapping = True
    _approved_to_submit = False

    @classmethod
    def _approved_accounts(cls):
        return {item.strip() for item in cls._setting("APPROVED_ORDER_ACCOUNT_IDS").split(",")
                if item.strip().isdecimal()}

    @classmethod
    def orders_enabled_for(cls, account):
        if account.broker.broker_code == "UPSTOX" and (account.metadata or {}).get("personal_upstox_local") is True:
            return False
        return (
            str(account.id) in cls._approved_accounts()
            and account.broker.is_active and account.broker.supports_orders
            and account.is_usable and cls.is_configured()
        )

    def bind_order_account(self, account):
        self._approved_to_submit = self.orders_enabled_for(account)

    def _validate_order(self, order):
        if not self._approved_to_submit:
            raise BrokerOperationNotSupportedError(message="Order placement is not enabled for this broker account.")
        if (
            order.order_type != "LIMIT" or order.price is None or not order.price.is_finite()
            or order.price <= 0 or order.transaction_type not in {"BUY", "SELL"}
            or not 0 < order.quantity <= 2147483647 or order.product_type not in {"CNC", "MIS", "NRML"}
            or order.simulation_mode is not None or not order.order_tag or not order.trading_symbol
        ):
            raise BrokerOperationNotSupportedError(message="This integration requires a valid day limit order.")


class UpstoxOrders(HostedOrders):
    def place_order(self, order):
        self._validate_order(order)
        segments = {"NSE": "NSE_EQ", "BSE": "BSE_EQ", "NFO": "NSE_FO",
                    "BFO": "BSE_FO", "CDS": "NSE_CD", "MCX": "MCX_FO"}
        prefix, separator, key = order.broker_instrument_token.partition("|")
        if not separator or not re.fullmatch(r"[A-Za-z0-9]+", key) or prefix != segments.get(order.exchange):
            raise BrokerOperationNotSupportedError(message="A valid Upstox instrument mapping is required.")
        body = {
            "quantity": order.quantity, "product": "I" if order.product_type == "MIS" else "D",
            "validity": "DAY", "price": float(order.price), "tag": _tag(order.order_tag),
            "instrument_token": order.broker_instrument_token, "order_type": "LIMIT",
            "transaction_type": order.transaction_type, "disclosed_quantity": 0,
            "trigger_price": 0, "is_amo": False, "slice": False,
        }
        result = _post_once("https://api-hft.upstox.com/v3/order/place", headers=self._bearer(), body=body)
        if result.get("status") == "error":
            raise BrokerIntegrationError(message="Upstox rejected the order. Check the broker order book.")
        data = result.get("data")
        ids = data.get("order_ids") if isinstance(data, dict) else None
        if result.get("status") != "success" or not isinstance(ids, list) or len(ids) != 1:
            raise BrokerOrderSubmissionUnknown()
        return _ack(ids[0], order)

    def get_order_book(self):
        return [_order_book(row, provider=self.broker_code) for row in _rows(self._upstox_data("/v2/order/retrieve-all"))]

    def get_trade_book(self):
        return [_trade_book(row, provider=self.broker_code) for row in _rows(self._upstox_data("/v2/order/trades/get-trades-for-day"))]


class AngelOneOrders(HostedOrders):
    def place_order(self, order):
        self._validate_order(order)
        if not re.fullmatch(r"[0-9]+", order.broker_instrument_token) or order.exchange not in {
            "NSE", "BSE", "NFO", "BFO", "MCX",
        }:
            raise BrokerOperationNotSupportedError(message="A valid Angel One symbol mapping is required.")
        body = {
            "variety": "NORMAL", "tradingsymbol": order.trading_symbol, "symboltoken": order.broker_instrument_token,
            "transactiontype": order.transaction_type, "exchange": order.exchange, "ordertype": "LIMIT",
            "producttype": {"CNC": "DELIVERY", "MIS": "INTRADAY", "NRML": "CARRYFORWARD"}[order.product_type],
            "duration": "DAY", "price": format(order.price, "f"), "quantity": str(order.quantity),
            "ordertag": _tag(order.order_tag), "squareoff": "0", "stoploss": "0",
        }
        result = _post_once(
            "https://apiconnect.angelone.in/rest/secure/angelbroking/order/v1/placeOrder",
            headers=self._angel_headers(), body=body,
        )
        if result.get("status") in (False, "false"):
            raise BrokerIntegrationError(message="Angel One rejected the order. Check the broker order book.")
        data = result.get("data")
        if result.get("status") not in (True, "true") or not isinstance(data, dict):
            raise BrokerOrderSubmissionUnknown()
        return _ack(data.get("orderid"), order)

    def get_order_book(self):
        data = self._angel_data("/order/v1/getOrderBook")
        return [_order_book(row, provider=self.broker_code) for row in _rows(data if data is not None else [])]

    def get_trade_book(self):
        data = self._angel_data("/order/v1/getTradeBook")
        return [_trade_book(row, provider=self.broker_code) for row in _rows(data if data is not None else [])]
