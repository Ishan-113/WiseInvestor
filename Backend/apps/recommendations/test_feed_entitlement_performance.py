"""Verify request-local list entitlement reuse without changing access decisions."""
import os
from datetime import timedelta
from statistics import median
from time import perf_counter
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.instruments.models import Exchange
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from . import views
from .models import Recommendation


class FeedEntitlementPerformanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(email="perfscope@example.invalid", is_verified=True)
        cls.other = User.objects.create_user(email="perfother@example.invalid", is_verified=True)
        cls.exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        now = timezone.now()
        for code, access, status, expiry in (
            ("PERF_GOLD", True, UserSubscription.Status.ACTIVE, 30),
            ("PERF_NO_ACCESS", False, UserSubscription.Status.ACTIVE, 30),
            ("PERF_EXPIRED", True, UserSubscription.Status.ACTIVE, -1),
            ("PERF_PENDING", True, UserSubscription.Status.PENDING, 30),
        ):
            plan = SubscriptionPlan.objects.create(plan_name=code, plan_code=code, price=100, recommendation_access=access)
            UserSubscription.objects.create(user=cls.user, subscription_plan=plan, status=status,
                                            start_date=now-timedelta(days=40), end_date=now+timedelta(days=expiry))
        recs = [(f"premium-{i}", Recommendation.Visibility.PREMIUM, "") for i in range(10)]
        recs += [("free", Recommendation.Visibility.FREE, "")]
        recs += [(label, Recommendation.Visibility.PLAN, required) for label, required in (
            ("gold", "PERF_GOLD"), ("blank", ""), ("no-access", "PERF_NO_ACCESS"),
            ("expired", "PERF_EXPIRED"), ("pending", "PERF_PENDING"), ("unknown", "PERF_UNKNOWN"),
        )]
        Recommendation.objects.bulk_create([
            Recommendation(recommendation_code=code, title=code, category=Recommendation.Category.EQUITY,
                           created_by=cls.user, exchange=cls.exchange, status=Recommendation.Status.PUBLISHED,
                           underlying_symbol="TEST", visibility=vis, required_plan_code=required)
            for code, vis, required in recs
        ])

    def get_feed(self, user, **params):
        api = APIClient()
        api.force_authenticate(user)
        response = api.get(reverse("recommendations:recommendation-list"), params)
        self.assertEqual(response.status_code, 200)
        return response.data

    def test_query_count_does_not_grow_with_identical_premium_requirements(self):
        counts = []
        for page_size in (1, 10):
            with CaptureQueriesContext(connection) as captured:
                result = self.get_feed(self.user, visibility="PREMIUM", page_size=page_size)
            counts.append(sum('FROM "user_subscriptions"' in q["sql"] for q in captured))
            self.assertEqual(len(result["results"]), page_size)
            self.assertTrue(all(not rec["is_locked"] for rec in result["results"]))
        self.assertEqual(counts, [1, 1])

    def test_exact_entitlements_and_cache_never_crosses_requests_or_users(self):
        enabled = {rec["recommendation_code"]:not rec["is_locked"] for rec in self.get_feed(self.user, page_size=100)["results"]}
        self.assertTrue(enabled["free"] and enabled["gold"] and enabled["blank"])
        self.assertTrue(all(enabled[f"premium-{i}"] for i in range(10)))
        for label in ("no-access", "expired", "pending", "unknown"):
            self.assertFalse(enabled[label], label)
        other = {rec["recommendation_code"]:not rec["is_locked"] for rec in self.get_feed(self.other, page_size=100)["results"]}
        self.assertEqual({code for code, unlocked in other.items() if unlocked}, {"free"})
        UserSubscription.objects.filter(user=self.user, subscription_plan__plan_code="PERF_GOLD").update(status=UserSubscription.Status.CANCELLED)
        self.assertTrue(all(rec["is_locked"] for rec in self.get_feed(self.user, visibility="PREMIUM")["results"]))

    def test_optional_legacy_benchmark(self):
        if not os.environ.get("WISE_FEED_PERF_BENCHMARK"):
            self.skipTest("Local opt-in benchmark")
        def old(**params):
            # Reproduce the exact original list serializer callback.
            with patch.object(views, "_recommendation_list_access", lambda user: lambda rec: views._check_rec_access(user, rec)):
                return self.get_feed(self.user, **params)
        self.assertEqual(old(page_size=100), self.get_feed(self.user, page_size=100))
        params = {"visibility": "PREMIUM", "page_size": 10}
        self.assertEqual(old(**params), self.get_feed(self.user, **params))
        times = {"old": [], "new": []}
        for _ in range(3):
            for mode, invoke in (("old", lambda: old(**params)), ("new", lambda: self.get_feed(self.user, **params))):
                with CaptureQueriesContext(connection) as captured:
                    start = perf_counter()
                    invoke()
                    elapsed = (perf_counter() - start) * 1000
                times[mode].append((round(elapsed,3), len(captured), sum('FROM "user_subscriptions"' in q["sql"] for q in captured)))
        before, after = (median(r[0] for r in times[k]) for k in ("old", "new"))
        print(f"BENCHMARK premium feed (10 cards): old={times['old']}; new={times['new']}; median {before:.3f}ms -> {after:.3f}ms ({before/after:.2f}x)", flush=True)
