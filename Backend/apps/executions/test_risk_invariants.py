"""Bounded serial property checks against an independent integer-tick oracle.

All records are synthetic, and no dispatch or broker adapter is involved.
Passing these cases is not proof of every production database schedule.
"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import random
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.brokers.models import Broker, UserBrokerAccount
from apps.executions.entry_limits import allowance, reserve
from apps.executions.models import DailyEntryBudget, TradeExecution, TradeExecutionLeg
from apps.instruments.models import Exchange, Instrument
from apps.orders.models import BrokerOrder
from apps.recommendations.models import Recommendation, RecommendationLeg
from common.exceptions import ValidationError


# The public INR 100,000 cap and four-decimal currency precision are the spec;
# don't import or derive these from the implementation under test.
CAP_TICKS = 1_000_000_000
IST = ZoneInfo("Asia/Kolkata")
SEED = 20261225


def money(ticks):
    return Decimal(ticks).scaleb(-4)


class FractionalBudgetInvariantTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(email="fractional-budget@example.test")
        self.day = date(2026, 12, 25)

    def assert_used(self, day, ticks):
        state = allowance(self.user.pk, day)
        self.assertEqual(Decimal(state["cap"]), money(CAP_TICKS))
        self.assertEqual(Decimal(state["used"]), money(ticks))
        self.assertEqual(Decimal(state["remaining"]), money(max(0, CAP_TICKS - ticks)))

    def test_exact_fractional_cap_boundary_regression(self):
        for ticks in (100_001_000, 200_002_000, 699_997_000):
            reserve(self.user.pk, money(ticks), day=self.day)
        self.assert_used(self.day, CAP_TICKS)
        with self.assertRaises(ValidationError):
            reserve(self.user.pk, money(1), day=self.day)

    def test_seeded_fractional_partitions_against_integer_oracle(self):
        rng = random.Random(SEED)
        accepted = denied = 0
        for index in range(48):
            day = self.day + timedelta(days=index)
            cuts = [0, *sorted(rng.sample(range(1, CAP_TICKS), 3)), CAP_TICKS]
            pieces = [right - left for left, right in zip(cuts, cuts[1:])]
            rng.shuffle(pieces)
            used = 0
            for step, piece in enumerate(pieces):
                with self.subTest(seed=SEED, partition=index, step=step, ticks=piece):
                    # Independent spec: exceeding the remaining cap by a single
                    # ledger quantum must fail without consuming any budget.
                    with self.assertRaises(ValidationError):
                        reserve(self.user.pk, money(CAP_TICKS - used + 1), day=day)
                    denied += 1
                    self.assert_used(day, used)
                    result = reserve(self.user.pk, money(piece), day=day)
                    self.assertEqual(Decimal(result["amount"]), money(piece))
                    used += piece
                    accepted += 1
                    self.assert_used(day, used)
            self.assertEqual(used, CAP_TICKS)
            with self.assertRaises(ValidationError):
                reserve(self.user.pk, money(1), day=day)
            denied += 1
        self.assertEqual((accepted, denied), (192, 240))

    def test_sub_quantum_amount_cannot_be_silently_rounded(self):
        for amount in ("0.00001", "100.00001", "99999.99999"):
            with self.subTest(amount=amount), self.assertRaises(ValidationError):
                reserve(self.user.pk, Decimal(amount), day=self.day)
        self.assert_used(self.day, 0)


class CarryForwardInvariantTests(TestCase):
    def setUp(self):
        self.analyst = get_user_model().objects.create_user(email="carry-analyst@example.test")
        self.broker = Broker.objects.get(broker_code="ZERODHA", organization=None)
        self.mock = Broker.objects.get(broker_code="MOCK", organization=None)
        self.exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        self.instrument = Instrument.objects.create(exchange=self.exchange, instrument_token="carry-fixture",
                                                    trading_symbol="CARRY", instrument_type="EQ")
        self.rec = Recommendation.objects.create(title="Carry fixture", recommendation_code="CARRY-FIXTURE",
                                                underlying_symbol="CARRY", exchange=self.exchange,
                                                created_by=self.analyst)
        self.rec_leg = RecommendationLeg.objects.create(recommendation=self.rec, instrument=self.instrument,
                                                       transaction_type="BUY", leg_number=1,
                                                       recommended_quantity=500)
        self.day = date(2026, 12, 25)
        self.midnight = datetime.combine(self.day, time.min, tzinfo=IST)

    def leg(self, user, account, ref, when, price, qty, *, status="PENDING", filled=0, average=0,
            executed=None, mark=None, mode="ASSISTED", broker_order=False):
        execution = TradeExecution.objects.create(
            user=user, user_broker_account=account, recommendation=self.rec,
            execution_code=f"CARRY-{ref}", idempotency_key=f"fixture-{ref}", execution_mode=mode,
            recommendation_snapshot={"entry_budget": mark} if mark else {},
        )
        TradeExecution.objects.filter(pk=execution.pk).update(initiated_at=when)
        leg = TradeExecutionLeg.objects.create(
            trade_execution=execution, recommendation_leg=self.rec_leg, instrument=self.instrument,
            leg_number=1, transaction_type="BUY", order_type="LIMIT", requested_quantity=qty,
            filled_quantity=filled, limit_price=money(price), average_fill_price=money(average),
            execution_status=status, executed_at=executed,
        )
        if broker_order:
            BrokerOrder.objects.create(trade_execution_leg=leg, user_broker_account=account,
                                       broker_order_id=f"CARRY-{ref}", trading_symbol="CARRY",
                                       transaction_type="BUY", quantity=qty)

    def test_seeded_ist_day_carry_forward_reservations(self):
        rng = random.Random(SEED + 1)
        prior = self.midnight - timedelta(microseconds=1)
        today = self.midnight
        next_day = self.midnight + timedelta(days=1)
        for index in range(16):
            user = get_user_model().objects.create_user(email=f"carry-{index}@example.test")
            account_a = UserBrokerAccount.objects.create(user=user, broker=self.broker, broker_client_id=f"a-{index}")
            account_b = UserBrokerAccount.objects.create(user=user, broker=self.broker, broker_client_id=f"b-{index}")
            mock_account = UserBrokerAccount.objects.create(user=user, broker=self.mock, broker_client_id=f"m-{index}")

            price = rng.randint(1_000_001, 2_500_000)
            qty = rng.randint(2, 18)
            filled = rng.randint(1, qty)
            extra = rng.randint(1, 2500)
            marked_amount = price * qty
            mark = reserve(user.pk, money(marked_amount), day=self.day)
            self.leg(user, account_a, f"marked-{index}", today, price, qty, status="PARTIAL",
                     filled=filled, average=price + extra, mark=mark)
            # Accepted initial value remains committed, plus higher verified
            # fill price on filled units only (never recycle on cancellation).
            expected = marked_amount + extra * filled

            carry_qty = rng.randint(1, 20)
            self.leg(user, account_b, f"pending-{index}", prior, price, carry_qty)
            expected += price * carry_qty

            late_qty = rng.randint(1, 20)
            self.leg(user, account_b, f"late-{index}", prior, price, late_qty, status="FILLED",
                     filled=late_qty, average=price + extra, executed=today)
            expected += (price + extra) * late_qty

            # Unrelated historical completion, future session, manual/demo,
            # and unacknowledged legacy cancellation cannot consume this day.
            self.leg(user, account_b, f"past-{index}", prior, price, 5, status="FILLED",
                     filled=5, average=price, executed=prior)
            self.leg(user, account_b, f"future-{index}", next_day, price, 7)
            self.leg(user, account_b, f"manual-{index}", today, price, 50, mode="MANUAL")
            self.leg(user, mock_account, f"mock-{index}", today, price, 60)
            self.leg(user, account_b, f"cancel-{index}", today, price, 9, status="CANCELLED")

            # Pre-ledger failed orders with a broker acknowledgement are
            # conservatively charged as historical authorization, not refunded.
            self.leg(user, account_b, f"rejected-{index}", today, price, 2,
                     status="FAILED", broker_order=True)
            expected += price * 2

            with self.subTest(seed=SEED + 1, scenario=index, used_ticks=expected):
                state = allowance(user.pk, self.day)
                self.assertEqual(Decimal(state["used"]), money(expected))
                remaining = CAP_TICKS - expected
                self.assertGreater(remaining, 0)
                with self.assertRaises(ValidationError):
                    reserve(user.pk, money(remaining + 1), day=self.day)
                self.assertEqual(Decimal(allowance(user.pk, self.day)["used"]), money(expected))
                reserve(user.pk, money(remaining), day=self.day)
                self.assertEqual(Decimal(allowance(user.pk, self.day)["remaining"]), Decimal(0))
                self.assertEqual(DailyEntryBudget.objects.get(user=user, day=self.day).committed,
                                 money(marked_amount + remaining))
                with self.assertRaises(ValidationError):
                    reserve(user.pk, money(1), day=self.day)

    def test_impossible_verified_overfill_denies_further_entry(self):
        user = get_user_model().objects.create_user(email="overfill-fixture@example.test")
        account = UserBrokerAccount.objects.create(user=user, broker=self.broker, broker_client_id="overfill")
        mark = reserve(user.pk, Decimal("90000"), day=self.day)
        # A malformed upstream report: 500 shares marked filled for a 450-share
        # authorization. Preserve the record, but don't infer spare capital.
        self.leg(user, account, "overfill", self.midnight, 2_000_000, 450, status="FILLED",
                 filled=500, average=2_000_000, mark=mark, broker_order=True)
        with self.assertRaises(ValidationError) as error:
            reserve(user.pk, money(1), day=self.day)
        self.assertEqual(error.exception.code, "ENTRY_TURNOVER_UNVERIFIED")
        self.assertEqual(DailyEntryBudget.objects.get(user=user, day=self.day).committed, Decimal("90000"))

    def test_legitimate_higher_partial_fill_price_allows_exact_remaining_budget(self):
        user = get_user_model().objects.create_user(email="valid-partial-fixture@example.test")
        account = UserBrokerAccount.objects.create(user=user, broker=self.broker, broker_client_id="valid-partial")
        mark = reserve(user.pk, Decimal("90000"), day=self.day)
        self.leg(user, account, "valid-partial", self.midnight, 2_000_000, 450, status="PARTIAL",
                 filled=200, average=2_050_000, mark=mark, broker_order=True)
        # 450 shares reserved at INR 200 plus 200 confirmed fills at INR 5
        # above the limit: INR 91,000 consumed, INR 9,000 remains.
        self.assertEqual(Decimal(allowance(user.pk, self.day)["remaining"]), Decimal("9000"))
        reserve(user.pk, Decimal("9000"), day=self.day)
        with self.assertRaises(ValidationError):
            reserve(user.pk, money(1), day=self.day)
