"""Offline tests for cumulative daily entry authorization, no real orders."""
from datetime import date, timedelta
from decimal import Decimal
from itertools import product
from types import SimpleNamespace
from django.test import TestCase
from django.contrib.auth import get_user_model
from apps.organizations.models import Organization
from common.exceptions import ValidationError
from .entry_limits import reserve, allowance, bounded_value, quantity_ceiling
from .models import DailyEntryBudget, StrategyQuantityLimit

class EntryLimitTests(TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_user(email="budget-fixture@example.test", password="fixture")
        self.org=Organization.objects.create(slug="budget-fixture",name="Budget fixture",code="BUDGET-FIX")
        self.day=date(2026,12,24)

    def test_cumulative_limit_across_requests_and_next_day(self):
        reserve(self.user.pk,Decimal("60000"),day=self.day)
        reserve(self.user.pk,Decimal("40000"),day=self.day)
        self.assertEqual(Decimal(allowance(self.user.pk,self.day)["remaining"]),0)
        with self.assertRaises(ValidationError):
            reserve(self.user.pk,Decimal("1"),day=self.day)
        self.assertEqual(DailyEntryBudget.objects.get(user=self.user,day=self.day).committed,Decimal("100000"))
        reserve(self.user.pk,Decimal("100000"),day=date(2026,12,25))
        self.assertEqual(DailyEntryBudget.objects.filter(user=self.user).count(),2)

    def test_bounded_reservation_model(self):
        """Model-check short request sequences against the DB-only reservation API.

        Scope: serial positive/invalid whole-rupee requests without broker fills.
        This does not prove every concurrent database schedule or broker state.
        """
        cap = Decimal("100000")  # Independent specification of the user-facing cap.
        amounts = tuple(Decimal(n) for n in (0, 1, 40000, 60000, 100000, 100001))
        other = get_user_model().objects.create_user(email="budget-other@example.test", password="fixture")
        first_day = self.day + timedelta(days=1)
        reserve(other.pk, Decimal("12500"), day=first_day)
        reserve(self.user.pk, Decimal("777"), day=self.day)
        accepted = rejected = 0
        for index, requests in enumerate(product(amounts, repeat=3)):
            day = first_day + timedelta(days=index)
            expected = Decimal(0)
            for step, amount in enumerate(requests):
                with self.subTest(sequence=index, step=step, amount=amount):
                    if amount > 0 and expected + amount <= cap:
                        result = reserve(self.user.pk, amount, day=day)
                        self.assertEqual(Decimal(result["amount"]), amount)
                        self.assertEqual(result["day"], day.isoformat())
                        expected += amount
                        accepted += 1
                    else:
                        with self.assertRaises(ValidationError):
                            reserve(self.user.pk, amount, day=day)
                        rejected += 1
                    actual = allowance(self.user.pk, day)
                    self.assertEqual(Decimal(actual["cap"]), cap)
                    self.assertEqual(Decimal(actual["used"]), expected)
                    self.assertEqual(Decimal(actual["remaining"]), cap - expected)
                    self.assertLessEqual(expected, cap)
            self.assertEqual(Decimal(allowance(other.pk, first_day)["used"]), Decimal("12500"))
            self.assertEqual(Decimal(allowance(self.user.pk, self.day)["used"]), Decimal("777"))
        self.assertEqual((accepted, rejected), (308, 340))

    def test_strategy_quantity_and_bounded_price(self):
        rec=SimpleNamespace(recommendation_code="V55-SIGNAL-FIXTURE")
        inst=SimpleNamespace(instrument_type="EQ",lot_size=1)
        leg=SimpleNamespace(instrument=inst,recommended_quantity=100,quantity_type="UNITS",transaction_type="BUY")
        limit=StrategyQuantityLimit.objects.create(organization=self.org,strategy_code="v55-long",max_quantity=20)
        self.assertEqual(quantity_ceiling(rec,leg,self.org.pk),20)
        entry={"leg":leg,"instrument":inst,"requested_quantity":20,"order_type":"LIMIT","limit_price":Decimal("500")}
        self.assertEqual(bounded_value(rec,[entry],self.org.pk),Decimal("10000"))
        with self.assertRaises(ValidationError):
            bounded_value(rec,[entry,entry],self.org.pk)
        for override in [{"requested_quantity":21},{"order_type":"MARKET"},{"limit_price":None}]:
            with self.assertRaises(ValidationError):
                bounded_value(rec,[{**entry,**override}],self.org.pk)
        limit.max_quantity=200
        limit.save()
        self.assertEqual(quantity_ceiling(rec,leg,self.org.pk),100)
        leg.transaction_type="SELL"
        with self.assertRaises(ValidationError):
            bounded_value(rec,[entry],self.org.pk)
        leg.transaction_type="BUY"
        inst.instrument_type="OPT"
        with self.assertRaises(ValidationError):
            bounded_value(rec,[entry],self.org.pk)

    def test_invalid_cap_does_not_create_budget(self):
        for value in (0,-1,"NaN",100001):
            with self.assertRaises(ValidationError):
                reserve(self.user.pk,value,day=self.day)
        self.assertEqual(DailyEntryBudget.objects.filter(user=self.user,day=self.day,committed__gt=0).count(),0)
