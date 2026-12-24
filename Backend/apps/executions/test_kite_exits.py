import json
from decimal import Decimal as D
from unittest.mock import patch

from django.test import TestCase
from apps.accounts.models import User
from apps.brokers.models import Broker, UserBrokerAccount
from apps.instruments.models import Exchange, Instrument
from apps.recommendations.models import Recommendation, RecommendationLeg, equity_product
from apps.recommendations.serializers import RecommendationLegSerializer
from integrations.brokers.base import OrderRequest
from . import services
from .kite_exits import KiteExits
from .kite_replay import ReplayAdapter, replay
from .serializers import TradeExecutionLegSerializer


class ExitTests(TestCase):
    def setUp(self):
        self.http = self.enterContext(patch("requests.Session.request", side_effect=AssertionError("No network")))
        self.user = User.objects.create_user(email="offline@example.test", is_active=True)
        self.account = UserBrokerAccount.objects.create(
            user=self.user, broker=Broker.objects.get(broker_code="ZERODHA", organization=None),
            is_connected=True, status="CONNECTED", access_token_encrypted="offline")
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        self.inst = Instrument.objects.create(exchange=exchange, instrument_token="mock",
                                              trading_symbol="RELIANCE", instrument_type="EQ")
        self.rec = Recommendation.objects.create(title="Offline", recommendation_code="REC-MOCK",
            underlying_symbol="RELIANCE", exchange=exchange, created_by=self.user,
            visibility="FREE", category="EQUITY", status="PUBLISHED")
        self.leg = RecommendationLeg.objects.create(recommendation=self.rec, instrument=self.inst,
            leg_number=1, transaction_type="BUY", product_type="NRML", recommended_quantity=3,
            stop_loss_price=D("95"), target_price=D("105"), entry_price_min=D("100"), entry_price_max=D("101"))
        self.enterContext(patch.object(services, "account_capabilities", return_value={"orders": True}))
        self.enterContext(patch("apps.analytics.services.recalculate_strategy_pnl"))

    def tearDown(self):
        self.http.assert_not_called()

    def dispatch(self, product, price):
        adapter = ReplayAdapter([D("101"), D(price), D("94")])
        self.enterContext(patch.object(services.BrokerAdapterFactory, "get_adapter_for_account", return_value=adapter))
        self.assertEqual(RecommendationLegSerializer(self.leg).data["product_type"], product)
        execution, _ = services.initiate_execution(
            user=self.user, recommendation=self.rec, user_broker_account_id=self.account.id,
            leg_overrides=[{"leg_number": 1, "order_type": "LIMIT", "limit_price": "101"}])
        res = services.process_assisted_execution_orders(execution.pk)
        self.assertEqual(len(adapter.results), 1, res)
        services.process_assisted_execution_orders(execution.pk)
        self.assertEqual(len(adapter.results), 1)
        leg = execution.legs.get()
        self.assertEqual((leg.product_type, leg.filled_quantity), (product, 3))
        leg.remarks = "Trading in REDACTED is not allowed using REDACTED product type. Try CNC/MIS."
        self.assertIn("Invalid equity product", TradeExecutionLegSerializer(leg).data["remarks"])
        return adapter.results[0]

    def test_digitide_default_entry_uses_the_favorable_edge_of_the_range(self):
        self.inst.tick_size = D("0.01")
        self.inst.trading_symbol = "DIGITIDE"
        self.inst.save()
        self.leg.entry_price_min, self.leg.entry_price_max = D("57.50"), D("58.50")
        self.leg.target_price, self.leg.stop_loss_price = D("62"), D("56.31")
        self.leg.recommended_quantity = 10
        self.leg.save()
        adapter = ReplayAdapter([D("59.80")])
        with patch.object(services.BrokerAdapterFactory, "get_adapter_for_account", return_value=adapter):
            execution, _ = services.initiate_execution(
                user=self.user, recommendation=self.rec, user_broker_account_id=self.account.pk)
            leg = execution.legs.get()
            self.assertEqual((leg.order_type, leg.limit_price), ("LIMIT", D("58.50")))
            services.process_assisted_execution_orders(execution.pk)
            payload = adapter.client.requests[0][2]
            self.assertEqual((payload["order_type"], D(payload["price"])), ("LIMIT", D("58.50")))
            self.assertNotIn("market_protection", payload)

    def test_kite_price_guards(self):
        from common.exceptions import ValidationError
        band = {"entry_price_min":"57.5", "entry_price_max":"58.5"}
        self.assertEqual(services._kite_entry_limit(band, "BUY", 1), D("58.5"))
        self.assertEqual(services._kite_entry_limit(band, "SELL", 1), D("57.5"))
        with self.assertRaises(ValidationError):
            services._kite_entry_limit({}, "BUY", 1)
        with self.assertRaises(ValidationError):
            services.initiate_execution(user=self.user, recommendation=self.rec, user_broker_account_id=self.account.pk,
                leg_overrides=[{"leg_number":1,"order_type":"LIMIT","limit_price":"100"}])

    def test_preview_does_not_write_orders(self):
        from django.urls import reverse
        from rest_framework.test import APIClient
        from apps.orders.models import BrokerOrder
        self.user.is_verified = True
        self.user.save()
        client = APIClient()
        client.force_authenticate(user=self.user)
        response = client.get(reverse("recommendations:recommendation-detail", args=[self.rec.pk]),
                              {"preview": "kite-exits"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("Take Profit filled", response.data["data"]["preview"])
        self.assertFalse(BrokerOrder.objects.exists())

    def test_mis_confirm_through_target(self):
        result = self.dispatch("MIS", "105")
        self.assertEqual(result["exit"], "TARGET")
        entry, stop, change = result["requests"]
        self.assertEqual(entry[2]["product"], "MIS")
        self.assertEqual((stop[2]["transaction_type"], stop[2]["order_type"]), ("SELL", "SL-M"))
        self.assertEqual(change[:2], ("PUT", "/orders/regular/mock-2"))
        self.assertEqual((change[2]["order_type"], D(change[2]["price"])), ("LIMIT", D("105")))
        self.assertEqual(len(result["requests"]), 3)  # No second competing sell order.

    def test_cnc_confirm_through_stop(self):
        self.rec.validity = "POSITIONAL"
        self.rec.save()
        result = self.dispatch("CNC", "95")
        self.assertEqual(result["exit"], "STOP")
        entry, gtt = result["requests"]
        self.assertEqual(gtt[1], "/gtt/triggers")
        self.assertEqual(gtt[2]["type"], "two-leg")
        self.assertEqual(json.loads(gtt[2]["condition"])["trigger_values"], [95, 105])
        self.assertEqual([x["quantity"] for x in json.loads(gtt[2]["orders"])], [3, 3])

    def test_stop_target_and_gap(self):
        self.assertEqual(replay(self.leg, D(100), [D(94)])["exit"], "STOP")
        self.rec.validity = "SWING"
        self.assertEqual(replay(self.leg, D(100), [D(106)])["exit"], "TARGET")
        self.assertEqual(replay(self.leg, D(100), [D(94)])["exit"], "TRIGGERED_UNFILLED")
        self.leg.stop_loss_price = D(120)
        with self.assertRaises(ValueError):
            replay(self.leg, D(100), [])

    def test_partial_duplicate_and_closed_stop(self):
        adapter = ReplayAdapter()
        plan = KiteExits(adapter, OrderRequest("NSE","TEST","mock","SELL",3), D(105), D(95), D("0.05"))
        oid = plan.submit().broker_order_id
        self.assertFalse(plan.exits)
        for qty in (1, 1, 3, 2):
            plan.on_fill(oid, qty, D(100))
        self.assertEqual([x.quantity for x in plan.exits], [1, 2])
        plan.on_stop_update("mock-2", "COMPLETE", D(105))
        plan.on_stop_update("mock-2", "TRIGGER PENDING", D(94))
        self.assertEqual(len(adapter.client.requests), 3)

    def test_wrong_products_are_blocked(self):
        from apps.recommendations.models import product_error
        from common.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            services.initiate_execution(user=self.user, recommendation=self.rec,
                user_broker_account_id=self.account.pk, leg_overrides=[{"leg_number": 1, "product_type": "NRML"}])
        for kind, invalid in (("EQ", "NRML"), ("FUT", "CNC"), ("CE", "CNC"), ("PE", "CNC")):
            self.inst.instrument_type = kind
            for product in ("MIS", "CNC", "NRML"):
                self.assertEqual(bool(product_error(product, self.inst)), product == invalid)

    def test_redaction_and_derivatives(self):
        client = ReplayAdapter().client
        client.api_key, client.api_secret = "dummykey", "dummysecret"
        self.assertNotIn("dummysecret", client._sanitize_error_message("failed dummysecret", "error"))
        msg = "Trading in NSE is not allowed using NRML product type. Try placing an order in CNC/MIS."
        self.assertIn("delivery", client._sanitize_error_message(msg, "error", extra_secrets=("NSE", "NRML")))
        self.inst.instrument_type = "FUT"
        self.assertEqual(equity_product("NRML", self.inst, "POSITIONAL"), "NRML")
