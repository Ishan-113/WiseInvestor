"""Network-free preparation and coherent receipt fixtures for Groww equity limits.

This is not an executable broker transport. No credentials, session, catalog
activation, or order endpoint is accepted here. The provider/broker approval
and authorized tenant transport remain separate prerequisites.
"""
from dataclasses import dataclass

from common.exceptions import BrokerIntegrationError
from integrations.brokers.base import OrderBookEntry, OrderRequest, OrderResponse, TradeBookEntry
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown
from integrations.brokers.groww_order_contract import (
    normalize_order_ack, preview_limit_payload, reconcile_order_detail, reconcile_trade_page,
)


@dataclass(frozen=True)
class GrowwFixtureReceipt:
    order: OrderBookEntry
    trades: tuple[TradeBookEntry, ...]


@dataclass(frozen=True)
class PreparedGrowwFixtureOrder:
    order: OrderRequest

    def __post_init__(self):
        # Validate the order once at construction; the immutable order and its
        # stable reference are used again for every receipt check.
        preview_limit_payload(self.order)

    def request_body(self) -> dict:
        """Return a fresh payload for a test fixture; never transmit it."""
        return preview_limit_payload(self.order)

    def acknowledge_fixture(self, ack_body) -> OrderResponse:
        """Validate one synthetic acknowledgment; never treat it as a fill."""
        return normalize_order_ack(ack_body, self.order)

    def reconcile_fixture(self, ack_body, detail_body, trade_page_bodies) -> GrowwFixtureReceipt:
        """Check coherent receipt fixtures for just this reviewed order identity.

        Existing per-page validation guards identity, quantities and statuses.
        A complete snapshot additionally requires distinct trade IDs across
        all pages and a total consistent with the cumulative filled quantity.
        An inconsistent or incomplete snapshot is never interpreted as a fill.
        """
        ack = self.acknowledge_fixture(ack_body)
        detail = reconcile_order_detail(detail_body, self.order, ack.broker_order_id)
        trades = []
        seen = set()
        total = 0
        for page in trade_page_bodies:
            for trade in reconcile_trade_page(page, self.order, ack.broker_order_id):
                if trade.broker_trade_id in seen:
                    raise BrokerIntegrationError(message="Duplicate Groww fixture fill across pages.")
                seen.add(trade.broker_trade_id)
                total += trade.fill_quantity
                if total > detail.filled_quantity:
                    raise BrokerIntegrationError(message="Groww fixture fills exceed order detail.")
                trades.append(trade)
        if total != detail.filled_quantity:
            raise BrokerIntegrationError(message="Groww fixture pages do not match order detail.")
        return GrowwFixtureReceipt(order=detail, trades=tuple(trades))


    def recover_fixture(self, lookup_body, detail_body, trade_page_bodies) -> GrowwFixtureReceipt:
        """Resolve a lost acknowledgment from read-only reference lookup fixtures.

        Groww's order status-by-reference response supplies a candidate broker
        order ID, reference, status and filled quantity. It is not an
        idempotency guarantee or proof that a missing lookup means no order.
        Only coherent detail and complete trade fixtures support recovery.
        Mismatch, stale snapshots or absence remain submission-unknown; this
        function never sends, retries, or authorizes another create.
        """
        try:
            # Reference lookup uses the same envelope and reference fields as
            # an ack, but only provides the candidate identity for validation.
            self.acknowledge_fixture(lookup_body)
            candidate = lookup_body["payload"]
            filled = candidate.get("filled_quantity")
            if type(filled) is not int or not 0 <= filled <= self.order.quantity:
                raise BrokerOrderSubmissionUnknown()
            receipt = self.reconcile_fixture(lookup_body, detail_body, trade_page_bodies)
            if (filled != receipt.order.filled_quantity
                    or candidate.get("order_status") != detail_body["payload"].get("order_status")):
                raise BrokerOrderSubmissionUnknown()
            return receipt
        except BrokerIntegrationError:
            # Even a malformed/not-found lookup or incomplete receipt does not
            # prove a create was rejected. Preserve uncertainty.
            raise BrokerOrderSubmissionUnknown() from None


def prepare_fixture_order(order: OrderRequest) -> PreparedGrowwFixtureOrder:
    """Construct an offline validated representation of an explicit order."""
    return PreparedGrowwFixtureOrder(order)
