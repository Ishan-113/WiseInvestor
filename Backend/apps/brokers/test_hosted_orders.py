"""No live orders: the HTTP transport is mocked throughout."""
from decimal import Decimal
from unittest.mock import Mock, patch

import requests
from django.test import SimpleTestCase, override_settings

from integrations.brokers.base import OrderRequest
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.hosted_login import AngelOneBrokerAdapter, UpstoxBrokerAdapter
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown


@override_settings(
    UPSTOX_API_KEY="test-key", UPSTOX_API_SECRET="test-secret",
    UPSTOX_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/upstox/",
    ANGELONE_API_KEY="test-key",
    ANGELONE_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/angelone/",
    ANGELONE_CLIENT_LOCAL_IP="192.0.2.1", ANGELONE_CLIENT_PUBLIC_IP="192.0.2.2",
    ANGELONE_MAC_ADDRESS="00:11:22:33:44:55",
    UPSTOX_APPROVED_ORDER_ACCOUNT_IDS="7", ANGELONE_APPROVED_ORDER_ACCOUNT_IDS="7",
)
class HostedOrderTests(SimpleTestCase):
    def order(self, token, **overrides):
        return OrderRequest(**{
            "exchange": "NSE", "trading_symbol": "RELIANCE-EQ", "broker_instrument_token": token,
            "transaction_type": "BUY", "quantity": 1, "order_type": "LIMIT",
            "product_type": "CNC", "price": Decimal("1250.25"), "order_tag": "WI-7-L1",
            **overrides,
        })

    def enroll(self, adapter, account_id=7):
        adapter.bind_order_account(Mock(
            id=account_id, broker=Mock(is_active=True, supports_orders=True), is_usable=True,
        ))
        return adapter

    @patch("integrations.brokers.hosted_orders.requests.post")
    def test_upstox_maps_limit_order_and_ack_is_not_a_fill(self, post):
        adapter = self.enroll(UpstoxBrokerAdapter(access_token="fake"))
        post.return_value = Mock(status_code=200, json=lambda: {
            "status": "success", "data": {"order_ids": ["mock-order"]},
        })
        ack = adapter.place_order(self.order("NSE_EQ|INE002A01018"))
        self.assertEqual((ack.order_status, ack.filled_quantity, ack.pending_quantity), ("PENDING", 0, 1))
        self.assertEqual(ack.broker_order_id, "mock-order")
        body = post.call_args.kwargs["json"]
        self.assertEqual((body["instrument_token"], body["product"]), ("NSE_EQ|INE002A01018", "D"))
        self.assertFalse(body["is_amo"])
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    @patch("integrations.brokers.hosted_orders.requests.post")
    def test_angel_requires_approval_and_native_token_then_uses_documented_payload(self, post):
        adapter = AngelOneBrokerAdapter(access_token="fake")
        with self.assertRaises(BrokerOperationNotSupportedError):
            self.enroll(adapter, 8).place_order(self.order("2885"))
        with self.assertRaises(BrokerOperationNotSupportedError):
            self.enroll(adapter).place_order(self.order("NSE_EQ|INE002A01018"))
        post.assert_not_called()
        post.return_value = Mock(status_code=200, json=lambda: {
            "status": True, "data": {"orderid": "angel-ack"},
        })
        self.assertEqual(adapter.place_order(self.order("2885")).broker_order_id, "angel-ack")
        body = post.call_args.kwargs["json"]
        self.assertEqual((body["symboltoken"], body["producttype"]), ("2885", "DELIVERY"))
        self.assertEqual(body["price"], "1250.25")
        self.assertNotIn("scripconsent", body)

    @patch("integrations.brokers.hosted_orders.requests.post", side_effect=requests.Timeout)
    def test_timeout_is_unknown_and_not_retried(self, post):
        adapter = self.enroll(UpstoxBrokerAdapter(access_token="fake"))
        with self.assertRaises(BrokerOrderSubmissionUnknown):
            adapter.place_order(self.order("NSE_EQ|INE002A01018"))
        post.assert_called_once()
