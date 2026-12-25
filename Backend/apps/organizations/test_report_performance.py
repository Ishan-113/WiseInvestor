"""Query-budget regressions for the public directory and tenant analytics."""
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase

from apps.accounts.models import Role, User
from apps.instruments.models import Exchange
from apps.recommendations.models import Recommendation
from apps.research.models import ResearchArticle

from . import researcher_views
from .models import Organization, OrganizationMembership
from .org_portal_views import _organization_analyst_stats


class AnalystAggregatePerformanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alpha = Organization.objects.create(name="Performance Alpha", slug="perf-alpha", code="PERF_A")
        cls.beta = Organization.objects.create(name="Performance Beta", slug="perf-beta", code="PERF_B")
        role, _ = Role.objects.get_or_create(role_name=Role.RoleName.RESEARCH_ANALYST)
        cls.users = User.objects.bulk_create([
            User(email=f"perf-{i:03d}@example.invalid", first_name=f"Analyst {i:03d}", is_verified=True)
            for i in range(100)
        ])
        OrganizationMembership.objects.bulk_create([
            OrganizationMembership(organization=cls.alpha, user=u, role=role, is_active=i != 98)
            for i, u in enumerate(cls.users)
        ] + [OrganizationMembership(organization=cls.beta, user=cls.users[0], role=role)])
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        statuses = [x.value for x in Recommendation.Status]
        # One empty-card analyst has no publications or research; other analysts cover every state.
        Recommendation.objects.bulk_create([
            Recommendation(organization=cls.alpha, created_by=u, recommendation_code=f"perf-a-{i}-{j}",
                           title="Fixture", underlying_symbol="FIX", exchange=exchange, status=status)
            for i, u in enumerate(cls.users[:-1]) for j, status in enumerate(statuses)
        ] + [Recommendation(organization=cls.beta, created_by=cls.users[0], recommendation_code=f"perf-b-{i}",
                            title="Beta Fixture", underlying_symbol="FIX", exchange=exchange,
                            status=Recommendation.Status.PUBLISHED) for i in range(2)])
        ResearchArticle.objects.bulk_create([
            ResearchArticle(organization=cls.alpha, author=u, title="Fixture", body="Fixture",
                            status=status.value)
            for u in cls.users[:-1] for status in ResearchArticle.Status
        ] + [ResearchArticle(organization=cls.beta, author=cls.users[0], title="Beta Fixture", body="Fixture",
                             status=ResearchArticle.Status.PUBLISHED) for _ in range(3)])

    def report_querysets(self):
        return (
            OrganizationMembership.objects.filter(organization=self.alpha),
            Recommendation.objects.filter(organization=self.alpha),
            ResearchArticle.objects.filter(organization=self.alpha),
        )

    def page_members(self):
        memberships = OrganizationMembership.objects.select_related("organization", "user", "role")
        return list(memberships.filter(organization=self.alpha, user_id__in=[u.id for u in [*self.users[:16], self.users[-1]]]).order_by("user__first_name")) + [memberships.get(organization=self.beta)]

    def test_reports_constant_query_budget_and_exact_status_counts(self):
        with self.assertNumQueries(3):
            rows = _organization_analyst_stats(*self.report_querysets())
        self.assertEqual(len(rows), 100)
        expected = {"total_calls": 7, "published_calls": 2, "review_calls": 1, "articles": 3}
        for row in rows[:-1]:
            self.assertEqual({k: row[k] for k in expected}, expected)
        self.assertFalse(rows[-2]["is_active"])
        self.assertEqual({k: rows[-1][k] for k in expected}, {k: 0 for k in expected})
        self.assertEqual(rows[0]["email"], self.users[0].email)

    def test_public_cards_constant_query_budget_and_exact_tenant_pair_counts(self):
        request = RequestFactory().get("/analysts/")
        request.user = AnonymousUser()
        members = self.page_members()
        self.assertEqual(len(members), 18)
        with self.assertNumQueries(2):
            cards = researcher_views._build_public_analyst_cards(members, request)
        self.assertEqual(len(cards), 18)
        for card in cards[:16]:
            self.assertEqual((card["published_rec_count"], card["published_article_count"]), (4, 1))
        self.assertEqual((cards[-2]["published_rec_count"], cards[-2]["published_article_count"]), (0, 0))
        # The same user is an analyst in two organizations. Their public stats must not be combined.
        self.assertEqual((cards[-1]["published_rec_count"], cards[-1]["published_article_count"]), (2, 3))
        self.assertEqual(cards[-1]["organization"], self.beta)
        self.assertEqual(cards[0]["organization"], self.alpha)
        self.assertNotIn("email", cards[0])
        self.assertTrue(all(not card["viewer_is_org_member"] for card in cards))
        self.assertEqual(researcher_views._build_public_analyst_cards([], request), [])

    def test_authenticated_directory_preserves_scoped_workspace_access(self):
        request = RequestFactory().get("/analysts/")
        request.user = self.users[0]
        members = self.page_members()
        with self.assertNumQueries(3):
            cards = researcher_views._build_public_analyst_cards(members, request)
        self.assertTrue(all(card["viewer_is_org_member"] and card["viewer_is_org_analyst"] for card in cards))
        self.assertTrue(cards[0]["is_current_user"])
        self.assertTrue(cards[-1]["is_current_user"])
        self.assertFalse(cards[1]["is_current_user"])
