from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from queue import Queue
from threading import Barrier
from time import monotonic, sleep
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.db import connection, connections, transaction
from django.test import TransactionTestCase

from apps.brokers.models import Broker, UserBrokerAccount
from apps.executions import services
from apps.executions.models import TradeExecution, TradeExecutionLeg
from apps.instruments.models import Exchange, Instrument
from apps.recommendations.models import Recommendation
from integrations.brokers.base import OrderResponse


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locking")
class ExecutionConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(email="concurrency@example.test")
        exchange, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "NSE"},
        )
        instrument = Instrument.objects.create(
            exchange=exchange, instrument_token="fixture", trading_symbol="FIXTURE",
            instrument_type="EQ",
        )
        self.rec = Recommendation.objects.create(
            recommendation_code="CONCURRENT-FIXTURE", title="Fixture",
            underlying_symbol="FIXTURE", exchange=exchange, created_by=self.user,
            status=Recommendation.Status.PUBLISHED,
        )
        self.leg = self.rec.legs.create(
            instrument=instrument, leg_number=1, transaction_type="BUY",
            recommended_quantity=1, product_type="CNC",
        )

    def test_same_manual_request_key_returns_one_execution_to_both_callers(self):
        ready = Barrier(2, timeout=10)

        def initiate():
            first_lookup = True

            def synchronize_read(execute, sql, params, many, context):
                nonlocal first_lookup
                result = execute(sql, params, many, context)
                if first_lookup and sql.startswith("SELECT") and "repeat-fixture-key" in (params or ()):
                    first_lookup = False
                    ready.wait()
                return result

            try:
                with connections["default"].execute_wrapper(synchronize_read):
                    execution, created = services.initiate_execution(
                        user=self.user, recommendation=self.rec, execution_mode="MANUAL",
                        idempotency_key="repeat-fixture-key",
                    )
                    return execution.pk, created
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: initiate(), range(2)))
        self.assertCountEqual([created for _, created in results], [True, False])
        self.assertEqual(results[0][0], results[1][0])
        self.assertEqual(TradeExecution.objects.count(), 1)

    def test_concurrent_workers_claim_a_guarded_leg_once(self):
        broker = Broker.objects.get(broker_code="UPSTOX", organization=None)
        account = UserBrokerAccount.objects.create(user=self.user, broker=broker)
        execution = TradeExecution.objects.create(
            execution_code="CONCURRENT-DISPATCH", user=self.user, recommendation=self.rec,
            user_broker_account=account, idempotency_key="dispatch-fixture-key",
        )
        execution.legs.create(
            recommendation_leg=self.leg, instrument=self.leg.instrument, leg_number=1,
            transaction_type="BUY", product_type="CNC", order_type="LIMIT",
            limit_price=100, requested_quantity=1,
        )
        ready = Barrier(2, timeout=10)
        backend_pids = Queue()
        adapter = Mock()
        adapter.place_order.return_value = OrderResponse(
            "mock-order", None, "OPEN", 0, 1, Decimal("0"),
        )

        def dispatch():
            def synchronize_claim(execute, sql, params, many, context):
                if (
                    sql.startswith("SELECT")
                    and 'FROM "trade_execution_legs"' in sql
                    and "FOR UPDATE" in sql
                ):
                    ready.wait()
                return execute(sql, params, many, context)

            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    backend_pids.put(cursor.fetchone()[0])
                with connections["default"].execute_wrapper(synchronize_claim):
                    services.process_assisted_execution_orders(execution.pk)
            finally:
                connections["default"].close()

        with (
            patch.object(services.BrokerAdapterFactory, "get_adapter_for_account", return_value=adapter),
            patch.object(services, "account_capabilities", return_value={"orders": True}),
            patch.object(services, "_broker_order_mapping", return_value=None),
            patch("apps.analytics.services.recalculate_strategy_pnl"),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            with transaction.atomic():
                execution.legs.select_for_update().get()
                workers = [pool.submit(dispatch) for _ in range(2)]
                pids = [backend_pids.get(timeout=10) for _ in workers]
                deadline = monotonic() + 10
                with connection.cursor() as cursor:
                    while monotonic() < deadline:
                        cursor.execute(
                            "SELECT cardinality(pg_blocking_pids(%s)), cardinality(pg_blocking_pids(%s))",
                            pids,
                        )
                        if all(cursor.fetchone()):
                            break
                        sleep(0.01)
                    else:
                        self.fail("Both dispatch claims should reach the locked leg.")
            for worker in workers:
                worker.result(timeout=10)
        adapter.place_order.assert_called_once()
        self.assertEqual(execution.legs.get().broker_orders.count(), 1)
