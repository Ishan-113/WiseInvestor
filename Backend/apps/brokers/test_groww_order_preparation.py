from dataclasses import replace
from decimal import Decimal
from importlib.util import find_spec
from unittest import TestCase
from unittest.mock import Mock, patch

from common.exceptions import BrokerIntegrationError
from integrations.brokers.base import OrderRequest
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown


class GrowwOrderPreparationTests(TestCase):
    def setUp(self):
        self.order = OrderRequest(
            exchange="NSE", trading_symbol="FIXTURE", broker_instrument_token="NSE-FIXTURE",
            transaction_type="BUY", quantity=5, order_type="LIMIT", product_type="CNC",
            price=Decimal("10.25"), order_tag="fixture-confirmed-intent",
        )

    def prepared(self, order=None):
        self.assertIsNotNone(find_spec("integrations.brokers.groww_order_preparation"))
        from integrations.brokers.groww_order_preparation import prepare_fixture_order

        return prepare_fixture_order(order or self.order)

    @staticmethod
    def envelope(payload):
        return {"status": "SUCCESS", "payload": payload}

    def acknowledge(self, prepared):
        return self.envelope({
            "groww_order_id": "fixture-order",
            "order_reference_id": prepared.request_body()["order_reference_id"],
            "order_status": "OPEN",
        })

    def detail(self, prepared, filled=3, state="OPEN"):
        return self.envelope({
            **prepared.request_body(), "groww_order_id": "fixture-order",
            "order_status": state, "filled_quantity": filled,
            "remaining_quantity": 5 - filled,
            "average_fill_price": "10.20" if filled else "0",
        })

    def page(self, trade_id, qty=1, broker_id="fixture-order"):
        return self.envelope({"trade_list": [{
            "groww_order_id": broker_id, "groww_trade_id": trade_id,
            "trading_symbol": "FIXTURE", "transaction_type": "BUY", "exchange": "NSE",
            "segment": "CASH", "product": "CNC", "quantity": qty, "price": "10.20",
            "trade_status": "COMPLETED", "trade_date_time": "2026-12-01T09:30:00+05:30",
        }]})

    @patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected network"))
    def test_complete_network_free_workflow(self, network):
        prepared = self.prepared()
        body = prepared.request_body()
        fixture_transport = Mock(return_value=self.acknowledge(prepared))
        ack_body = fixture_transport(body)
        ack = prepared.acknowledge_fixture(ack_body)
        self.assertEqual((ack.order_status, ack.filled_quantity, ack.pending_quantity),
                         ("PENDING", 0, 5))
        receipt = prepared.reconcile_fixture(
            ack_body, self.detail(prepared), [self.page("fixture-fill-1", 2), self.page("fixture-fill-2")])
        self.assertEqual(receipt.order.order_status, "PARTIAL")
        self.assertEqual(receipt.order.filled_quantity, 3)
        self.assertEqual([entry.broker_trade_id for entry in receipt.trades],
                         ["fixture-fill-1", "fixture-fill-2"])
        self.assertEqual(sum(entry.fill_quantity for entry in receipt.trades), 3)
        fixture_transport.assert_called_once_with(body)
        network.assert_not_called()
        body["quantity"] = 999
        self.assertEqual(prepared.request_body()["quantity"], 5)

    def test_cross_page_duplicate_and_inconsistent_fill_total_fail(self):
        prepared = self.prepared()
        ack = self.acknowledge(prepared)
        detail = self.detail(prepared)
        for pages in (
            [self.page("same", 2), self.page("same")],
            [self.page("one", 2)],
            [self.page("one", 2), self.page("two", 2)],
            [self.page("one", 2), self.page("foreign", broker_id="other-order")],
        ):
            with self.subTest(pages=pages), self.assertRaises(BrokerIntegrationError):
                prepared.reconcile_fixture(ack, detail, pages)

    def test_wrong_ack_reference_and_no_fill(self):
        prepared = self.prepared()
        bad_ack = self.acknowledge(prepared)
        bad_ack["payload"]["order_reference_id"] = "different-ref"
        with self.assertRaises(BrokerOrderSubmissionUnknown):
            prepared.reconcile_fixture(bad_ack, self.detail(prepared, filled=0), [])
        zero = prepared.reconcile_fixture(
            self.acknowledge(prepared), self.detail(prepared, filled=0), [])
        self.assertEqual((zero.order.order_status, zero.trades), ("OPEN", ()))

    def test_invalid_order_rejected_before_fixture_receipt(self):
        with self.assertRaises(BrokerOperationNotSupportedError):
            self.prepared(replace(self.order, order_type="MARKET"))

    def lookup(self, prepared, filled=3, **changes):
        return self.envelope({
            "groww_order_id": "fixture-order",
            "order_reference_id": prepared.request_body()["order_reference_id"],
            "order_status": "OPEN", "filled_quantity": filled, **changes,
        })

    @patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected network"))
    def test_lost_ack_recovered_with_exact_ref_and_matching_detail(self, network):
        prepared = self.prepared()
        create = Mock(side_effect=TimeoutError("Synthetic lost acknowledgment"))
        with self.assertRaises(TimeoutError):
            create(prepared.request_body())
        lookup = Mock(return_value=self.lookup(prepared))
        lookup_body = lookup(prepared.request_body()["order_reference_id"])
        receipt = prepared.recover_fixture(
            lookup_body, self.detail(prepared), [self.page("fill-a", 2), self.page("fill-b")],
        )
        self.assertEqual(receipt.order.broker_order_id, "fixture-order")
        self.assertEqual(receipt.order.order_status, "PARTIAL")
        self.assertEqual(receipt.order.filled_quantity, 3)
        create.assert_called_once()
        lookup.assert_called_once_with(prepared.request_body()["order_reference_id"])
        network.assert_not_called()

    def test_recovery_wrong_reference_or_inconsistent_quantity_stays_unknown(self):
        prepared = self.prepared()
        detail = self.detail(prepared)
        pages = [self.page("fill-a", 2), self.page("fill-b")]
        for bad_lookup in (
            self.lookup(prepared, order_reference_id="wrong-ref"),
            self.lookup(prepared, filled=-1), self.lookup(prepared, filled=6),
            self.lookup(prepared, filled=True), self.lookup(prepared, filled=2),
            self.lookup(prepared, order_status="COMPLETED"),
            self.lookup(prepared, groww_order_id="different-order"),
            {"status": "FAILURE"},
        ):
            with self.subTest(lookup=bad_lookup), self.assertRaises(BrokerOrderSubmissionUnknown):
                prepared.recover_fixture(bad_lookup, detail, pages)
        with self.assertRaises(BrokerOrderSubmissionUnknown):
            prepared.recover_fixture(self.lookup(prepared), detail, pages[:1])
        wrong_detail = self.detail(prepared)
        wrong_detail["payload"]["quantity"] = 4
        with self.assertRaises(BrokerOrderSubmissionUnknown):
            prepared.recover_fixture(self.lookup(prepared), wrong_detail, pages)
