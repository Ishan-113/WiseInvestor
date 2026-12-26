"""Query and precision regression tests for scoped projection-only reads."""
from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.analytics.services import get_consolidated_portfolio_summary
from apps.audit.models import AdminAuditLog
from apps.brokers.models import Broker, UserBrokerAccount
from apps.executions.models import TradeExecution
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.portal_utils import get_org_member_workspace_cards
from apps.organizations.services import add_or_update_member
from apps.portfolio.models import Holding, Position, StrategyPnL
from apps.recommendations.models import Recommendation, RecommendationOutcome
from apps.reports.views import build_performance_report


class ProjectedPortfolioReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alpha = Organization.objects.create(name="Projection Alpha", slug="projection-alpha", code="PROJ_A")
        cls.beta = Organization.objects.create(name="Projection Beta", slug="projection-beta", code="PROJ_B")
        cls.user = User.objects.create_user(email="projection-qa@example.invalid", password="synthetic", is_verified=True)
        cls.other = User.objects.create_user(email="projection-other@example.invalid", password="synthetic", is_verified=True)
        add_or_update_member(organization=cls.alpha, user=cls.user, role_name=Role.RoleName.ORG_MEMBER, is_default=True)
        broker = Broker.objects.create(broker_code="PROJECTION_MOCK", broker_name="Synthetic")
        cls.accounts = {}
        for key, org, user in (("alpha", cls.alpha, cls.user), ("beta", cls.beta, cls.user), ("standalone", None, cls.user), ("other", cls.alpha, cls.other)):
            cls.accounts[key] = UserBrokerAccount.objects.create(
                organization=org, user=user, broker=broker, broker_client_id=f"projection-{key}",
                is_connected=True, status=UserBrokerAccount.Status.CONNECTED,
            )
        ex, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        now = timezone.now()
        values = {"alpha": ("0.10", "0.20", "-0.01", "0.00", "0.00"), "beta": ("999.99", "999.99", "999.99", "999.99", "999.99"),
                  "standalone": ("3.01", "4.02", "1.01", "-4.01", "3.02"), "other": ("555.5", "555.5", "555.5", "555.5", "555.5")}
        # Multiple rows expose decimal rounding and model-hydration mistakes.
        for i in range(3):
            instrument = Instrument.objects.create(exchange=ex, trading_symbol=f"PROJ{i}", underlying_symbol=f"PROJ{i}")
            for key, account in cls.accounts.items():
                v = values[key]
                Holding.objects.create(user=account.user, user_broker_account=account, instrument=instrument,
                                       investment_value=Decimal(v[0]), current_value=Decimal(v[1]),
                                       unrealized_pnl=Decimal(v[2]), last_synced_at=now)
                Position.objects.create(user=account.user, user_broker_account=account, instrument=instrument,
                                        realized_pnl=Decimal(v[3]), unrealized_pnl=Decimal(v[4]), last_synced_at=now)
        cls.recs = {}
        for key, account in cls.accounts.items():
            rec = Recommendation.objects.create(organization=account.organization, created_by=account.user,
                recommendation_code=f"PROJ-R-{key}", title=f"Fixture {key}", underlying_symbol="PROJ", exchange=ex,
                recommendation_type=Recommendation.RecommendationType.HISTORICAL)
            cls.recs[key] = rec
            e = TradeExecution.objects.create(execution_code=f"PROJ-E-{key}", idempotency_key=f"PROJ-K-{key}",
                user=account.user, recommendation=rec, user_broker_account=account, execution_mode=TradeExecution.ExecutionMode.MANUAL)
            pnl = Decimal("1.23") if key == "alpha" else Decimal("999.99")
            StrategyPnL.objects.create(trade_execution=e, gross_realized_pnl=pnl + Decimal("0.10"),
                                       net_realized_pnl=pnl, unrealized_pnl=Decimal("-0.20"))
            if key != "other":  # Historical rows are organization-scoped, not per-user.
                RecommendationOutcome.objects.create(recommendation=rec, outcome_type="PROFIT", net_pnl=pnl, outcome_date=now.date())
        RecommendationOutcome.objects.create(recommendation=cls.recs["alpha"], outcome_type="PROFIT",
            net_pnl=Decimal("10000"), outcome_date=now.date() - timedelta(days=60))

    def test_scoped_portfolio_keeps_present_zero_positions_and_decimal_sums(self):
        with self.assertNumQueries(4):
            data = get_consolidated_portfolio_summary(self.user, organization=self.alpha, include_unscoped=False)
        self.assertEqual(data, {
            "connected_broker_count": 1, "holdings_count": 3, "positions_count": 3, "strategy_executions_count": 1,
            "invested_value": "0.30", "current_value": "0.60", "realized_pnl": "0.00", "unrealized_pnl": "-0.03",
            "total_pnl": "-0.03",
        })
        # Delete synthetic positions only. Empty positions must fall back to actual execution P&L.
        Position.objects.filter(user_broker_account=self.accounts["alpha"]).delete()
        result = get_consolidated_portfolio_summary(self.user, organization=self.alpha, include_unscoped=False)
        self.assertEqual((result["positions_count"], result["realized_pnl"], result["unrealized_pnl"], result["total_pnl"]),
                         (0, "1.23", "-0.23", "1.00"))

    def test_portfolio_scope_matrix_and_actual_endpoint(self):
        for org, unscoped, standalone, count in (
            (self.alpha, False, False, 3), (self.alpha, True, False, 6), (None, True, True, 3), (None, True, False, 9),
        ):
            data = get_consolidated_portfolio_summary(self.user, organization=org, include_unscoped=unscoped, standalone_only=standalone)
            self.assertEqual((data["holdings_count"], data["positions_count"]), (count, count))
        client = APIClient()
        client.force_authenticate(self.user)
        res = client.get("/api/v1/portfolio/", HTTP_X_ORGANIZATION_ID=str(self.alpha.pk))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"]["invested_value"], "0.30")
        self.assertEqual(client.get("/api/v1/portfolio/", HTTP_X_ORGANIZATION_ID=str(self.beta.pk)).status_code, 403)

    def test_report_counts_and_period_are_separate(self):
        with self.assertNumQueries(2):
            data = build_performance_report(user=self.user, organization=self.alpha, include_unscoped=False)
        self.assertEqual(data["live_broker_verified"], {"executions_count": 1, "gross_realized_pnl": "1.33",
            "net_realized_pnl": "1.23", "unrealized_pnl": "-0.20"})
        self.assertEqual(data["historical_reported"]["outcomes_count"], 1)
        self.assertEqual(data["historical_reported"]["reported_net_pnl"], "1.23")
        for org, unscoped, standalone, count in (
            (self.alpha, True, False, 2), (None, True, True, 1), (None, True, False, 3),
        ):
            data = build_performance_report(user=self.user, organization=org, include_unscoped=unscoped, standalone_only=standalone)
            self.assertEqual(data["historical_reported"]["outcomes_count"], count)


class WorkspaceProjectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Organization.objects.create(name="Workspace QA", slug="workspace-qa", code="WS-QA")
        foreign = Organization.objects.create(name="Foreign QA", slug="workspace-foreign", code="WS-F")
        cls.admin = User.objects.create_user(email="workspace-admin@example.invalid", password="synthetic", is_verified=True)
        add_or_update_member(organization=cls.org, user=cls.admin, role_name=Role.RoleName.ORG_ADMIN)
        role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)
        cls.members = User.objects.bulk_create([User(email=f"workspace-user-{i}@example.invalid", first_name=f"User {i}", is_verified=True) for i in range(4)])
        OrganizationMembership.objects.bulk_create([OrganizationMembership(organization=cls.org,user=u,role=role) for u in cls.members])
        now = timezone.now()
        logs = AdminAuditLog.objects.bulk_create([
            AdminAuditLog(organization=cls.org,actor=u,action="ORG_PORTAL_MEMBER_UPDATED",entity_type="OrganizationMembership",entity_id=str(i),
                          before_data={"never-read": "x" * 500}, after_data={"email": f"fixture-{i}@example.invalid", "role":"ORG_MEMBER"})
            for u in cls.members[:-1] for i in range(4)
        ])
        # Ensure precise latest ordering independent of database clock granularity.
        for i, log in enumerate(logs):
            AdminAuditLog.objects.filter(pk=log.pk).update(created_at=now + timedelta(seconds=i))
        AdminAuditLog.objects.create(organization=foreign, actor=cls.members[0], action="FOREIGN_SENTINEL")

    def test_latest_activity_and_count_without_deferred_field_queries(self):
        with self.assertNumQueries(3):
            cards = get_org_member_workspace_cards(self.org)
        by_id = {c["user_id"]: c for c in cards}
        self.assertEqual(len(cards), 5)
        for user in self.members[:-1]:
            card = by_id[user.id]
            self.assertEqual(card["activity_count"], 4)
            self.assertIn("fixture-3@example.invalid", card["recent_activity"]["description"])
            self.assertEqual(card["recent_activity"]["actor_display"], user.full_name)
            self.assertEqual(card["recent_activity"]["organization_name"], self.org.name)
        for user in (self.members[-1], self.admin):
            self.assertEqual(by_id[user.id]["activity_count"], 0)
            self.assertIsNone(by_id[user.id]["recent_activity"])

    def test_status_json_skips_membership_aggregate_queries(self):
        client = Client()
        client.force_login(self.admin)
        with CaptureQueriesContext(connection) as ctx:
            result = client.get(reverse("org_portal:dashboard", kwargs={"organization_slug": self.org.slug}), {"format":"json"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["recommendation_count"], 0)
        self.assertEqual(result["Cache-Control"], "no-store")
        self.assertFalse(any('COUNT(' in x["sql"].upper() and 'ORGANIZATION_MEMBERSHIPS' in x["sql"].upper() for x in ctx))
