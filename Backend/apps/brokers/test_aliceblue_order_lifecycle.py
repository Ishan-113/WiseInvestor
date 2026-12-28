"""End-to-end AliceBlue contract rehearsal using an in-memory fixture only.

This is not an executable broker order adapter. Vendor/exchange approval, a
verified member route and user-confirmed dispatch still need to be established.
"""
from dataclasses import replace
from decimal import Decimal
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from common.exceptions import BrokerIntegrationError
from integrations.brokers.aliceblue import AliceBlueBrokerAdapter
from integrations.brokers.aliceblue_order_contract import (
    normalize_order_ack,
    preview_limit_payload,
    reconcile_order_book,
    reconcile_trade_book,
)
from integrations.brokers.base import OrderRequest
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown


class AliceBlueOfflineLifecycleTests(SimpleTestCase):
    def setUp(self):
        self.client_id = "FIXTURE-OWNER"
        self.order_id = "fixture-order"
        self.order = OrderRequest(
            exchange="NSE", trading_symbol="FIXTURE", broker_instrument_token="12345",
            transaction_type="BUY", quantity=5, order_type="LIMIT",
            product_type="CNC", price=Decimal("10.25"), order_tag="fixture-order-intent",
        )
        self.order_row = {
            "clientId": self.client_id, "brokerOrderId": self.order_id,
            "exchangeOrderId": "fixture-exchange", "tradingSymbol": "FIXTURE",
            "transactionType": "BUY", "orderType": "LIMIT", "product": "LONGTERM",
            "quantity": 5, "price": "10.25", "averageTradedPrice": "10.20",
            "filledQuantity": 2, "pendingQuantity": 3, "cancelledQuantity": 0,
            "orderStatus": "OPEN",
        }
        self.trade_row = {
            "clientId": self.client_id, "brokerOrderId": self.order_id,
            "exchangeTradeId": "fixture-trade-1", "tradingSymbol": "FIXTURE",
            "transactionType": "BUY", "filledQuantity": 2, "tradedPrice": "10.20",
            "fillTimestamp": "2026-12-01 09:30:00",
        }
        # No request adapter/credentials/HTTP are used; this callable returns
        # synthetic data only.
        self.fixture = Mock()
        self.patch = patch("requests.sessions.Session.request", side_effect=AssertionError("Network prohibited"))
        self.network = self.patch.start()
        self.addCleanup(self.patch.stop)

    @staticmethod
    def result(*rows):
        return {"status": "Ok", "result": list(rows)}

    def test_single_preview_ack_partial_fills_and_completion(self):
        payload = preview_limit_payload(self.order)
        self.fixture.return_value = self.result({"brokerOrderId": self.order_id})
        acknowledgement = normalize_order_ack(self.fixture(payload), self.order)
        self.fixture.assert_called_once_with(payload)
        self.assertEqual(acknowledgement.broker_order_id, self.order_id)
        self.assertEqual((acknowledgement.order_status, acknowledgement.filled_quantity), ("PENDING", 0))
        self.assertEqual(acknowledgement.pending_quantity, self.order.quantity)
        partial = reconcile_order_book(self.result(self.order_row), self.client_id)[0]
        fills = reconcile_trade_book(self.result(self.trade_row), self.client_id)
        self.assertEqual(partial.broker_order_id, acknowledgement.broker_order_id)
        self.assertEqual(partial.order_status, "PARTIAL")
        self.assertEqual(sum(fill.fill_quantity for fill in fills), partial.filled_quantity)
        completed = reconcile_order_book(self.result({
            **self.order_row, "filledQuantity": 5, "pendingQuantity": 0,
            "averageTradedPrice": "10.23", "orderStatus": "COMPLETE",
        }), self.client_id)[0]
        fills = reconcile_trade_book(self.result(
            self.trade_row, {**self.trade_row, "exchangeTradeId": "fixture-trade-2",
                             "filledQuantity": 3, "tradedPrice": "10.25"},
        ), self.client_id)
        self.assertEqual(completed.order_status, "COMPLETE")
        self.assertEqual(sum(fill.fill_quantity for fill in fills), completed.quantity)
        self.assertTrue(all(fill.broker_order_id == acknowledgement.broker_order_id for fill in fills))
        self.fixture.assert_called_once()
        self.network.assert_not_called()

    def test_ambiguous_ack_requires_reconciliation_not_resubmission(self):
        payload = preview_limit_payload(self.order)
        self.fixture.return_value = self.result({"unexpected": "fixture"})
        with self.assertRaises(BrokerOrderSubmissionUnknown):
            normalize_order_ack(self.fixture(payload), self.order)
        # Account book lookup is the next step, not another submit.
        rows = reconcile_order_book(self.result(self.order_row), self.client_id)
        self.assertEqual(rows[0].order_status, "PARTIAL")
        self.fixture.assert_called_once_with(payload)
        self.network.assert_not_called()

    def test_wrong_account_or_unsupported_order_never_becomes_valid(self):
        # The two books remain independently account-scoped.
        with self.assertRaises(BrokerIntegrationError):
            reconcile_order_book(self.result({**self.order_row, "clientId": "DIFFERENT"}), self.client_id)
        with self.assertRaises(BrokerIntegrationError):
            reconcile_trade_book(self.result({**self.trade_row, "clientId": "DIFFERENT"}), self.client_id)
        with self.assertRaises(BrokerOperationNotSupportedError):
            self.fixture(preview_limit_payload(replace(self.order, order_type="MARKET")))
        self.fixture.assert_not_called()
        self.network.assert_not_called()

    @override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev")
    def test_offline_contract_does_not_enable_live_adapter_even_with_catalog_opt_in(self):
        configuration = {"personal_oauth": True, "personal_connection_orders_enabled": True}
        self.assertFalse(AliceBlueBrokerAdapter.get_capabilities(configuration).orders)
        adapter = AliceBlueBrokerAdapter(client_id=self.client_id, access_token="fixture-token",
                                         configuration=configuration)
        with self.assertRaises(BrokerOperationNotSupportedError):
            adapter.place_order(self.order)
        self.network.assert_not_called()
