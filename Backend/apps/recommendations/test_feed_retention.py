from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.instruments.models import Exchange
from apps.recommendations.models import Recommendation


class RecommendationFeedRetentionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(email="retention@example.test", is_verified=True)
        cls.exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name":"NSE"})
        cls.now = datetime(2026, 12, 23, 15, 53, tzinfo=ZoneInfo("Asia/Kolkata"))

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def rec(self, code, **kwargs):
        return Recommendation.objects.create(
            recommendation_code=code, title=code, category=Recommendation.Category.EQUITY,
            exchange=self.exchange, underlying_symbol="TEST", created_by=self.user,
            status=kwargs.pop("status", Recommendation.Status.PUBLISHED), **kwargs,
        )

    def test_feed_expires_after_seven_days_without_deleting_history(self):
        old = self.rec("OLD_TIMESTAMP", entry_end=self.now-timedelta(days=7))
        recent = self.rec("RECENT_TIMESTAMP", entry_end=self.now-timedelta(days=7)+timedelta(seconds=1))
        old_date = self.rec("OLD_DATE", expiry_date=self.now.date()-timedelta(days=8))
        recent_date = self.rec("RECENT_DATE", expiry_date=self.now.date()-timedelta(days=7))
        active = self.rec("ACTIVE_NO_DEADLINE")
        cancelled = self.rec("CANCELLED", entry_end=self.now-timedelta(days=30), status=Recommendation.Status.CANCELLED)
        earlier_deadline = self.rec("EARLIER_DEADLINE", entry_end=self.now+timedelta(days=1), expiry_date=old_date.expiry_date)
        with patch("apps.recommendations.views.timezone.now", return_value=self.now):
            response = self.api.get(reverse("recommendations:recommendation-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 4)
        visible = {r["recommendation_code"]:r for r in response.data["results"]}
        self.assertEqual(set(visible), {recent.recommendation_code, recent_date.recommendation_code, active.recommendation_code, cancelled.recommendation_code})
        self.assertIsNotNone(visible[recent.recommendation_code]["entry_end"])
        self.assertEqual(Recommendation.objects.count(), 7)
        detail = self.api.get(reverse("recommendations:recommendation-detail", kwargs={"rec_id":old.pk}))
        self.assertEqual(detail.status_code, 200)
        self.assertTrue(Recommendation.objects.filter(pk__in=[old.pk, old_date.pk, earlier_deadline.pk]).count()==3)
