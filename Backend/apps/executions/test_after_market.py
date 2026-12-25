from contextlib import nullcontext
from decimal import Decimal
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from apps.executions.serializers import ExecuteRecommendationSerializer
from integrations.brokers.base import OrderRequest, OrderResponse
from integrations.brokers.zerodha import ZerodhaBrokerAdapter


class AfterMarketContractTests(SimpleTestCase):
    def test_serializer_preserves_explicit_amo(self):
        payload = ExecuteRecommendationSerializer(data={"order_session": "AMO"})
        self.assertTrue(payload.is_valid(), payload.errors)
        self.assertEqual(payload.validated_data["order_session"], "AMO")

    def test_zerodha_uses_native_variety_without_marking_fill(self):
        adapter = object.__new__(ZerodhaBrokerAdapter)
        client = Mock()
        client.place_order.return_value = {"order_id": "mock-only"}
        order = OrderRequest("NSE", "TEST", "mock", "BUY", 1, order_type="LIMIT",
                             product_type="CNC", price=Decimal("100"), order_session="AMO")
        with patch.object(adapter, "_require_access_token", return_value="mock"), patch.object(
            adapter, "_order_client", return_value=nullcontext(client)
        ):
            result = adapter.place_order(order)
        self.assertEqual(client.place_order.call_args.kwargs["variety"], "amo")
        self.assertEqual((result.order_status, result.filled_quantity), ("PENDING", 0))


from django.test import TestCase, override_settings
from apps.accounts.models import User
from apps.brokers.models import Broker, UserBrokerAccount
from apps.executions.models import TradeExecution, TradeExecutionLeg
from apps.executions import services
from apps.instruments.models import Exchange, Instrument
from apps.recommendations.models import Recommendation, RecommendationLeg
from common.exceptions import BrokerIntegrationError


class AfterMarketDispatchTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(email="amo-test@example.com", is_verified=True, is_active=True)
        broker = Broker.objects.get(broker_code="ZERODHA", organization=None)
        account = UserBrokerAccount.objects.create(user=user, broker=broker)
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        instrument = Instrument.objects.create(exchange=exchange, instrument_token="mock", trading_symbol="TEST",
                                               instrument_type="EQ")
        rec = Recommendation.objects.create(title="Mock AMO", recommendation_code="REC-AMO-MOCK",
                                            underlying_symbol="TEST", exchange=exchange, created_by=user)
        self.execution = TradeExecution.objects.create(user=user, recommendation=rec, user_broker_account=account,
            execution_code="EXE-AMO-MOCK", idempotency_key="amo-mock", recommendation_snapshot={"order_session": "AMO"})
        rec_leg = RecommendationLeg.objects.create(recommendation=rec, instrument=instrument, leg_number=1,
                                                   transaction_type="BUY", recommended_quantity=1)
        self.leg = TradeExecutionLeg.objects.create(trade_execution=self.execution, instrument=instrument,
                                                    recommendation_leg=rec_leg,
            leg_number=1, order_type="LIMIT", product_type="CNC", limit_price="100",
            requested_quantity=1, transaction_type="BUY")
        self.adapter = Mock()
        self.enterContext(patch.object(services.BrokerAdapterFactory, "get_adapter_for_account", return_value=self.adapter))
        self.enterContext(patch.object(services, "account_capabilities", return_value={"orders": True}))
        self.enterContext(patch.object(services, "route_is_enforced", return_value=True))
        self.enterContext(patch("apps.analytics.services.recalculate_strategy_pnl"))

    @override_settings(ZERODHA_AMO_ENABLED=False)
    def test_disabled_amo_never_becomes_a_regular_order(self):
        from integrations.brokers.exceptions import BrokerOperationNotSupportedError
        with self.assertRaises(BrokerOperationNotSupportedError):
            services.process_assisted_execution_orders(self.execution.pk)
        self.adapter.place_order.assert_not_called()

    @override_settings(ZERODHA_AMO_ENABLED=True)
    def test_timeout_cannot_dispatch_the_same_amo_twice(self):
        self.adapter.place_order.side_effect = BrokerIntegrationError(code="BROKER_TIMEOUT")
        services.process_assisted_execution_orders(self.execution.pk)
        services.process_assisted_execution_orders(self.execution.pk)
        self.adapter.place_order.assert_called_once()
        self.assertEqual(self.adapter.place_order.call_args.args[0].order_session, "AMO")
        self.leg.refresh_from_db()
        self.assertEqual(self.leg.execution_status, "PENDING")
        self.assertIn("check the broker order book", self.leg.remarks)

    def test_regular_order_without_broker_id_requires_reconciliation(self):
        self.execution.recommendation_snapshot = {}
        self.execution.save(update_fields=["recommendation_snapshot"])
        self.leg.leg_snapshot = {"entry_price_max": "100"}
        self.leg.save(update_fields=["leg_snapshot"])
        self.adapter.place_order.return_value = OrderResponse("", None, "OPEN", 0, 1, Decimal("0"))

        services.process_assisted_execution_orders(self.execution.pk)
        services.process_assisted_execution_orders(self.execution.pk)

        self.adapter.place_order.assert_called_once()
        self.leg.refresh_from_db()
        self.assertEqual(self.leg.execution_status, "PENDING")
        self.assertIn("check the broker order book", self.leg.remarks)
        self.assertFalse(self.leg.broker_orders.exists())
