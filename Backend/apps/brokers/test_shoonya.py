from decimal import Decimal
import json
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from integrations.brokers.base import OrderRequest
from integrations.brokers.factory import BrokerAdapterFactory


@override_settings(
    SHOONYA_API_KEY="vendor-key", SHOONYA_API_SECRET="test-secret",
    SHOONYA_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/shoonya/",
    SHOONYA_APPROVED_ORDER_ACCOUNT_IDS="7",
)
class ShoonyaTests(SimpleTestCase):
    def reply(self, data):
        return Mock(status_code=200, json=lambda: data)

    @patch("integrations.brokers.shoonya.requests.post")
    def test_code_exchange_does_not_send_password_or_broker_secret(self, post):
        adapter = BrokerAdapterFactory.get_adapter_for_code("SHOONYA")
        post.return_value = self.reply({"stat": "Ok", "uid": "TEST7", "actid": "ACCOUNT7", "susertoken": "fake"})
        result = adapter.authenticate(None, {"request_token": "test-code"})
        self.assertEqual((result.client_id, result.access_token), ("TEST7", "fake"))
        self.assertEqual(result.profile_metadata["account_id"], "ACCOUNT7")
        request = post.call_args.kwargs
        self.assertEqual(request["headers"]["Content-Type"], "text/plain")
        self.assertNotIn("Authorization", request["headers"])
        self.assertFalse(request["allow_redirects"])
        self.assertTrue(request["data"].startswith("jData="))
        body = json.loads(request["data"].removeprefix("jData="))
        self.assertEqual(set(body), {"code", "checksum"})
        self.assertEqual(body["code"], "test-code")
        self.assertNotIn("test-secret", request["data"])
        self.assertNotIn("jKey", request["data"])

    @patch("integrations.brokers.shoonya.requests.post")
    def test_holding_valuation_uses_quote_and_does_not_double_count_bse(self, post):
        post.side_effect = [
            self.reply([{"stat": "Ok", "holdqty": "2", "btstqty": "1", "upldprc": "100",
                         "exch_tsym": [{"exch": "BSE", "tsym": "RELIANCE", "token": "500325"},
                                       {"exch": "NSE", "tsym": "RELIANCE-EQ", "token": "2885"}]}]),
            self.reply({"stat": "Ok", "lp": "110.50"}),
            self.reply([{"stat": "Ok", "exch": "NSE", "tsym": "RELIANCE-EQ", "token": "2885", "prd": "I",
                         "netqty": "-2", "netavgprc": "100", "lp": "90", "rpnl": "0", "urmtom": "20"}]),
            self.reply({"stat": "Ok", "actid": "TEST7", "cash": "50.25", "marginused": "25"}),
        ]
        adapter = BrokerAdapterFactory.get_adapter_for_code("SHOONYA", client_id="TEST7", access_token="fake")
        rows = adapter.get_holdings()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].exchange, rows[0].current_value), ("NSE", Decimal("331.50")))
        self.assertEqual(adapter.get_positions()[0].net_quantity, -2)
        self.assertEqual(adapter.get_funds().available_cash, Decimal("50.25"))

    @patch("integrations.brokers.shoonya.requests.post")
    def test_place_limit_is_mocked_and_acknowledgment_is_pending(self, post):
        adapter = BrokerAdapterFactory.get_adapter_for_code("SHOONYA", client_id="TEST7", access_token="fake")
        adapter.bind_order_account(Mock(
            id=7, metadata={"profile": {"account_id": "ACCOUNT7"}},
            broker=Mock(is_active=True, supports_orders=True), is_usable=True,
        ))
        post.return_value = self.reply({"stat": "Ok", "norenordno": "12345"})
        ack = adapter.place_order(OrderRequest(
            exchange="NSE", trading_symbol="RELIANCE-EQ", broker_instrument_token="2885",
            transaction_type="BUY", order_type="LIMIT", order_tag="test", price=Decimal("100"),
            quantity=1, product_type="CNC",
        ))
        self.assertEqual((ack.broker_order_id, ack.order_status), ("12345", "PENDING"))
        body = json.loads(post.call_args.kwargs["data"]["jData"])
        self.assertEqual((body["actid"], body["prctyp"], body["prd"]), ("ACCOUNT7", "LMT", "C"))
