"""Verify the durable live-order guard with a local test DB and fake transport."""
import json
from unittest.mock import Mock, patch

import requests
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.brokers.models import Broker, UserBrokerAccount
from apps.executions.models import TradeExecution, TradeExecutionLeg
from apps.executions.services import process_assisted_execution_orders
from apps.instruments.models import BrokerInstrument, Exchange, Instrument
from apps.recommendations.models import Recommendation, RecommendationLeg


@override_settings(
    UPSTOX_API_KEY="fake-app-key", UPSTOX_API_SECRET="fake-app-secret",
    UPSTOX_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/upstox/",
)
class HostedExecutionTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(email="order-guard@example.com", is_verified=True, is_active=True)
        broker = Broker.objects.get(broker_code="UPSTOX")
        broker.is_active = True
        broker.save(update_fields=["is_active"])
        account = UserBrokerAccount(user=user, broker=broker, broker_client_id="TEST")
        account.mark_connected(access_token="fake-token", refresh_token=None, expires_at=None, account_alias="Test")
        account.save()
        self.enterContext(override_settings(UPSTOX_APPROVED_ORDER_ACCOUNT_IDS=str(account.id)))
        self.broker = broker
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        self.instrument = Instrument.objects.create(
            exchange=exchange, instrument_token="other-broker-id", trading_symbol="TEST",
            instrument_type="EQ",
        )
        rec = Recommendation.objects.create(
            title="Mock test", recommendation_code="REC-MOCK-ORDER", underlying_symbol="TEST",
            exchange=exchange, status=Recommendation.Status.PUBLISHED, created_by=user,
        )
        rec_leg = RecommendationLeg.objects.create(
            recommendation=rec, instrument=self.instrument, leg_number=1,
            transaction_type="BUY", recommended_quantity=1,
        )
        self.execution = TradeExecution.objects.create(
            user=user, recommendation=rec, user_broker_account=account,
            execution_code="EXE-HOSTED-MOCK", idempotency_key="fake-idempotency-key",
            recommendation_snapshot={"version": rec.version, "broker_id": broker.pk,
                                     "broker_account_id": account.pk, "broker_credential_version": account.credential_version},
        )
        self.leg = TradeExecutionLeg.objects.create(
            trade_execution=self.execution, recommendation_leg=rec_leg, instrument=self.instrument,
            leg_number=1, order_type="LIMIT", limit_price="100", requested_quantity=1, transaction_type="BUY",
        )
        self.enterContext(patch("apps.analytics.services.recalculate_strategy_pnl"))

    def map_instrument(self):
        BrokerInstrument.objects.create(
            broker=self.broker, instrument=self.instrument, broker_trading_symbol="TEST",
            broker_instrument_token="NSE_EQ|INE002A01018", effective_from=timezone.localdate(),
        )

    @patch("integrations.brokers.hosted_orders.requests.post")
    def test_order_with_no_mapping_is_not_sent(self, post):
        process_assisted_execution_orders(self.execution.id)
        self.leg.refresh_from_db()
        self.assertEqual(self.leg.execution_status, "FAILED")
        self.assertIn("No active instrument mapping", self.leg.remarks)
        post.assert_not_called()

    @patch("integrations.brokers.hosted_orders.requests.post", side_effect=requests.Timeout)
    def test_ambiguous_order_is_not_submitted_again(self, post):
        self.map_instrument()
        process_assisted_execution_orders(self.execution.id)
        process_assisted_execution_orders(self.execution.id)
        self.leg.refresh_from_db()
        self.assertEqual(self.leg.execution_status, "PENDING")
        self.assertIn("check the broker order book", self.leg.remarks)
        self.assertFalse(self.leg.broker_orders.exists())
        post.assert_called_once()

    @patch("integrations.brokers.hosted_orders.requests.post")
    def test_acknowledgment_is_persisted_without_a_fill(self, post):
        self.map_instrument()
        post.return_value = Mock(status_code=200, json=lambda: {
            "status": "success", "data": {"order_ids": ["fake-broker-order"]},
        })
        process_assisted_execution_orders(self.execution.id)
        process_assisted_execution_orders(self.execution.id)
        order = self.leg.broker_orders.get()
        self.assertEqual((order.broker_order_id, order.order_status, order.filled_quantity),
                         ("fake-broker-order", "PENDING", 0))
        post.assert_called_once()

    @override_settings(
        SHOONYA_API_KEY="fake-shoonya-app-key", SHOONYA_API_SECRET="fake-shoonya-app-secret",
        SHOONYA_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/shoonya/",
    )
    @patch("integrations.brokers.shoonya.requests.post")
    def test_shoonya_day_limit_is_recorded_as_pending_without_retry(self, post):
        broker = Broker.objects.get(broker_code="SHOONYA")
        broker.is_active = True
        broker.supports_orders = True
        broker.save(update_fields=["is_active", "supports_orders"])
        account = self.execution.user_broker_account
        account.broker = broker
        self.execution.recommendation_snapshot["broker_id"] = broker.pk
        self.execution.save(update_fields=["recommendation_snapshot"])
        account.metadata = {"profile": {"account_id": "TEST-ACCOUNT"}}
        account.save(update_fields=["broker", "metadata"])
        self.enterContext(override_settings(SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(account.id)))
        BrokerInstrument.objects.create(
            broker=broker, instrument=self.instrument, broker_trading_symbol="TEST-EQ",
            broker_instrument_token="2885", effective_from=timezone.localdate(),
        )
        post.return_value = Mock(status_code=200, json=lambda: {
            "stat": "Ok", "norenordno": "mock-shoonya-order",
        })
        process_assisted_execution_orders(self.execution.id)
        process_assisted_execution_orders(self.execution.id)
        post.assert_called_once()
        order = self.leg.broker_orders.get()
        self.assertEqual((order.broker_order_id, order.order_status, order.filled_quantity),
                         ("mock-shoonya-order", "PENDING", 0))
        body = json.loads(post.call_args.kwargs["data"]["jData"])
        self.assertEqual((body["actid"], body["prctyp"], body["ret"]),
                         ("TEST-ACCOUNT", "LMT", "DAY"))
