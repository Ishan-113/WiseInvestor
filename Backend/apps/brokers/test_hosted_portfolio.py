from decimal import Decimal
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from common.exceptions import BrokerIntegrationError
from integrations.brokers.hosted_login import AngelOneBrokerAdapter, UpstoxBrokerAdapter


@override_settings(
    ANGELONE_API_KEY="fake-app-key",
    ANGELONE_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/angelone/",
    ANGELONE_CLIENT_LOCAL_IP="192.0.2.1",
    ANGELONE_CLIENT_PUBLIC_IP="192.0.2.2",
    ANGELONE_MAC_ADDRESS="00:11:22:33:44:55",
)
class HostedPortfolioTests(SimpleTestCase):
    @staticmethod
    def reply(data):
        return Mock(status_code=200, json=lambda: {"status": "success", "data": data})

    @patch("integrations.brokers.hosted_login.requests.request")
    def test_upstox_maps_holdings_positions_and_funds(self, request):
        request.side_effect = [
            self.reply([{"trading_symbol": "RELIANCE", "exchange": "NSE", "quantity": 2,
                         "average_price": "100.05", "last_price": "110.15", "isin": "INE002A01018",
                         "instrument_token": "NSE_EQ|INE002A01018"}]),
            self.reply([{"trading_symbol": "RELIANCE", "exchange": "NSE", "quantity": -2,
                         "product": "I", "buy_price": 0, "sell_price": 105, "last_price": 100,
                         "realised": 0, "unrealised": 10, "instrument_token": "NSE_EQ|INE002A01018"}]),
            self.reply({"equity": {"available_margin": 200, "used_margin": 50}}),
        ]
        adapter = UpstoxBrokerAdapter(access_token="fake")
        self.assertEqual(adapter.get_holdings()[0].current_value, Decimal("220.30"))
        position = adapter.get_positions()[0]
        self.assertEqual((position.net_quantity, position.product_type), (-2, "MIS"))
        self.assertEqual(adapter.get_funds().total_balance, Decimal(250))
        self.assertEqual([call.args[0] for call in request.call_args_list], ["GET"] * 3)

    @patch("integrations.brokers.hosted_login.requests.request")
    def test_angel_maps_portfolio_fields_and_rejects_invalid_payload(self, request):
        request.side_effect = [
            Mock(status_code=200, json=lambda: {"status": True, "data": {"holdings": [
                {"tradingsymbol": "RELIANCE-EQ", "exchange": "NSE", "quantity": 3,
                 "symboltoken": "2885", "averageprice": 100, "ltp": 120, "profitandloss": 60}
            ]}}),
            Mock(status_code=200, json=lambda: {"status": True, "data": [
                {"tradingsymbol": "RELIANCE-EQ", "exchange": "NSE", "netqty": "-2",
                 "producttype": "INTRADAY", "buyavgprice": 0, "sellavgprice": 120,
                 "ltp": 100, "realised": 0, "unrealised": 40, "symboltoken": "2885"}
            ]}),
            Mock(status_code=200, json=lambda: {"status": True, "data": {
                "availablecash": "200.50", "utiliseddebits": "10.25", "collateral": 0
            }}),
            Mock(status_code=200, json=lambda: {"status": True, "data": {"holdings": "bad"}}),
        ]
        adapter = AngelOneBrokerAdapter(access_token="fake")
        self.assertEqual(adapter.get_holdings()[0].unrealized_pnl, Decimal(60))
        self.assertEqual(adapter.get_positions()[0].net_quantity, -2)
        self.assertEqual(adapter.get_funds().total_balance, Decimal("210.75"))
        with self.assertRaises(BrokerIntegrationError):
            adapter.get_holdings()
