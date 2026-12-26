from dataclasses import replace
from decimal import Decimal
from unittest import TestCase

from common.exceptions import BrokerIntegrationError
from integrations.brokers.base import OrderRequest
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown
from integrations.brokers.groww_order_contract import (
    preview_limit_payload, normalize_order_ack, reconcile_order_detail, reconcile_trade_page,
)


class GrowwOrderContractTests(TestCase):
    def setUp(self):
        self.order = OrderRequest(exchange="NSE", trading_symbol="FIXTURE", broker_instrument_token="NSE-FIXTURE",
            transaction_type="BUY", quantity=5, order_type="LIMIT", product_type="CNC",
            price=Decimal("10.25"), order_tag="fixture-confirmed-intent")
        self.payload = preview_limit_payload(self.order)
        self.row = {**self.payload, "groww_order_id": "fixture-order", "order_status": "OPEN",
                    "filled_quantity": 2, "remaining_quantity": 3, "average_fill_price": "10.20"}
        self.trade = {"groww_order_id": "fixture-order", "groww_trade_id": "fixture-fill",
                      "trading_symbol": "FIXTURE", "transaction_type": "BUY", "exchange": "NSE",
                      "segment": "CASH", "product": "CNC", "quantity": 2, "price": "10.20",
                      "trade_status": "COMPLETED", "trade_date_time": "2026-12-01T09:30:00+05:30"}

    @staticmethod
    def envelope(payload):
        return {"status": "SUCCESS", "payload": payload}

    def test_preview_is_stable_and_exact(self):
        self.assertEqual(self.payload, preview_limit_payload(self.order))
        self.assertRegex(self.payload["order_reference_id"], r"^[A-Za-z0-9]{8,20}$")
        self.assertEqual({k: v for k,v in self.payload.items() if k != "order_reference_id"}, {
            "trading_symbol": "FIXTURE", "quantity": 5, "price": 10.25, "trigger_price": 0,
            "validity": "DAY", "exchange": "NSE", "segment": "CASH", "product": "CNC",
            "order_type": "LIMIT", "transaction_type": "BUY"})

    def test_unsupported_or_unreviewed_requests_fail(self):
        for change in ({"order_session":"AMO"},{"order_type":"MARKET"},{"order_tag":""},
                       {"price":Decimal("NaN")},{"quantity":True},{"quantity":0},
                       {"exchange":"NFO"},{"product_type":"NRML"},{"simulation_mode":"COMPLETE"},
                       {"trigger_price":Decimal("10")},{"trading_symbol":""},{"broker_instrument_token":""}):
            with self.subTest(change=change), self.assertRaises(BrokerOperationNotSupportedError):
                preview_limit_payload(replace(self.order, **change))

    def test_ack_not_fill_and_reference_matches(self):
        payload = {"groww_order_id":"fixture-order", "order_reference_id":self.payload["order_reference_id"], "order_status":"OPEN"}
        result = normalize_order_ack(self.envelope(payload), self.order)
        self.assertEqual((result.order_status,result.filled_quantity,result.pending_quantity),("PENDING",0,5))
        for bad in (dict(payload, order_reference_id="not-ours"), dict(payload, groww_order_id=""), {}):
            with self.assertRaises(BrokerOrderSubmissionUnknown):
                normalize_order_ack(self.envelope(bad), self.order)

    def test_partial_and_completed_detail(self):
        r = reconcile_order_detail(self.envelope(self.row), self.order, "fixture-order")
        self.assertEqual((r.order_status,r.filled_quantity,r.pending_quantity),("PARTIAL",2,3))
        r = reconcile_order_detail(self.envelope(dict(self.row, order_status="COMPLETED", filled_quantity=5, remaining_quantity=0)), self.order, "fixture-order")
        self.assertEqual(r.order_status,"COMPLETE")

    def test_detail_fails_closed_on_identity_or_quantity_mismatch(self):
        for change in ({"groww_order_id":"another"},{"order_reference_id":"otherref"},{"trading_symbol":"OTHER"},
                       {"filled_quantity":6},{"quantity":6},{"order_status":"COMPLETED"},
                       {"average_fill_price":0},{"order_status":"UNKNOWN"},{"transaction_type":"SELL"}):
            with self.subTest(change=change), self.assertRaises(BrokerIntegrationError):
                reconcile_order_detail(self.envelope(dict(self.row,**change)), self.order, "fixture-order")

    def test_trade_page_rejects_duplicate_or_unrelated_fills(self):
        r = reconcile_trade_page(self.envelope({"trade_list":[self.trade]}), self.order, "fixture-order")
        self.assertEqual((r[0].fill_quantity,r[0].fill_price),(2,Decimal("10.20")))
        for rows in ([self.trade,self.trade],[dict(self.trade, groww_order_id="other")],
                     [dict(self.trade, quantity=6)],[dict(self.trade, price="0")],
                     [dict(self.trade, transaction_type="SELL")]):
            with self.assertRaises(BrokerIntegrationError):
                reconcile_trade_page(self.envelope({"trade_list":rows}), self.order, "fixture-order")
