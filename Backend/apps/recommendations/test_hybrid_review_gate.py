"""Product entry-point checks for investor-initiated Hybrid trade review."""
import datetime as dt
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import ensure_default_role
from apps.brokers.models import Broker, UserBrokerAccount
from apps.executions import services as executions
from apps.executions.models import TradeExecution
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.hybrid_v55.review import prepare_hybrid_draft, review_is_current
from apps.recommendations.models import Recommendation
from apps.recommendations.services import transition_recommendation_status
from apps.recommendations.strategy_models import StrategyAssignment, StrategyDefinition
from apps.recommendations.v55 import paper
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from common.exceptions import ValidationError
from integrations.brokers.base import OrderResponse


@override_settings(HYBRID_KITE_PIPELINE_ENABLED=True)
class HybridReviewGateTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="HyOrg", slug="hy-org", code="HYORG")
        self.analyst = User.objects.create_user(email="analyst@hy.test", is_verified=True)
        self.investor = User.objects.create_user(email="inv@hy.test", is_verified=True)
        OrganizationMembership.objects.create(user=self.analyst, organization=self.org,
                                              role=ensure_default_role(Role.RoleName.RESEARCH_ANALYST))
        investor = OrganizationMembership.objects.create(
            user=self.investor, organization=self.org, signup_plan="GOLD",
            role=ensure_default_role(Role.RoleName.ORG_MEMBER),
        )
        strategy = StrategyDefinition.objects.create(organization=self.org, code="v55-hybrid", name="Hybrid", enabled=True)
        self.assignment = StrategyAssignment.objects.create(membership=investor, strategy=strategy)
        now = dt.datetime.now(dt.timezone.utc)
        plan = SubscriptionPlan.objects.create(
            organization=self.org, plan_name="Hybrid fixture", plan_code="HY-FIXTURE",
            price=Decimal("1"), recommendation_access=True,
        )
        self.subscription = UserSubscription.objects.create(
            user=self.investor, subscription_plan=plan, status=UserSubscription.Status.ACTIVE,
            start_date=now - dt.timedelta(days=1), end_date=now + dt.timedelta(days=1),
        )
        self.now = dt.datetime(2026, 12, 30, 9, 42, tzinfo=paper.IST)
        self.clock = self.enterContext(patch.object(paper, "now", return_value=self.now))
        exchange = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "NSE", "is_active": True}
        )[0]
        Instrument.objects.create(exchange=exchange, trading_symbol="HYBTEST", instrument_type="EQ")
        self.rec, _ = prepare_hybrid_draft(
            self.org, self.analyst,
            dict(ticker="HYBTEST", arm="new compression", date=str(self.now.date()),
                 entry=110, stop=108, target=118, shares=10, observed_at=self.now.isoformat()),
            self.now,
        )
        with self.settings(HYBRID_KITE_PIPELINE_ENABLED=True):
            self.rec = transition_recommendation_status(
                recommendation=self.rec, target_status=Recommendation.Status.PUBLISHED, actor=self.analyst,
            )
        broker = Broker.objects.get(broker_code="ZERODHA", organization=None)
        self.account = UserBrokerAccount(user=self.investor, broker=broker, organization=self.org)
        self.account.mark_connected(access_token="fixture-only", refresh_token=None, expires_at=None)
        self.account.save()
        self.adapter = Mock()
        self.adapter.get_funds.return_value = SimpleNamespace(segments={"equity": {
            "enabled": True, "available": {"cash": 5000, "collateral": 0}, "net": 5000,
        }})
        self.enterContext(patch.object(executions.BrokerAdapterFactory, "get_adapter_for_account",
                                       return_value=self.adapter))
        self.enterContext(patch.object(executions, "account_capabilities", return_value={"orders": True}))
        self.enterContext(patch("apps.recommendations.v55.sizing.account_capabilities",
                                return_value={"orders": True}))
        self.enterContext(patch("apps.analytics.services.recalculate_strategy_pnl"))
        self.client = APIClient()
        self.client.force_authenticate(self.investor)
        self.headers = {"HTTP_X_ORGANIZATION_ID": str(self.org.pk)}
        self.url = f"/api/v1/recommendations/{self.rec.pk}/"

    def preview(self):
        return self.client.get(self.url, {"preview": "v55-size", "account_id": self.account.pk}, **self.headers)

    def submit(self, ticket="", key="hy-confirm"):
        return self.client.post(self.url + "execute/", {
            "execution_mode": "ASSISTED", "user_broker_account_id": self.account.pk,
            "recommendation_version": self.rec.version, "v55_size_ticket": ticket,
        }, format="json", HTTP_IDEMPOTENCY_KEY=key, **self.headers)

    def test_hybrid_review_blocked_by_default(self):
        detail = self.client.get(self.url, **self.headers)
        self.assertFalse(detail.json()["data"]["execution_enabled"])
        self.assertEqual(self.submit().status_code, 400)
        self.adapter.get_funds.assert_not_called()
        self.adapter.place_order.assert_not_called()

    @override_settings(HYBRID_TRADE_REVIEW_ENABLED=True)
    def test_sizing_ticket_confirmation_and_idempotency_then_dispatch(self):
        detail = self.client.get(self.url, **self.headers)
        self.assertTrue(detail.json()["data"]["execution_enabled"])
        self.assertEqual(self.submit().status_code, 400)
        result = self.preview()
        self.assertEqual(result.status_code, 200, result.json())
        self.assertEqual(result["Cache-Control"], "private, no-store")
        sizing = result.json()["data"]
        self.assertEqual(sizing["quantity"], 10)
        self.assertFalse(TradeExecution.objects.exists())
        self.adapter.place_order.assert_not_called()
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            first = self.submit(sizing["ticket"])
        self.assertEqual(first.status_code, 201, first.json())
        self.assertEqual(len(callbacks), 1)
        self.assertEqual(self.submit(sizing["ticket"]).status_code, 200)
        self.assertEqual(self.submit(sizing["ticket"], key="different").status_code, 400)
        self.assertEqual(TradeExecution.objects.count(), 1)
        self.adapter.place_order.assert_not_called()
        self.adapter.place_order.return_value = OrderResponse(
            "IOC-fixture", None, "CANCELLED", 0, 0, Decimal("0"),
        )
        execution = TradeExecution.objects.get()
        executions.process_assisted_execution_orders(execution.pk)
        self.adapter.place_order.assert_called_once()
        request = self.adapter.place_order.call_args.args[0]
        self.assertEqual((request.validity, request.order_type, request.quantity, request.price),
                         ("IOC", "LIMIT", 10, Decimal("110.00")))
        executions.process_assisted_execution_orders(execution.pk)
        self.adapter.place_order.assert_called_once()

    @override_settings(HYBRID_TRADE_REVIEW_ENABLED=True)
    def test_queued_expiry_assignment_revocation_and_changed_terms_fail_closed(self):
        self.assignment.enabled = False
        self.assignment.save(update_fields=["enabled"])
        self.assertFalse(review_is_current(self.rec, self.investor, self.now))
        self.assignment.enabled = True
        self.assignment.save(update_fields=["enabled"])
        self.subscription.status = UserSubscription.Status.EXPIRED
        self.subscription.save(update_fields=["status"])
        self.assertFalse(review_is_current(self.rec, self.investor, self.now))
        self.subscription.status = UserSubscription.Status.ACTIVE
        self.subscription.save(update_fields=["status"])
        sizing = self.preview().json()["data"]
        self.assertEqual(self.submit(sizing["ticket"]).status_code, 201)
        self.clock.return_value = self.rec.entry_end
        execution = TradeExecution.objects.get()
        self.assertFalse(executions.process_assisted_execution_orders(execution.pk)["processed"])
        execution.refresh_from_db()
        self.assertEqual(execution.execution_status, TradeExecution.ExecutionStatus.CANCELLED)
        self.adapter.place_order.assert_not_called()
        self.clock.return_value = self.now
        self.rec.legs.update(recommended_quantity=11)
        self.assertFalse(review_is_current(self.rec, self.investor, self.now))

    @override_settings(HYBRID_KITE_PIPELINE_ENABLED=True)
    def test_manual_publication_rejects_unverified_scanner_identity_and_analyst(self):
        self.rec.status = Recommendation.Status.DRAFT
        self.rec.published_at = None
        self.rec.save(update_fields=["status", "published_at"])
        with self.assertRaises(ValidationError):
            transition_recommendation_status(recommendation=self.rec, target_status="PUBLISHED", actor=self.investor)
        self.rec.history.filter(version_number=1).delete()
        with self.assertRaises(ValidationError):
            transition_recommendation_status(recommendation=self.rec, target_status="PUBLISHED", actor=self.analyst)

    @override_settings(HYBRID_TRADE_REVIEW_ENABLED=True)
    def test_current_feed_and_review_are_read_only_and_missing_evidence_is_not_a_signal(self):
        from apps.orders.models import BrokerOrder
        from apps.executions.models import TradeExecutionLeg
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=self.now):
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                feed = self.client.get("/api/v1/recommendations/strategy-signals/", **self.headers)
                self.assertEqual(feed.status_code, 200)
                self.assertEqual([x["recommendation_id"] for x in feed.json()["data"]["signals"]], [self.rec.pk])
                self.assertTrue(self.client.get(self.url, **self.headers).json()["data"]["execution_enabled"])
                self.assertEqual(self.preview().status_code, 200)
            self.assertEqual(callbacks, [])
            self.assertFalse(TradeExecution.objects.exists())
            self.assertFalse(TradeExecutionLeg.objects.exists())
            self.assertFalse(BrokerOrder.objects.exists())
            self.adapter.place_order.assert_not_called()
            self.rec.history.filter(version_number=1).delete()
            invalid = self.client.get("/api/v1/recommendations/strategy-signals/", **self.headers)
            self.assertEqual(invalid.status_code, 200)
            self.assertEqual(invalid.json()["data"]["signals"], [])
            self.assertFalse(self.client.get(self.url, **self.headers).json()["data"]["execution_enabled"])
            with self.captureOnCommitCallbacks(execute=False) as no_callbacks:
                self.assertEqual(self.submit().status_code, 400)
            self.assertEqual(no_callbacks, [])
            self.assertFalse(BrokerOrder.objects.exists())
            self.assertFalse(TradeExecution.objects.exists())
            self.adapter.place_order.assert_not_called()
