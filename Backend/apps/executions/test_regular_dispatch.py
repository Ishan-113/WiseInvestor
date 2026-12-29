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

    def test_hybrid_cannot_bypass_review_through_regular_dispatch(self):
        from apps.recommendations.services import update_recommendation
        rec = self.recommendation("v55-hybrid-2026-12-29-TEST")
        with self.assertRaises(ValidationError):
            update_recommendation(recommendation=rec, updated_by=self.user, validated_data={"recommendation_code":"OTHER"})
        with self.assertRaises(ValidationError) as error:
            self.start("hybrid", rec)
        self.assertEqual(error.exception.code, "HYBRID_REVIEW_UNAVAILABLE")
        self.adapter.place_order.assert_not_called()
        self.assertFalse(TradeExecution.objects.filter(recommendation=rec).exists())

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

    def test_read_only_worker_cannot_erase_a_concurrent_submission_claim(self):
        execution, _ = self.start("stale-read")
        leg = execution.legs.get()

        def disabled_after_prefetch(account):
            # Another worker has claimed the leg but has no broker acknowledgement yet.
            execution.legs.filter(pk=leg.pk).update(remarks=services._HOSTED_SUBMISSION_STARTED)
            return {"orders": False}

        with patch.object(services, "account_capabilities", side_effect=disabled_after_prefetch):
            with self.assertRaises(services.BrokerOperationNotSupportedError):
                services.process_assisted_execution_orders(execution.pk)
        leg.refresh_from_db()
        self.assertEqual(leg.execution_status, "PENDING")
        self.assertEqual(leg.remarks, services._HOSTED_SUBMISSION_STARTED)
        services.process_assisted_execution_orders(execution.pk)
        self.adapter.place_order.assert_not_called()
        with self.assertRaises(ValidationError) as error:
            self.start("replacement")
        self.assertEqual(error.exception.code, "BROKER_SUBMISSION_UNCONFIRMED")
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("100"))

    def test_read_only_worker_preserves_a_pending_acknowledged_order(self):
        execution, _ = self.start("acknowledged")
        leg = execution.legs.get()
        BrokerOrder.objects.create(
            trade_execution_leg=leg, user_broker_account=self.account,
            broker_order_id="fixture-accepted", trading_symbol="TEST", transaction_type="BUY",
            quantity=1, pending_quantity=1,
        )
        with patch.object(services, "account_capabilities", return_value={"orders": False}):
            with self.assertRaises(services.BrokerOperationNotSupportedError):
                services.process_assisted_execution_orders(execution.pk)
        leg.refresh_from_db()
        self.assertEqual(leg.execution_status, "PENDING")
        self.assertEqual(leg.broker_orders.get().broker_order_id, "fixture-accepted")
        self.adapter.place_order.assert_not_called()

    def test_read_only_worker_still_fails_an_unclaimed_leg(self):
        execution, _ = self.start("disabled")
        with patch.object(services, "account_capabilities", return_value={"orders": False}):
            with self.assertRaises(services.BrokerOperationNotSupportedError):
                services.process_assisted_execution_orders(execution.pk)
        self.assertEqual(execution.legs.get().execution_status, "FAILED")
        self.adapter.place_order.assert_not_called()

    def test_queued_entry_rejects_changed_recommendation_and_credentials(self):
        for field in ("status", "version", "credential_version"):
            with self.subTest(field=field):
                rec = self.recommendation("REC-" + field)
                execution, _ = self.start(field, rec)
                if field == "credential_version":
                    UserBrokerAccount.objects.filter(pk=self.account.pk).update(credential_version=99)
                else:
                    Recommendation.objects.filter(pk=rec.pk).update(**{field: "CANCELLED" if field == "status" else 99})
                services.process_assisted_execution_orders(execution.pk)
                self.adapter.place_order.assert_not_called()
                self.assertEqual(execution.legs.get().execution_status, "FAILED")

    def test_delayed_trade_book_and_older_order_book_do_not_duplicate_or_undo_fill(self):
        from integrations.brokers.base import TradeBookEntry
        execution, _ = self.start("delayed-fill")
        accepted = OrderResponse(
            broker_order_id="test-1", exchange_order_id=None, order_status="COMPLETE",
            filled_quantity=1, pending_quantity=0, average_price=Decimal("100"),
        )
        self.adapter.place_order.return_value = accepted
        self.adapter.get_trade_book.return_value = []
        services.process_assisted_execution_orders(execution.pk)
        self.adapter.get_order_book.return_value = [accepted]
        self.adapter.get_trade_book.return_value = [
            TradeBookEntry("test-1", "real-fixture-id", "TEST", "BUY", 1, Decimal("100"), timezone.now())
        ]
        for _ in range(2):
            services.reconcile_execution(execution=execution)
        order = execution.legs.get().broker_orders.get()
        with self.subTest(case="duplicates"):
            self.assertEqual(list(order.fills.values_list("broker_trade_id", flat=True)), ["real-fixture-id"])
        self.adapter.get_order_book.return_value = [OrderResponse(
            broker_order_id="test-1", exchange_order_id=None, order_status="OPEN",
            filled_quantity=0, pending_quantity=1, average_price=Decimal(0),
        )]
        services.reconcile_execution(execution=execution)
        order.refresh_from_db()
        self.assertEqual((order.order_status, order.filled_quantity), ("COMPLETE", 1))
        self.assertEqual(execution.legs.get().filled_quantity, 1)
        self.adapter.place_order.assert_called_once()

    def test_same_key_cannot_replay_another_account_or_mode(self):
        from common.exceptions import IdempotencyConflictError
        self.start("bound")
        for account, mode in ((self.account.pk + 1, "ASSISTED"), (self.account.pk, "MANUAL")):
            with self.subTest(mode=mode), self.assertRaises(IdempotencyConflictError):
                services.initiate_execution(user=self.user, recommendation=self.rec,
                    user_broker_account_id=account, execution_mode=mode, idempotency_key="bound")
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("100"))

    def test_worker_rejects_non_assisted_tasks_and_missing_review_identity(self):
        for mode in ("MANUAL", "AUTOMATED", "ASSISTED"):
            with self.subTest(mode=mode):
                self.adapter.reset_mock()
                execution, _ = self.start(mode, self.recommendation("REC-" + mode))
                execution.execution_mode = mode
                if mode == "ASSISTED":
                    execution.recommendation_snapshot.pop("broker_credential_version")
                execution.save()
                services.process_assisted_execution_orders(execution.pk)
                self.adapter.place_order.assert_not_called()

    def test_later_fills_do_not_reopen_terminal_or_regress_partial_status(self):
        for previous, reported in (("CANCELLED", "PARTIAL"), ("PARTIAL", "OPEN")):
            with self.subTest(previous=previous):
                rec = self.recommendation("REC-" + previous)
                rec.legs.update(recommended_quantity=3)
                execution, _ = self.start(previous, rec)
                order = BrokerOrder.objects.create(
                    trade_execution_leg=execution.legs.get(), user_broker_account=self.account,
                    broker_order_id="test-" + previous, trading_symbol="TEST", transaction_type="BUY",
                    quantity=3, filled_quantity=1, order_status=previous,
                )
                self.adapter.get_order_book.return_value = [OrderResponse(
                    broker_order_id=order.broker_order_id, exchange_order_id=None, order_status=reported,
                    filled_quantity=2, pending_quantity=1, average_price=Decimal("99"),
                )]
                self.adapter.get_trade_book.return_value = []
                services.reconcile_execution(execution=execution)
                order.refresh_from_db()
                self.assertEqual((order.order_status, order.filled_quantity), (previous, 2))
                self.assertEqual(execution.legs.get().filled_quantity, 2)

    def test_reconcile_during_trade_book_read_wins_over_dispatch_response(self):
        self.rec.legs.update(recommended_quantity=2)
        execution, _ = self.start("interleave")
        self.adapter.place_order.return_value = OrderResponse(
            broker_order_id="test-interleave", exchange_order_id=None, order_status="PARTIAL",
            filled_quantity=1, pending_quantity=1, average_price=Decimal("99"),
        )
        self.adapter.get_order_book.return_value = [OrderResponse(
            broker_order_id="test-interleave", exchange_order_id=None, order_status="COMPLETE",
            filled_quantity=2, pending_quantity=0, average_price=Decimal("100"),
        )]
        def reconcile_first():
            self.adapter.get_trade_book.side_effect = None
            self.adapter.get_trade_book.return_value = []
            services.reconcile_execution(execution=execution)
            return []
        self.adapter.get_trade_book.side_effect = reconcile_first
        services.process_assisted_execution_orders(execution.pk)
        leg = execution.legs.get()
        self.assertEqual((leg.execution_status, leg.filled_quantity), ("FILLED", 2))

    def test_automated_never_reserves_even_if_flag_enabled(self):
        with self.captureOnCommitCallbacks() as callbacks, self.settings(FEATURE_FLAGS={"AUTOMATED_EXECUTION_ENABLED": True}), self.assertRaises(services.FeatureDisabledError):
            services.initiate_execution(user=self.user, recommendation=self.rec,
                user_broker_account_id=self.account.pk, idempotency_key="disabled", execution_mode="AUTOMATED")
        self.assertFalse(TradeExecution.objects.exists())
        self.assertFalse(DailyEntryBudget.objects.exists())
        self.assertFalse(callbacks)

    def test_cancel_acknowledgement_requires_book_confirmation(self):
        from django.urls import reverse
        from rest_framework.test import APIClient
        execution, _ = self.start("cancel-open")
        order = BrokerOrder.objects.create(
            trade_execution_leg=execution.legs.get(), user_broker_account=self.account,
            broker_order_id="cancel-open", trading_symbol="TEST", transaction_type="BUY",
            quantity=1, pending_quantity=1, order_status="OPEN",
        )
        self.adapter.cancel_order.return_value = OrderResponse("cancel-open", None, "CANCELLED", 0, 0, Decimal("0"))
        self.adapter.get_trade_book.return_value = []
        api = APIClient()
        api.force_authenticate(self.user)
        for book in ([], [OrderResponse("cancel-open", None, "OPEN", 0, 1, Decimal("0"))], BrokerIntegrationError(code="BROKER_TIMEOUT")):
            with self.subTest(book=book), patch("apps.orders.views.account_capabilities", return_value={"orders": True}):
                self.adapter.get_order_book.side_effect = [book]
                response = api.post(reverse("orders:order-cancel", kwargs={"order_id": order.pk}), {}, format="json")
                self.assertEqual(response.status_code == 200, isinstance(book, list))
                order.refresh_from_db()
                self.assertEqual((order.order_status, order.pending_quantity), ("OPEN", 1))

    def test_cancellation_response_cannot_overwrite_a_completed_fill(self):
        from django.urls import reverse
        from rest_framework.test import APIClient
        execution, _ = self.start("cancel-race")
        order = BrokerOrder.objects.create(
            trade_execution_leg=execution.legs.get(), user_broker_account=self.account,
            broker_order_id="cancel-race", trading_symbol="TEST", transaction_type="BUY",
            quantity=1, pending_quantity=1, order_status="OPEN",
        )
        def cancel_after_fill(_):
            BrokerOrder.objects.filter(pk=order.pk).update(
                order_status="COMPLETE", filled_quantity=1, pending_quantity=0, average_price=100)
            return OrderResponse("cancel-race", None, "CANCELLED", 0, 0, Decimal("0"))
        self.adapter.cancel_order.side_effect = cancel_after_fill
        self.adapter.get_order_book.return_value = []
        self.adapter.get_trade_book.return_value = []
        api = APIClient()
        api.force_authenticate(self.user)
        with patch("apps.orders.views.account_capabilities", return_value={"orders": True}):
            response = api.post(reverse("orders:order-cancel", kwargs={"order_id": order.pk}), {}, format="json")
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual((order.order_status, order.filled_quantity), ("COMPLETE", 1))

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

    def test_outage_fences_late_delivery_and_requires_new_confirmation(self):
        from apps.executions.tasks import submit_execution_orders_task
        self.start("unrelated", self.recommendation("UNRELATED"))
        with patch.object(submit_execution_orders_task, "delay", side_effect=OSError("queue offline")) as send:
            with self.captureOnCommitCallbacks(execute=True):
                execution, _ = self.start("outage")
            replay, created = self.start("outage")
            self.assertFalse(created)
            self.assertEqual(replay.pk, execution.pk)
            self.assertEqual(replay.execution_status, "CANCELLED")
            self.assertEqual(replay.legs.get().execution_status, "CANCELLED")
            self.assertFalse(services.cancel_undispatched(execution.pk))
            services.process_assisted_execution_orders(execution.pk)
            send.assert_called_once()
            self.adapter.place_order.assert_not_called()
            self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("100"))
        replacement, created = self.start("fresh-confirmation")
        self.assertTrue(created)
        self.assertNotEqual(replacement.pk, replay.pk)
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("200"))

    def test_no_release_without_durable_pristine_batch(self):
        for case in ("legacy", "amount", "claim", "fill", "order", "missing-leg"):
            with self.subTest(case=case):
                execution, _ = self.start(case, self.recommendation("REC-" + case))
                before = DailyEntryBudget.objects.get(user=self.user).committed
                if case == "legacy":
                    execution.recommendation_snapshot["entry_budget"].pop("dispatch_state", None)
                if case == "amount":
                    execution.recommendation_snapshot["entry_budget"]["amount"] = "1"
                if case == "claim":
                    execution.legs.update(remarks=services._HOSTED_SUBMISSION_STARTED)
                if case == "fill":
                    execution.legs.update(filled_quantity=1)
                if case == "order":
                    BrokerOrder.objects.create(trade_execution_leg=execution.legs.get(),
                        user_broker_account=self.account, broker_order_id="orphan-order",
                        trading_symbol="TEST", transaction_type="BUY", quantity=1, pending_quantity=1)
                if case == "missing-leg":
                    execution.total_legs = 2
                execution.save()
                self.assertFalse(services.cancel_undispatched(execution.pk))
                self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, before)
                self.assertEqual(execution.legs.get().execution_status, "PENDING")

    def test_claim_survives_worker_crash_even_without_order_or_message(self):
        execution, _ = self.start("interrupted")
        self.adapter.place_order.side_effect = SystemExit("synthetic worker loss")
        with self.assertRaises(SystemExit):
            services.process_assisted_execution_orders(execution.pk)
        execution.refresh_from_db()
        self.assertEqual(execution.recommendation_snapshot["entry_budget"]["dispatch_state"], "CLAIMED")
        self.assertFalse(execution.legs.get().broker_orders.exists())
        # A display message is not the durable claim.
        execution.legs.update(remarks="")
        self.assertFalse(services.cancel_undispatched(execution.pk))
        services.process_assisted_execution_orders(execution.pk)
        self.adapter.place_order.assert_called_once()
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("100"))

    def test_wrong_day_cannot_release_another_days_reservation(self):
        from .entry_limits import day_at, reserve
        execution, _ = self.start("wrong-day")
        other = day_at(execution.initiated_at) - timedelta(days=1)
        reserve(self.user.pk, Decimal("250"), day=other)
        execution.recommendation_snapshot["entry_budget"]["day"] = other.isoformat()
        execution.save(update_fields=["recommendation_snapshot"])
        self.assertFalse(services.cancel_undispatched(execution.pk))
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user, day=other).committed, Decimal("250"))

    def test_recovery_rolls_back_the_whole_batch_if_persistence_fails(self):
        execution, _ = self.start("atomic-release")
        with patch.object(TradeExecution, "save", side_effect=RuntimeError("interruption")):
            with self.assertRaises(RuntimeError):
                services.cancel_undispatched(execution.pk)
        self.assertEqual(execution.legs.get().execution_status, "PENDING")
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("100"))
        self.assertTrue(services.cancel_undispatched(execution.pk))

    def test_interrupted_publish_operator_recovery_is_scoped_and_idempotent(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        execution, _ = self.start("interrupted")
        self.adapter.get_order_book.return_value = []
        self.adapter.get_trade_book.return_value = []
        services.reconcile_execution(execution=execution)
        execution.refresh_from_db()
        self.assertEqual(execution.execution_status, "PENDING")
        args = ["cancel_undispatched", execution.execution_code]
        with self.assertRaises(CommandError):
            call_command(*args, user_id=self.user.pk + 1, apply=True)
        call_command(*args, user_id=self.user.pk)
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("100"))
        call_command(*args, user_id=self.user.pk, apply=True)
        with self.assertRaises(CommandError):
            call_command(*args, user_id=self.user.pk, apply=True)
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user).committed, Decimal("0"))
        services.process_assisted_execution_orders(execution.pk)
        self.adapter.place_order.assert_not_called()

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
