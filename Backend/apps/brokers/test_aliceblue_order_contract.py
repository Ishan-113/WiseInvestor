from dataclasses import replace
from decimal import Decimal
from unittest import TestCase

from common.exceptions import BrokerIntegrationError
from integrations.brokers.aliceblue_order_contract import (
    normalize_order_ack,
    preview_limit_payload,
    reconcile_order_book,
    reconcile_trade_book,
)
from integrations.brokers.base import OrderRequest
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown


class AliceBlueOrderContractTests(TestCase):
    """All data synthetic; there is no network/adapter dispatch in this contract."""

    def setUp(self):
        self.order = OrderRequest(
            exchange="NSE", trading_symbol="FIXTURE", broker_instrument_token="12345",
            transaction_type="BUY", quantity=5, order_type="LIMIT", product_type="CNC",
            price=Decimal("10.25"), order_tag="fixture-confirmed-intent",
        )
        self.row = {"clientId": "FIXTURE-ACCOUNT", "brokerOrderId": "fixture-order",
                    "exchangeOrderId": "fixture-exchange-order", "tradingSymbol": "FIXTURE",
                    "exchange": "NSE", "instrumentId": "12345", "transactionType": "BUY",
                    "orderType": "LIMIT", "product": "LONGTERM", "quantity": 5,
                    "price": "10.25", "averageTradedPrice": "10.20", "filledQuantity": 2,
                    "pendingQuantity": 3, "cancelledQuantity": 0, "orderStatus": "OPEN"}
        self.trade = {"clientId": "FIXTURE-ACCOUNT", "brokerOrderId": "fixture-order",
                      "exchangeTradeId": "fixture-trade", "tradingSymbol": "FIXTURE",
                      "transactionType": "BUY", "filledQuantity": 2,
                      "tradedPrice": "10.20", "fillTimestamp": "2026-12-01 09:30:00"}

    def test_regular_limit_preview_uses_documented_aliceblue_contract(self):
        first = preview_limit_payload(self.order)
        self.assertEqual(first, preview_limit_payload(self.order))
        self.assertEqual(len(first), 1)
        self.assertEqual({k: first[0][k] for k in (
            "exchange", "instrumentId", "transactionType", "quantity", "product",
            "orderComplexity", "orderType", "validity", "price", "slTriggerPrice", "disclosedQuantity")}, {
            "exchange": "NSE", "instrumentId": "12345", "transactionType": "BUY",
            "quantity": 5, "product": "LONGTERM", "orderComplexity": "REGULAR",
            "orderType": "LIMIT", "validity": "DAY", "price": 10.25,
            "slTriggerPrice": 0, "disclosedQuantity": 0,
        })
        self.assertTrue(first[0]["orderTag"].startswith("WI"))
        self.assertEqual(preview_limit_payload(replace(self.order, product_type="MIS"))[0]["product"], "INTRADAY")

    def test_preview_limits_unverified_variants(self):
        for order in (
            replace(self.order, exchange="NFO"), replace(self.order, product_type="NRML"),
            replace(self.order, order_type="MARKET"), replace(self.order, price=Decimal("NaN")),
            replace(self.order, price=Decimal("0")), replace(self.order, quantity=0),
            replace(self.order, broker_instrument_token="not-a-token"),
            replace(self.order, order_tag=""), replace(self.order, order_session="AMO"),
            replace(self.order, simulation_mode="COMPLETE"),
            replace(self.order, trigger_price=Decimal("10")),
        ):
            with self.subTest(order=order), self.assertRaises(BrokerOperationNotSupportedError):
                preview_limit_payload(order)

    def test_order_ack_is_pending_not_a_fill(self):
        result = normalize_order_ack({"status": "Ok", "result": [{"brokerOrderId": "fixture-order"}]}, self.order)
        self.assertEqual(result.broker_order_id, "fixture-order")
        self.assertEqual((result.order_status, result.filled_quantity, result.pending_quantity), ("PENDING", 0, 5))
        for bad in ({"status": "Ok", "result": []}, {"status": "Ok", "result": [{}]},
                    {"status": "Ok", "result": [{"brokerOrderId": "same"}, {"brokerOrderId": "other"}]},
                    {"status": "unexpected"}):
            with self.assertRaises(BrokerOrderSubmissionUnknown):
                normalize_order_ack(bad, self.order)

    def test_partial_full_rejected_and_cancelled_statuses(self):
        for changes, expected in (({}, "PARTIAL"),
                ({"filledQuantity": 5, "pendingQuantity": 0, "orderStatus": "COMPLETE"}, "COMPLETE"),
                ({"filledQuantity": 0, "pendingQuantity": 0, "orderStatus": "REJECTED",
                  "averageTradedPrice": 0, "rejectionReason": "secret provider text"}, "REJECTED"),
                ({"pendingQuantity": 0, "cancelledQuantity": 3, "orderStatus": "CANCELLED"}, "CANCELLED")):
            with self.subTest(expected=expected):
                entry = reconcile_order_book({"status": "Ok", "result": [{**self.row, **changes}]}, "FIXTURE-ACCOUNT")[0]
                self.assertEqual(entry.order_status, expected)
                self.assertEqual(entry.product_type, "CNC")
                self.assertNotIn("secret", entry.rejection_reason)

    def test_reconciliation_rejects_untrusted_inconsistent_data(self):
        for bad in (
            [self.row, self.row], [{**self.row, "clientId": "OTHER-ACCOUNT"}],
            [{**self.row, "filledQuantity": 6}], [{**self.row, "orderStatus": "UNKNOWN"}],
            [{**self.row, "orderStatus": "COMPLETE"}], [{**self.row, "averageTradedPrice": 0}],
        ):
            with self.assertRaises(BrokerIntegrationError):
                reconcile_order_book({"status": "Ok", "result": bad}, "FIXTURE-ACCOUNT")

    def test_trade_reconciliation_strict_account_and_fill_identity(self):
        result = reconcile_trade_book({"status": "Ok", "result": [self.trade]}, "FIXTURE-ACCOUNT")[0]
        self.assertEqual(result.broker_trade_id, "fixture-trade")
        self.assertEqual(result.fill_quantity, 2)
        self.assertEqual(result.fill_price, Decimal("10.20"))
        self.assertIsNotNone(result.exchange_timestamp.tzinfo)
        for bad in ([self.trade, self.trade], [{**self.trade, "clientId": "OTHER"}],
                    [{**self.trade, "filledQuantity": 0}], [{**self.trade, "fillTimestamp": ""}]):
            with self.assertRaises(BrokerIntegrationError):
                reconcile_trade_book({"status": "Ok", "result": bad}, "FIXTURE-ACCOUNT")
