"""Regression checks for the approved hosted order paths; all HTTP is mocked."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from integrations.brokers.base import OrderRequest
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.hosted_login import AngelOneBrokerAdapter, UpstoxBrokerAdapter
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown


@override_settings(
    DEBUG=True,
    SETTINGS_MODULE="config.settings.dev",
    ANGELONE_API_KEY="fixture-key",
    ANGELONE_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/angelone/",
    ANGELONE_CLIENT_LOCAL_IP="192.0.2.1",
    ANGELONE_CLIENT_PUBLIC_IP="192.0.2.2",
    ANGELONE_MAC_ADDRESS="02:00:00:00:00:01",
    ANGELONE_APPROVED_ORDER_ACCOUNT_IDS="7",
    UPSTOX_API_KEY="fixture-key",
    UPSTOX_API_SECRET="fixture-secret",
    UPSTOX_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/upstox/",
    UPSTOX_APPROVED_ORDER_ACCOUNT_IDS="7",
)
class HostedApprovalRegressionTests(SimpleTestCase):
    cases = (
        (AngelOneBrokerAdapter, "ANGELONE", "2885", {"status": True, "data": {"orderid": "fixture-ack"}}),
        (UpstoxBrokerAdapter, "UPSTOX", "NSE_EQ|INE002A01018", {"status": "success", "data": {"order_ids": ["fixture-ack"]}}),
    )

    def account(self, code, account_id=7, *, configuration=None, metadata=None, usable=True, supports=True):
        return SimpleNamespace(
            id=account_id, is_usable=usable, metadata=metadata or {},
            broker=SimpleNamespace(
                broker_code=code, configuration=configuration or {},
                is_active=True, supports_orders=supports,
            ),
        )

    def order(self, token, **changes):
        return OrderRequest(**{
            "exchange": "NSE", "trading_symbol": "FIXTURE-EQ",
            "broker_instrument_token": token, "transaction_type": "BUY",
            "quantity": 2, "order_type": "LIMIT", "product_type": "CNC",
            "price": Decimal("100"), "order_tag": "fixture-only", **changes,
        })

    @patch("integrations.brokers.hosted_orders.requests.post")
    def test_approved_hosted_mode_gates_and_ack_for_both_brokers(self, post):
        for cls, code, token, broker_ack in self.cases:
            with self.subTest(broker=code):
                post.reset_mock()
                adapter = cls(access_token="fixture-session")
                for account in (
                    self.account(code, 8),
                    self.account(code, usable=False),
                    self.account(code, supports=False),
                ):
                    adapter.bind_order_account(account)
                    with self.assertRaises(BrokerOperationNotSupportedError):
                        adapter.place_order(self.order(token))
                adapter.bind_order_account(self.account(code))
                with self.assertRaises(BrokerOperationNotSupportedError):
                    adapter.place_order(self.order(token, order_type="MARKET"))
                post.assert_not_called()

                post.return_value = Mock(status_code=200, json=lambda: broker_ack)
                ack = adapter.place_order(self.order(token))
                self.assertEqual(ack.broker_order_id, "fixture-ack")
                self.assertEqual((ack.order_status, ack.filled_quantity, ack.pending_quantity),
                                 ("PENDING", 0, 2))
                self.assertEqual(ack.average_price, Decimal(0))
                post.assert_called_once()
                self.assertFalse(post.call_args.kwargs["allow_redirects"])

                post.reset_mock()
                post.return_value = Mock(status_code=200, json=lambda: {
                    "status": broker_ack["status"], "data": {}
                })
                with self.assertRaises(BrokerOrderSubmissionUnknown):
                    adapter.place_order(self.order(token))
                post.assert_called_once()

    @patch("integrations.brokers.hosted_orders.requests.post")
    def test_personal_modes_not_promoted_by_hosted_approval_or_catalog_flag(self, post):
        for cls, code, token, _ in self.cases:
            with self.subTest(broker=code):
                config = {"personal_connection_orders_enabled": True}
                metadata = {}
                if code == "ANGELONE":
                    config["personal_2fa"] = True
                else:
                    metadata["personal_upstox_local"] = True

                adapter = cls(access_token="fixture-session", configuration=config)
                account = self.account(code, configuration=config, metadata=metadata)
                self.assertFalse(adapter.orders_enabled_for(account))
                adapter.bind_order_account(account)
                with self.assertRaises(BrokerOperationNotSupportedError):
                    adapter.place_order(self.order(token))
        post.assert_not_called()
