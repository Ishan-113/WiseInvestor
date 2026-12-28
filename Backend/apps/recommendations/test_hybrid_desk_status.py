"""Tenant-scoped display status tests; no live provider or execution."""
from datetime import date,datetime,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import TestCase,Client,override_settings
from django.urls import reverse
from apps.accounts.models import User,Role
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization,OrganizationMembership
from .strategy_models import StrategyDefinition,StrategyScan,HybridResearchRun
from .hybrid_v55 import publication
from .v55 import paper

@override_settings(DEBUG=True,ALLOWED_HOSTS=["localhost"])
class HybridDeskStatusTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name="Status A",slug="status-a",code="STA")
        other=Organization.objects.create(name="Status B",slug="status-b",code="STB")
        self.analyst=User.objects.create_user(email="status@fixture.test",password="fixture",is_verified=True)
        OrganizationMembership.objects.create(organization=self.org,user=self.analyst,role=ensure_default_role(Role.RoleName.RESEARCH_ANALYST))
        self.clock=datetime(2026,12,28,9,41,10,tzinfo=paper.IST)
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        HybridResearchRun.objects.create(organization=self.org,fingerprint="b"*64,version=publication.VERSION,
            scope="archive",capital=100000,start=date(2022,1,3),end=date(2026,11,13),summary={"net":0},ledger=[],published=True)
        self.definition=StrategyDefinition.objects.create(organization=self.org,code=publication.CODE,name="V55 Hybrid",version=publication.VERSION,enabled=True)
        foreign=StrategyDefinition.objects.create(organization=other,code=publication.CODE,name="V55 Hybrid",version=publication.VERSION,enabled=True)
        for strategy,symbol in ((self.definition,"FIXTURE"),(foreign,"FOREIGN-PRIVATE")):
            StrategyScan.objects.create(strategy=strategy,symbol=symbol,version=publication.VERSION,
                source=publication.SOURCE,observed_at=self.clock,expires_at=self.clock+timedelta(seconds=30),
                result={"entry":100,"stop":99,"target":105,"confirmed":True},status="published",published_at=self.clock,published_by=self.analyst)
        self.client=Client(HTTP_HOST="localhost");self.client.force_login(self.analyst)
        self.desk=reverse("org_portal:strategy_desk",kwargs={"organization_slug":self.org.slug})
        self.hybrid=reverse("org_portal:hybrid_v55",kwargs={"organization_slug":self.org.slug})
        for target,value in (("apps.recommendations.v55.paper.now",self.clock),
            ("apps.recommendations.hybrid_v55.forward.read_state",{"entries":[],"shortlist":[],"counts":{},"status":"not_started","reason":"Fixture idle"}),
            ("apps.recommendations.hybrid_v55.forward.inherited_long_observations",[]),
            ("apps.recommendations.v55.portal.journal",Path(self.temp.name))):
            self.addCleanup((a:=patch(target,return_value=value)).stop);a.start()
    def test_incomplete_coverage_stays_visible(self):
        state = dict(entries=[], shortlist=[], status="blocked", reason="Missing completed candle",
                     updated_at="2026-12-28T09:30:16+05:30",
                     counts=dict(universe=2470, mapped=2470, checked=2470, fresh_quotes=1853,
                                 quote_gaps=617, recovered_quotes=227))
        with patch("apps.recommendations.hybrid_v55.forward.read_state", return_value=state):
            page = self.client.get(self.hybrid)
        for text in ("1853 fresh", "617 missing or stale", "227 recovered", "09:30:16",
                     "Outcome unverified", "Missing completed candle", "reconcile before restarting"):
            self.assertContains(page, text)

        state["counts"] = dict(universe=2470, mapped=2470, checked=300)
        with patch("apps.recommendations.hybrid_v55.forward.read_state", return_value=state):
            page = self.client.get(self.hybrid)
        self.assertContains(page, "300 checked")
        self.assertContains(page, "Quote reconciliation pending")
        self.assertNotContains(page, "missing or stale")

    def test_one_hybrid_card_and_configured_publication_status(self):
        StrategyDefinition.objects.create(organization=self.org,code="v55-long",name="V55 Long",version="1",enabled=True)
        StrategyDefinition.objects.create(organization=self.org,code="options-radar",name="Options Radar",version="1",enabled=True)
        response=self.client.get(self.desk)
        self.assertContains(response,"<h3>Options Radar</h3>",count=1)
        self.assertEqual([n["nav_key"] for n in response.context["org_nav_items"] if n["url"] == self.desk],["org_strategies"])
        self.assertContains(response,"<h3>V55 Long</h3>",count=1)
        self.assertContains(response, ">Kite market data</span>", count=1)
        self.assertContains(response,"<h3>V55 Hybrid</h3>",count=1)
        self.assertContains(response,"Open V55 Hybrid workspace")
        response=self.client.get(self.hybrid)
        self.assertEqual(response.context["published_count"],1)
        self.assertTrue(response.context["publication_configured"])
        self.assertContains(response,"Manual approval configured")
        self.assertContains(response,"FIXTURE")
        self.assertNotContains(response,"FOREIGN-PRIVATE")
        self.assertNotContains(response,"No live publication")
        self.assertContains(response,"Signal publication details")
    def test_disabled_definition_reports_unconfigured(self):
        self.definition.enabled=False;self.definition.save(update_fields=["enabled"])
        response=self.client.get(self.hybrid)
        self.assertFalse(response.context["publication_configured"])
        self.assertContains(response,"Investor feed not configured")
        self.assertEqual(response.context["published_count"],1)
        self.assertNotContains(response,"Signal publication details")
    @override_settings(HYBRID_AUTO_PUBLISH_ORGANIZATIONS=["status-a"])
    def test_auto_publication_label_depends_on_explicit_gate(self):
        response=self.client.get(self.hybrid)
        self.assertTrue(response.context["automatic_publication"])
        self.assertContains(response,"Automatic publication configured")
    def test_generic_manual_publish_only_for_current_verified_candidate(self):
        valid=StrategyScan.objects.create(strategy=self.definition,symbol="GOOD",version=publication.VERSION,
            source=publication.SOURCE,observed_at=self.clock,expires_at=self.clock+timedelta(seconds=30),
            result={"entry":100,"stop":99,"target":105,"confirmed":True},status="candidate")
        invalid=StrategyScan.objects.create(strategy=self.definition,symbol="BAD",version=publication.VERSION,
            source="fixture",observed_at=self.clock,expires_at=self.clock+timedelta(seconds=30),
            result={"entry":100,"stop":99,"target":105,"confirmed":True},status="candidate")
        with patch("apps.recommendations.options_radar.portal.timezone.now",return_value=self.clock),patch.object(publication,"current_candidate",side_effect=lambda row,clock:row.pk==valid.pk):
            legacy=self.client.get(self.desk+"?strategy=v55-hybrid")
            self.assertRedirects(legacy,self.hybrid+"#hybrid-publication",fetch_redirect_response=False)
            response=self.client.get(self.hybrid)
        self.assertEqual(response.context["hybrid_publish_ids"],{valid.pk})
        self.assertContains(response,"Publish signal",count=1)
        self.assertContains(response,f'name="scan" value="{valid.pk}"')
        self.assertNotContains(response,f'name="scan" value="{invalid.pk}"')

    def test_scanner_without_archived_research_and_legacy_paging(self):
        HybridResearchRun.objects.filter(organization=self.org).update(published=False)
        response=self.client.get(self.desk)
        self.assertContains(response, "<h3>V55 Hybrid</h3>", count=1)
        self.assertContains(response, 'href="'+self.hybrid+'"')
        legacy=self.client.get(self.desk, {"strategy":"v55-hybrid","page":"2"})
        self.assertRedirects(legacy,self.hybrid+"?signals_page=2#hybrid-publication",fetch_redirect_response=False)
        with override_settings(DEBUG=False):
            self.assertEqual(self.client.get(self.hybrid).status_code,403)
            feed=self.client.get(self.desk, {"strategy":"v55-hybrid"})
            self.assertContains(feed,"Backend signal review")
            self.assertNotContains(feed,"Start scan")

    def test_daily_net_keeps_unresolved_days_separate(self):
        from .hybrid_v55.portal import daily_performance
        rows=daily_performance([
            {"date":"2026-12-15","reason":"target","net":80},
            {"date":"2026-12-15","reason":"stop","net":-30},
            {"date":"2026-12-16","reason":"pending","net":5},
            {"date":"2026-12-18","reason":"stop","net":-25},
        ], 1)
        self.assertEqual([(r["day"].day,r["net"],r["width"]) for r in rows],[(18,-25,50),(16,None,0),(15,50,100)])
