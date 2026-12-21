"""Offline broker transport. No session, credentials, account writes or network."""
from contextlib import nullcontext
from decimal import Decimal
import json

from apps.recommendations.models import equity_product
from integrations.brokers.base import OrderRequest
from integrations.brokers.zerodha import ZerodhaBrokerAdapter
from integrations.brokers.zerodha_client import ZerodhaKiteClient
from .kite_exits import KiteExits


class ReplayClient(ZerodhaKiteClient):
    def __init__(self):
        self.requests = []

    def _request(self, method, path, *, data, access_token):
        self.requests.append((method, path, data))
        if method == "POST" and path == "/gtt/triggers":
            return {"trigger_id": len(self.requests)}
        if method == "POST" and path == "/orders/regular":
            return {"order_id": f"mock-{len(self.requests)}"}
        if method == "PUT" and path.startswith("/orders/regular/mock-"):
            return {"order_id": path.split("/")[-1]}
        raise ValueError("Unsupported replay operation")


class ReplayAdapter(ZerodhaBrokerAdapter):
    def __init__(self, quotes=()):
        self.quotes = quotes
        self.results = []
        super().__init__(access_token="offline")
        self.client = ReplayClient()

    def get_trade_book(self):
        return []

    def submit_mock_leg(self, entry, leg):
        if not entry.price or leg.instrument.instrument_type != "EQ":
            raise ValueError("Mock dispatch needs an equity limit price")
        result = simulate(self, entry, Decimal(leg.leg_snapshot["stop_loss_price"]),
                          Decimal(leg.leg_snapshot["target_price"]), leg.instrument.tick_size,
                          entry.price, self.quotes)
        self.results.append(result)
        from integrations.brokers.base import OrderResponse
        return OrderResponse(result["entry_id"], None, "COMPLETE", entry.quantity, 0, entry.price,
                             raw_response={"mode": "MOCK", "exit": result["exit"]})

    def _order_client(self):
        return nullcontext(self.client)


def replay(leg, fill, quotes):
    inst = leg.instrument
    if inst.instrument_type != "EQ" or not leg.stop_loss_price or not leg.target_price:
        raise ValueError("An equity leg with absolute stop and target prices is required")
    if not fill or not fill.is_finite() or fill <= 0 or (leg.entry_price_min and fill < leg.entry_price_min) or (
            leg.entry_price_max and fill > leg.entry_price_max):
        raise ValueError("Mock fill outside the entry range")
    product = equity_product(leg.product_type, inst, leg.recommendation.validity)
    entry = OrderRequest(inst.exchange.exchange_code, inst.trading_symbol, inst.instrument_token,
                         leg.transaction_type, leg.recommended_quantity, product_type=product,
                         order_type="LIMIT", price=fill)
    return simulate(ReplayAdapter(), entry, leg.stop_loss_price, leg.target_price, inst.tick_size, fill, quotes)


def simulate(adapter, entry, stop, target, tick, fill, quotes):
    if type(adapter) is not ReplayAdapter:
        raise ValueError("Offline adapter required")
    product = entry.product_type
    plan = KiteExits(adapter, entry, stop, target, tick)
    response = plan.submit()
    plan.on_fill(response.broker_order_id, entry.quantity, fill)
    child = plan.exits[0]
    reason, price = "OPEN", None
    for quote in quotes:
        if not quote.is_finite() or quote <= 0:
            raise ValueError("Invalid quote")
        if plan.low < quote < plan.high:
            continue
        stop_hit = quote <= plan.stop if plan.long else quote >= plan.stop
        reason = "STOP" if stop_hit else "TARGET"
        if product == "MIS":
            plan.on_stop_update(child.reference, "TRIGGER PENDING", quote)
            if not stop_hit and child.state != "TARGET_SUBMITTED":
                raise ValueError("Target was not submitted")
            plan.on_stop_update(child.reference, "COMPLETE", quote)
            price = quote
        else:
            # A GTT sell limit below the market can fill. A gap below its limit may strand it.
            payload = adapter.client.requests[-1][2]
            limit = Decimal(str(json.loads(payload["orders"])[0 if stop_hit else 1]["price"]))
            if quote < limit:
                reason = "TRIGGERED_UNFILLED"
            else:
                price = quote
        break
    return {"mode": "MOCK", "entry_id": response.broker_order_id, "product": product, "quantity": entry.quantity,
            "exit": reason, "fill": price, "requests": adapter.client.requests}


def preview(leg):
    from decimal import InvalidOperation
    symbol = leg.instrument.trading_symbol
    fill = leg.entry_price_min or leg.entry_price_max
    if not fill:
        return f"{symbol}: Set an entry price before testing."
    try:
        stop = replay(leg, fill, [leg.stop_loss_price])
        target = replay(leg, fill, [leg.target_price])
    except (ValueError, InvalidOperation):
        return f"{symbol}: Check the equity product, entry, stop, target and tick size."
    if stop["exit"] != "STOP" or target["exit"] != "TARGET":
        return f"{symbol}: Exit test incomplete."
    return (f"{symbol} · {stop['product']} · {stop['quantity']} shares at ₹{fill:.2f}\n"
            f"Stop Loss filled at ₹{stop['fill']:.2f}\nTake Profit filled at ₹{target['fill']:.2f}")
