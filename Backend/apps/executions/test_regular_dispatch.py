"""Uncertain regular equity orders must never be retried blindly."""
from datetime import timedelta
from decimal import Decimal
import random
from unittest.mock import Mock, patch

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.brokers.models import Broker, UserBrokerAccount
from apps.executions import services
from apps.executions.models import DailyEntryBudget, TradeExecution
from apps.instruments.models import Exchange, Instrument
from apps.orders.models import BrokerOrder
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member
from apps.recommendations.models import Recommendation, RecommendationLeg
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from common.exceptions import BrokerIntegrationError, SubscriptionRequiredError, ValidationError
from integrations.brokers.base import OrderResponse


class RegularDispatchTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="regular-dispatch@example.test", is_verified=True, is_active=True)
        broker = Broker.objects.get(broker_code="ZERODHA", organization=None)
        self.account = UserBrokerAccount(user=self.user, broker=broker)
        self.account.mark_connected(access_token="fixture-only", refresh_token=None, expires_at=None)
        self.account.save()
        self.exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        self.instrument = Instrument.objects.create(exchange=self.exchange, instrument_token="regular-test",
                                                    trading_symbol="TEST", instrument_type="EQ")
        self.rec = self.recommendation("REC-REGULAR-DISPATCH")
        self.adapter = Mock()
        self.enterContext(patch.object(services.BrokerAdapterFactory, "get_adapter_for_account", return_value=self.adapter))
        self.enterContext(patch.object(services, "account_capabilities", return_value={"orders": True}))
        self.enterContext(patch("apps.analytics.services.recalculate_strategy_pnl"))

    def recommendation(self, code):
        rec = Recommendation.objects.create(title="Fixture regular order", recommendation_code=code,
                                            underlying_symbol="TEST", exchange=self.exchange, created_by=self.user,
                                            status=Recommendation.Status.PUBLISHED)
        RecommendationLeg.objects.create(recommendation=rec, instrument=self.instrument, leg_number=1,
                                         transaction_type="BUY", product_type="MIS", recommended_quantity=1,
                                         entry_price_max=Decimal("100"))
        return rec

    def start(self, key, rec=None):
        return services.initiate_execution(user=self.user, recommendation=rec or self.rec,
                                           user_broker_account_id=self.account.pk, idempotency_key=key)

    def assert_pending_unknown(self, execution):
        leg = execution.legs.get()
        self.assertEqual(leg.execution_status, "PENDING")
        self.assertIn("check the broker order book", leg.remarks)
        self.assertFalse(leg.broker_orders.exists())
        services.process_assisted_execution_orders(execution.pk)
        self.adapter.place_order.assert_called_once()
        with self.assertRaises(ValidationError) as error:
            self.start("fresh-key")
        self.assertEqual(error.exception.code, "BROKER_SUBMISSION_UNCONFIRMED")
        self.assertEqual(TradeExecution.objects.filter(recommendation=self.rec).count(), 1)
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("100"))
        self.adapter.place_order.assert_called_once()

    def test_timeout_blocks_task_redelivery_and_fresh_key(self):
        execution, _ = self.start("initial-key")
        self.adapter.place_order.side_effect = BrokerIntegrationError(code="BROKER_TIMEOUT")
        services.process_assisted_execution_orders(execution.pk)
        self.assert_pending_unknown(execution)

    def test_missing_order_id_is_not_a_confirmed_order(self):
        execution, _ = self.start("initial-key")
        self.adapter.place_order.return_value = OrderResponse(
            broker_order_id="", exchange_order_id=None, order_status="PENDING", filled_quantity=0,
            pending_quantity=1, average_price=Decimal(0),
        )
        services.process_assisted_execution_orders(execution.pk)
        self.assert_pending_unknown(execution)

    def test_whitespace_order_id_is_not_a_confirmed_order(self):
        execution, _ = self.start("initial-key")
        self.adapter.place_order.return_value = OrderResponse(
            broker_order_id=" \t\r\n", exchange_order_id=None, order_status="PENDING", filled_quantity=0,
            pending_quantity=1, average_price=Decimal(0),
        )
        services.process_assisted_execution_orders(execution.pk)
        self.assert_pending_unknown(execution)

    def test_unexpected_adapter_failure_blocks_fresh_key(self):
        execution, _ = self.start("initial-key")
        self.adapter.place_order.side_effect = ValueError("fixture malformed response")
        services.process_assisted_execution_orders(execution.pk)
        self.assert_pending_unknown(execution)

    def test_explicit_rejection_allows_new_confirmed_request(self):
        execution, _ = self.start("initial-key")
        self.adapter.place_order.side_effect = BrokerIntegrationError(code="BROKER_INVALID_INPUT")
        services.process_assisted_execution_orders(execution.pk)
        self.assertEqual(execution.legs.get().execution_status, "FAILED")
        retry, created = self.start("retry-key")
        self.assertTrue(created)
        self.adapter.place_order.side_effect = None
        self.adapter.place_order.return_value = OrderResponse(
            broker_order_id="fixture-confirmed-order", exchange_order_id=None, order_status="OPEN", filled_quantity=0,
            pending_quantity=1, average_price=Decimal(0),
        )
        services.process_assisted_execution_orders(retry.pk)
        self.assertEqual(retry.legs.get().broker_orders.get().broker_order_id, "fixture-confirmed-order")
        self.assertEqual(self.adapter.place_order.call_count, 2)
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("200"))

    def test_pending_queued_request_allows_same_key_but_blocks_fresh_key(self):
        execution, _ = self.start("initial-key")
        duplicate, created = self.start("initial-key")
        self.assertFalse(created)
        self.assertEqual(duplicate.pk, execution.pk)
        with self.assertRaises(ValidationError) as error:
            self.start("fresh-key")
        self.assertEqual(error.exception.code, "BROKER_SUBMISSION_UNCONFIRMED")
        _, created = self.start("unrelated-key", self.recommendation("REC-UNRELATED-ORDER"))
        self.assertTrue(created)
        self.adapter.place_order.assert_not_called()

    def test_same_key_committed_while_preparing_order_is_replayed(self):
        execution, _ = self.start("same-key")
        original_filter = TradeExecution.objects.filter
        attempts = 0

        def filter_before_lock(*args, **kwargs):
            nonlocal attempts
            if kwargs.get("idempotency_key") == "same-key":
                attempts += 1
                if attempts == 1:
                    return Mock(**{"select_related.return_value.prefetch_related.return_value.first.return_value": None})
            return original_filter(*args, **kwargs)

        with patch.object(TradeExecution.objects, "filter", side_effect=filter_before_lock):
            duplicate, created = self.start("same-key")
        self.assertFalse(created)
        self.assertEqual(duplicate.pk, execution.pk)
        self.assertEqual(attempts, 2)
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("100"))
        self.adapter.place_order.assert_not_called()

    def test_legacy_pending_order_without_valid_broker_id_is_blocked(self):
        execution, _ = self.start("initial-key")
        order = BrokerOrder.objects.create(trade_execution_leg=execution.legs.get(), user_broker_account=self.account,
                                           broker_order_id="", trading_symbol="TEST", transaction_type="BUY",
                                           quantity=1, pending_quantity=1)
        for missing_id in ("", "   ", " \t\r\n"):
            with self.subTest(missing_id=repr(missing_id)):
                order.broker_order_id = missing_id
                order.save(update_fields=["broker_order_id"])
                with self.assertRaises(ValidationError) as error:
                    self.start("fresh-key")
                self.assertEqual(error.exception.code, "BROKER_SUBMISSION_UNCONFIRMED")
        self.adapter.place_order.assert_not_called()

    def test_only_resource_tenant_subscription_entitles_execution(self):
        org_a = Organization.objects.create(name="Fixture A", slug="fixture-a", code="FIXA")
        org_b = Organization.objects.create(name="Fixture B", slug="fixture-b", code="FIXB")
        for org in (org_a, org_b):
            add_or_update_member(organization=org, user=self.user, role_name=Role.RoleName.ORG_MEMBER, is_active=True)
        self.rec.organization = org_a
        self.rec.visibility = Recommendation.Visibility.PREMIUM
        self.rec.save(update_fields=["organization", "visibility"])
        self.account.organization = org_a
        self.account.save(update_fields=["organization"])

        def grant(org):
            plan = SubscriptionPlan.objects.create(organization=org, plan_name="Fixture paid",
                                                    plan_code=f"FIX-{org.code}", price=500)
            now = timezone.now()
            UserSubscription.objects.create(user=self.user, subscription_plan=plan, status="ACTIVE",
                                            start_date=now - timedelta(days=1), end_date=now + timedelta(days=1))

        grant(org_b)
        with self.assertRaises(SubscriptionRequiredError) as error:
            self.start("foreign-plan")
        self.assertEqual(error.exception.code, "SUBSCRIPTION_REQUIRED")
        self.assertFalse(TradeExecution.objects.exists())
        grant(org_a)
        _, created = self.start("matching-plan")
        self.assertTrue(created)
        self.adapter.place_order.assert_not_called()

    def test_seeded_serial_dispatch_state_machine(self):
        """Reference state machine for serial retries, not a concurrency proof."""
        seed = 20261227
        rng = random.Random(seed)
        outcomes = ["ack", "reject", "timeout", "empty", "whitespace", "malformed"] * 5
        rng.shuffle(outcomes)
        committed = Decimal(0)
        for index, outcome in enumerate(outcomes):
            with self.subTest(seed=seed, episode=index, outcome=outcome):
                rec = self.recommendation(f"REC-RISK-MODEL-{index}")
                key = f"model-{index}"
                execution, created = self.start(key, rec)
                self.assertTrue(created)
                committed += Decimal("100")

                # The same request key is an idempotent read. A different key
                # must not initiate a duplicate while the first is queued.
                before = ["replay", "fresh"] + rng.choices(["replay", "fresh"], k=3)
                rng.shuffle(before)
                for action_index, action in enumerate(before):
                    if action == "replay":
                        replay, created = self.start(key, rec)
                        self.assertFalse(created)
                        self.assertEqual(replay.pk, execution.pk)
                    else:
                        with self.assertRaises(ValidationError) as error:
                            self.start(f"{key}-queued-{action_index}", rec)
                        self.assertEqual(error.exception.code, "BROKER_SUBMISSION_UNCONFIRMED")

                self.adapter.reset_mock()
                self.adapter.place_order.side_effect = None
                if outcome == "reject":
                    self.adapter.place_order.side_effect = BrokerIntegrationError(code="BROKER_INVALID_INPUT")
                elif outcome == "timeout":
                    self.adapter.place_order.side_effect = BrokerIntegrationError(code="BROKER_TIMEOUT")
                elif outcome == "malformed":
                    self.adapter.place_order.side_effect = ValueError("fixture malformed response")
                else:
                    order_id = {"ack": f"fixture-model-{index}", "empty": "", "whitespace": " \t\n"}[outcome]
                    self.adapter.place_order.return_value = OrderResponse(
                        broker_order_id=order_id, exchange_order_id=None, order_status="OPEN", filled_quantity=0,
                        pending_quantity=1, average_price=Decimal(0),
                    )

                services.process_assisted_execution_orders(execution.pk)
                after = ["replay", "redelivery"] + rng.choices(["replay", "redelivery"], k=4)
                rng.shuffle(after)
                for action in after:
                    if action == "replay":
                        replay, created = self.start(key, rec)
                        self.assertFalse(created)
                        self.assertEqual(replay.pk, execution.pk)
                    else:
                        services.process_assisted_execution_orders(execution.pk)
                self.adapter.place_order.assert_called_once()

                leg = execution.legs.get()
                if outcome in ("ack", "reject"):
                    # Existing policy permits a separately confirmed new
                    # request after a verified acknowledgement or rejection.
                    self.assertEqual(leg.execution_status, "PENDING" if outcome == "ack" else "FAILED")
                    self.assertEqual(leg.broker_orders.count(), int(outcome == "ack"))
                    later, created = self.start(f"{key}-new", rec)
                    self.assertTrue(created)
                    self.assertNotEqual(later.pk, execution.pk)
                    committed += Decimal("100")
                    self.assertEqual(TradeExecution.objects.filter(recommendation=rec).count(), 2)
                else:
                    self.assertEqual(leg.execution_status, "PENDING")
                    self.assertIn("check the broker order book", leg.remarks)
                    self.assertFalse(leg.broker_orders.exists())
                    with self.assertRaises(ValidationError) as error:
                        self.start(f"{key}-new", rec)
                    self.assertEqual(error.exception.code, "BROKER_SUBMISSION_UNCONFIRMED")
                    self.assertEqual(TradeExecution.objects.filter(recommendation=rec).count(), 1)
                self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, committed)
                self.adapter.place_order.assert_called_once()
        self.assertEqual(committed, Decimal("4000"))
