"""Event-driven Kite equity exit logic. Only the mock runner binds a feed."""
from dataclasses import dataclass
from decimal import Decimal

from integrations.brokers.base import OrderRequest


@dataclass
class Exit:
    quantity: int
    state: str = "SUBMITTING"
    reference: str = ""


class KiteExits:
    """One instance per entry. Calls are serialized by the mock event source."""

    def __init__(self, adapter, entry, stop, target, tick):
        if (entry.product_type not in ("MIS", "CNC") or entry.exchange not in ("NSE", "BSE")
                or entry.order_session != "REGULAR" or entry.quantity < 1
                or entry.transaction_type not in ("BUY", "SELL")
                or (entry.product_type == "CNC" and entry.transaction_type != "BUY")):
            raise ValueError("Only regular equity MIS or long CNC is supported")
        self.long = entry.transaction_type == "BUY"
        self.low, self.high = (stop, target) if self.long else (target, stop)
        if (not all(isinstance(v, Decimal) and v.is_finite() and v > 0 for v in (stop, target, tick))
                or self.low >= self.high or stop % tick or target % tick
                or (entry.price is not None and not self.low < entry.price < self.high)):
            raise ValueError("Check absolute exit prices, trade direction and tick size")
        self.adapter, self.entry = adapter, entry
        self.stop, self.target = stop, target
        self.exits = []
        self.entry_id = None

    def submit(self):
        if self.entry_id is not None:
            raise ValueError("Entry already attempted")
        self.entry_id = "UNKNOWN"
        response = self.adapter.place_order(self.entry)
        if response.order_status == "REJECTED" or not response.broker_order_id:
            raise ValueError("Entry rejected or unconfirmed")
        self.entry_id = response.broker_order_id
        return response

    def on_fill(self, order_id, cumulative, last_price):
        if not order_id or order_id != self.entry_id or self.entry_id == "UNKNOWN":
            raise ValueError("Unmatched fill")
        if type(cumulative) is not int or not 0 <= cumulative <= self.entry.quantity:
            raise ValueError("Invalid fill quantity")
        delta = cumulative - sum(x.quantity for x in self.exits)
        if delta <= 0:
            return
        if not last_price.is_finite() or not self.low < last_price < self.high:
            raise ValueError("Exit already crossed. Check position immediately")
        e = self.entry
        child = Exit(delta)
        self.exits.append(child)
        try:
            if e.product_type == "CNC":
                child.reference = self.adapter.place_delivery_exit(e, delta, self.stop, self.target, last_price)
                child.state = "GTT_SUBMITTED"
            else:
                result = self.adapter.place_order(OrderRequest(
                    e.exchange, e.trading_symbol, e.broker_instrument_token,
                    "SELL" if self.long else "BUY", delta, order_type="SL-M",
                    product_type="MIS", trigger_price=self.stop,
                ))
                if result.order_status == "REJECTED" or not result.broker_order_id:
                    raise ValueError("Stop not confirmed")
                child.reference = result.broker_order_id
                child.state = "STOP_SUBMITTED"
        except Exception:
            child.state = "CHECK_BROKER"
            raise

    def on_stop_update(self, order_id, status, last_price):
        # Only change the original pending stop. Never create a competing exit.
        if self.entry.product_type != "MIS":
            return
        for child in self.exits:
            if not order_id or child.reference != order_id:
                continue
            if child.state in ("COMPLETE", "CANCELLED", "REJECTED"):
                continue
            if status in ("COMPLETE", "CANCELLED", "REJECTED"):
                child.state = status
            elif (child.state == "STOP_SUBMITTED" and status == "TRIGGER PENDING"
                  and last_price.is_finite() and last_price > 0
                  and (last_price >= self.target if self.long else last_price <= self.target)):
                child.state = "CHECK_BROKER"
                result = self.adapter.modify_order(order_id, {"order_type": "LIMIT", "price": str(self.target)})
                if result.broker_order_id != order_id or result.order_status == "REJECTED":
                    raise ValueError("Check target exit in Kite")
                child.state = "TARGET_SUBMITTED"
