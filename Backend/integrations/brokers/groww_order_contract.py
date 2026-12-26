"""Groww CASH limit-order contract for offline validation; no executable transport.

Official schema: https://groww.in/trade-api/docs/curl/orders and annexures.
An acknowledgement is not a fill. Reconciliation is scoped to a previously
reviewed order identity and must only be used with an authorized account session.
"""
import math
import re
from decimal import Decimal

from common.exceptions import BrokerIntegrationError
from integrations.brokers.base import OrderBookEntry, OrderResponse, TradeBookEntry
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown, _date, _tag
from integrations.brokers.hosted_portfolio import _number, _quantity, _symbol, _rows


def preview_limit_payload(order):
    if (
        order.exchange not in {"NSE", "BSE"} or order.product_type not in {"CNC", "MIS"}
        or order.transaction_type not in {"BUY", "SELL"}
        or order.order_type != "LIMIT" or order.order_session != "REGULAR"
        or order.trigger_price is not None or order.simulation_mode is not None
        or type(order.quantity) is not int or not 0 < order.quantity <= 2147483647
        or not isinstance(order.price, Decimal) or not order.price.is_finite()
        or order.price <= 0 or not math.isfinite(float(order.price)) or float(order.price) <= 0
        or not isinstance(order.trading_symbol, str) or not re.fullmatch(r"[A-Za-z0-9&._-]{1,100}", order.trading_symbol)
        or not isinstance(order.broker_instrument_token, str) or not order.broker_instrument_token.strip()
        or not isinstance(order.order_tag, str) or not order.order_tag.strip()
    ):
        raise BrokerOperationNotSupportedError(message="Groww preview requires a mapped regular day equity limit order.")
    return {"trading_symbol": order.trading_symbol, "quantity": order.quantity,
            "price": float(order.price), "trigger_price": 0, "validity": "DAY",
            "exchange": order.exchange, "segment": "CASH", "product": order.product_type,
            "order_type": "LIMIT", "transaction_type": order.transaction_type,
            "order_reference_id": _tag(order.order_tag)}


def _invalid():
    return BrokerIntegrationError(message="Groww returned inconsistent order data. Verify the broker order and trade book.")


def _payload(body):
    if not isinstance(body, dict) or body.get("status") != "SUCCESS" or not isinstance(body.get("payload"), dict):
        raise _invalid()
    return body["payload"]


def normalize_order_ack(body, order):
    expected = preview_limit_payload(order)
    try:
        row = _payload(body)
        broker_id = _symbol(row, "groww_order_id")
        if len(broker_id) > 100 or row.get("order_reference_id") != expected["order_reference_id"]:
            raise _invalid()
    except BrokerIntegrationError:
        raise BrokerOrderSubmissionUnknown() from None
    return OrderResponse(broker_id, None, "PENDING", 0, order.quantity, Decimal(0))


def _assert_identity(row, expected, broker_order_id):
    if not broker_order_id or row.get("groww_order_id") != broker_order_id:
        raise _invalid()
    for key in ("trading_symbol", "exchange", "segment", "product", "transaction_type"):
        if row.get(key) != expected[key]:
            raise _invalid()


def reconcile_order_detail(body, order, broker_order_id):
    expected = preview_limit_payload(order)
    row = _payload(body)
    _assert_identity(row, expected, broker_order_id)
    if (row.get("order_reference_id") != expected["order_reference_id"] or row.get("order_type") != "LIMIT"
            or row.get("validity") != "DAY" or _number(row, "price") != order.price):
        raise _invalid()
    qty, filled, remaining = (_quantity(row, k) for k in ("quantity", "filled_quantity", "remaining_quantity"))
    avg = _number(row, "average_fill_price")
    if (qty != order.quantity or min(filled, remaining, avg) < 0 or filled + remaining > qty
            or (filled > 0 and avg <= 0) or (not filled and avg != 0)):
        raise _invalid()
    state = row.get("order_status")
    if state in {"COMPLETED", "EXECUTED", "DELIVERY_AWAITED"} and filled == qty and remaining == 0:
        status = "COMPLETE"
    elif state in {"REJECTED", "FAILED"} and not filled:
        status, remaining = "REJECTED", 0
    elif state == "CANCELLED" and filled < qty:
        status, remaining = "CANCELLED", 0
    elif state in {"NEW", "ACKED", "APPROVED", "OPEN", "CANCELLATION_REQUESTED", "MODIFICATION_REQUESTED"} and filled + remaining == qty and remaining > 0:
        status = "PARTIAL" if filled else ("OPEN" if state == "OPEN" else "PENDING")
    else:
        raise _invalid()
    return OrderBookEntry(broker_order_id, None, order.trading_symbol, order.transaction_type, "LIMIT",
        order.product_type, qty, filled, remaining, order.price, avg, status,
        rejection_reason="Broker rejected this order. Check its order book." if status == "REJECTED" else "")


def reconcile_trade_page(body, order, broker_order_id):
    expected = preview_limit_payload(order)
    entries, seen, total = [], set(), 0
    for row in _rows(_payload(body).get("trade_list")):
        _assert_identity(row, expected, broker_order_id)
        trade_id = _symbol(row, "groww_trade_id")
        qty, price = _quantity(row, "quantity"), _number(row, "price")
        if (row.get("trade_status") not in {"COMPLETED", "EXECUTED"} or trade_id in seen
                or len(trade_id) > 100 or qty <= 0 or price <= 0 or total + qty > order.quantity):
            raise _invalid()
        seen.add(trade_id)
        total += qty
        entries.append(TradeBookEntry(broker_order_id, trade_id, order.trading_symbol,
            order.transaction_type, qty, price, _date(row.get("trade_date_time"))))
    return entries
