"""Offline AliceBlue ANT equity-order contract preparation, NOT an executable adapter.

No HTTP transport, credentials, routing, settings flag, factory entry, or order
submission path exists here. A matching payload/response fixture is NOT broker
acceptance. Wire only after approved vendor SSO, account consent/entitlement,
verified member route and durable user-confirmed submission are reviewed.
See https://ant.aliceblueonline.com/productdocumentation/orders%20Management/
and https://ant.aliceblueonline.com/productdocumentation/Appendix/.
"""
import math
import re
from decimal import Decimal, InvalidOperation

from common.exceptions import BrokerIntegrationError
from integrations.brokers.base import OrderBookEntry, OrderResponse, TradeBookEntry
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown, _date, _tag


_PRODUCTS = {"CNC": "LONGTERM", "MIS": "INTRADAY"}
_PRODUCT_CODES = {value: key for key, value in _PRODUCTS.items()}


def preview_limit_payload(order):
    """Translate one regular day equity limit preview, never send it."""
    if (
        order.exchange not in {"NSE", "BSE"} or order.product_type not in _PRODUCTS
        or order.transaction_type not in {"BUY", "SELL"}
        or order.order_type != "LIMIT" or order.order_session != "REGULAR"
        or order.simulation_mode is not None or order.trigger_price is not None
        or type(order.quantity) is not int or not 0 < order.quantity <= 2147483647
        or not isinstance(order.price, Decimal) or not order.price.is_finite()
        or order.price <= 0 or not math.isfinite(float(order.price)) or float(order.price) <= 0
        or not isinstance(order.broker_instrument_token, str)
        or not re.fullmatch(r"[1-9][0-9]{0,19}", order.broker_instrument_token)
        or not isinstance(order.order_tag, str) or not order.order_tag.strip()
        or not isinstance(order.trading_symbol, str) or not order.trading_symbol.strip()
    ):
        raise BrokerOperationNotSupportedError(message="AliceBlue preview supports regular day equity limit orders with an explicit instrument mapping.")
    # The ANT place-order format takes a list even for one order. Appendix
    # specifies LONGTERM and INTRADAY; unsupported NRML is not silently mapped.
    return [{
        "exchange": order.exchange,
        "instrumentId": order.broker_instrument_token,
        "transactionType": order.transaction_type,
        "quantity": order.quantity,
        "product": _PRODUCTS[order.product_type],
        "orderComplexity": "REGULAR",
        "orderType": "LIMIT",
        "validity": "DAY",
        "price": float(order.price),
        "slTriggerPrice": 0,
        "disclosedQuantity": 0,
        "orderTag": _tag(order.order_tag),
    }]


def _rows(body):
    if not isinstance(body, dict) or body.get("status") != "Ok":
        raise _invalid()
    rows = body.get("result")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise _invalid()
    return rows


def _invalid():
    return BrokerIntegrationError(message="AliceBlue order response is incomplete or inconsistent. Verify the broker's order book.")


def _text(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > 100:
        raise _invalid()
    return value.strip()


def _number(row, key):
    try:
        value = Decimal(str(row.get(key)))
    except (InvalidOperation, ValueError):
        raise _invalid() from None
    if not value.is_finite() or value < 0:
        raise _invalid()
    return value


def _quantity(row, key):
    value = _number(row, key)
    if value != value.to_integral_value():
        raise _invalid()
    return int(value)


def normalize_order_ack(body, order):
    """A uniquely acknowledged order number isn't a fill confirmation."""
    try:
        rows = _rows(body)
        if len(rows) != 1:
            raise _invalid()
        order_id = _text(rows[0], "brokerOrderId")
    except BrokerIntegrationError:
        raise BrokerOrderSubmissionUnknown() from None
    return OrderResponse(order_id, None, "PENDING", 0, order.quantity, Decimal(0))


def _assert_account(row, expected_client):
    if not expected_client or _text(row, "clientId") != expected_client:
        raise _invalid()


def _direction(row):
    side = _text(row, "transactionType")
    if side not in {"BUY", "SELL"}:
        raise _invalid()
    return side


def _order_entry(row, client):
    _assert_account(row, client)
    qty, filled = _quantity(row, "quantity"), _quantity(row, "filledQuantity")
    pending, cancelled = _quantity(row, "pendingQuantity"), _quantity(row, "cancelledQuantity")
    avg = _number(row, "averageTradedPrice")
    state = _text(row, "orderStatus").upper()
    if (qty <= 0 or filled + pending + cancelled > qty or (filled > 0 and avg <= 0)
            or (not filled and avg != 0)):
        raise _invalid()
    if state == "COMPLETE":
        if filled != qty or pending or cancelled:
            raise _invalid()
    elif state == "REJECTED":
        if filled or pending:
            raise _invalid()
    elif state == "CANCELLED":
        if pending or filled + cancelled != qty or not cancelled:
            raise _invalid()
    elif state in {"OPEN", "PENDING"}:
        if filled + pending + cancelled != qty or not pending or cancelled:
            raise _invalid()
        if filled:
            state = "PARTIAL"
    else:
        # Unknown broker status is never converted into a guessed fill/state.
        raise _invalid()
    product = _text(row, "product")
    if product not in _PRODUCT_CODES:
        raise _invalid()
    return OrderBookEntry(
        broker_order_id=_text(row, "brokerOrderId"),
        exchange_order_id=row.get("exchangeOrderId") or None,
        trading_symbol=_text(row, "tradingSymbol"), transaction_type=_direction(row),
        order_type=_text(row, "orderType"), product_type=_PRODUCT_CODES[product],
        quantity=qty, filled_quantity=filled, pending_quantity=pending,
        price=_number(row, "price"), average_price=avg, order_status=state,
        rejection_reason="Broker rejected this order. Check its order book." if state == "REJECTED" else "",
    )


def reconcile_order_book(body, expected_client):
    """Normalize account-bound fixture rows; fail closed on duplicates."""
    entries, seen = [], set()
    for row in _rows(body):
        entry = _order_entry(row, expected_client)
        if entry.broker_order_id in seen:
            raise _invalid()
        seen.add(entry.broker_order_id)
        entries.append(entry)
    return entries


def reconcile_trade_book(body, expected_client):
    """Only documented executions with fill ID, price, quantity and timestamp."""
    entries, seen = [], set()
    for row in _rows(body):
        _assert_account(row, expected_client)
        order_id, trade_id = _text(row, "brokerOrderId"), _text(row, "exchangeTradeId")
        qty, price = _quantity(row, "filledQuantity"), _number(row, "tradedPrice")
        if qty <= 0 or price <= 0 or (order_id, trade_id) in seen:
            raise _invalid()
        seen.add((order_id, trade_id))
        entries.append(TradeBookEntry(
            broker_order_id=order_id, broker_trade_id=trade_id,
            trading_symbol=_text(row, "tradingSymbol"), transaction_type=_direction(row),
            fill_quantity=qty, fill_price=price, exchange_timestamp=_date(row.get("fillTimestamp")),
        ))
    return entries
