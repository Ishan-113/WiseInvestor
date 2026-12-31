"""Regression: strategy workspaces use one correctly highlighted navigation entry."""
from datetime import date
from html.parser import HTMLParser

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from apps.accounts.models import User, Role
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization, OrganizationMembership
from .strategy_models import HybridResearchRun
from .hybrid_v55 import engine


class _NavParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "wi-nav-link" in attrs.get("class", "").split():
            self.current = [attrs.get("href"), attrs.get("class", "").split(), ""]
        elif tag == "a":
            self.current = None

    def handle_data(self, data):
        if self.current:
            self.current[2] += data

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            self.links.append(self.current)
            self.current = None


@override_settings(DEBUG=True, ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"])
class StrategyNavigationTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Nav Fixture", slug="nav-fixture", code="NAVFIX")
        self.analyst = User.objects.create_user(email="analyst@nav.test", password="fixture-password", is_verified=True)
        OrganizationMembership.objects.create(organization=self.org, user=self.analyst, role=ensure_default_role(Role.RoleName.RESEARCH_ANALYST))
        HybridResearchRun.objects.create(organization=self.org, fingerprint="a"*64, version=engine.VERSION,
            scope="archive", capital=100000, start=date(2022,1,3), end=date(2026,11,13),
            summary={"net":100}, ledger=[], published=True)
        self.client = Client(HTTP_HOST="localhost")
        self.client.force_login(self.analyst)

    def url(self, name):
        return reverse("org_portal:" + name, kwargs={"organization_slug": self.org.slug})

    def assert_active_strategies(self, response):
        self.assertEqual(response.status_code, 200)
        parser = _NavParser()
        parser.feed(response.content.decode())
        strategies = [a for a in parser.links if a[2].strip() == "Strategies"]
        self.assertEqual(len(strategies), 1)
        self.assertEqual(strategies[0][0], self.url("strategy_desk"))
        self.assertIn("is-active", strategies[0][1])
        self.assertEqual(sum("is-active" in a[1] for a in parser.links), 1)

    def test_desk_sidebar_and_three_strategy_cards(self):
        response = self.client.get(self.url("strategy_desk"))
        self.assert_active_strategies(response)
        for name in ("v55", "hybrid_v55", "nifty_paper"):
            self.assertContains(response, f'href="{self.url(name)}"')

    def test_hybrid_card_visible_without_published_research(self):
        HybridResearchRun.objects.filter(organization=self.org).delete()
        response = self.client.get(self.url("strategy_desk"))
        self.assertContains(response, f'href="{self.url("hybrid_v55")}"', count=1)
        self.assertContains(self.client.get(self.url("hybrid_v55")), "No published research replay")
        self.assertEqual(HybridResearchRun.objects.filter(organization=self.org).count(), 0)
        hostile = self.client.get(self.url("strategy_desk"), HTTP_X_FORWARDED_FOR="192.0.2.10")
        self.assertNotContains(hostile, f'href="{self.url("hybrid_v55")}"')

    def test_hybrid_and_nifty_keep_strategies_highlighted(self):
        for name in ("hybrid_v55", "nifty_paper"):
            with self.subTest(name=name):
                self.assert_active_strategies(self.client.get(self.url(name)))

    def test_nifty_paper_card_is_not_exposed_by_forwarding_headers(self):
        response = self.client.get(self.url("strategy_desk"), HTTP_X_FORWARDED_FOR="192.0.2.10")
        self.assertNotContains(response, f'href="{self.url("nifty_paper")}"')
