from datetime import date
from django.test import SimpleTestCase,TestCase,Client,override_settings
from django.urls import reverse
from apps.accounts.models import User,Role
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization,OrganizationMembership
from .strategy_models import HybridResearchRun,StrategyDefinition,StrategyScan
from .hybrid_v55 import engine
from .hybrid_v55.reports import validate_ledger
from .test_weighted_risky import fixture,DAY


class HybridEngineTests(SimpleTestCase):
    def test_completed_compression_and_future_independence(self):
        x=fixture();x["vol"]=7000000
        for j in range(15,30):x["bars"][j]=[109.2,109.5,109,109.3,1000]
        for j in range(30,35):x["bars"][j]=[109.4,110.6,109.2,110.5,1000]
        x["bars"][35]=[110.5,110.6,110.2,110.4,1000]
        a,_=engine.compression_entry(x)
        self.assertEqual(a["i"],35);self.assertGreater(a["t"],a["e"])
        x["bars"][40]=[110,110,109,109.5,1000]
        b,_=engine.compression_entry(x)
        self.assertEqual((a["i"],a["e"],a["stop"],a["t"]),(b["i"],b["e"],b["stop"],b["t"]))
        x["vol"]=100000
        self.assertIsNone(engine.compression_entry(x)[0])

    def test_compression_entry_prefix_parity(self):
        x=fixture();x["vol"]=7000000
        for j in range(15,30):x["bars"][j]=[109.2,109.5,109,109.3,1000]
        for j in range(30,35):x["bars"][j]=[109.4,110.6,109.2,110.5,1000]
        x["bars"][35]=[110.5,110.6,110.2,110.4,1000]
        full,_=engine.compression_entry(x)
        prior=dict(x,bars={i:b for i,b in x["bars"].items() if i<35})
        self.assertIsNone(engine.compression_entry(prior)[0])
        prefix=dict(x,bars={i:b for i,b in x["bars"].items() if i<=35})
        observed,_=engine.compression_entry(prefix)
        for field in ("i","e","stop","t","arm","confirmation_strength"):
            self.assertEqual(full[field],observed[field])
        self.assertEqual(observed["exit"][2],"pending")

    def test_weighted_entry_prefix_parity(self):
        from .weighted_risky import engine as weighted
        x=fixture()
        full,_=weighted.prepare([x],DAY,DAY)
        prior=dict(x,bars={i:b for i,b in x["bars"].items() if i<25})
        self.assertFalse(weighted.prepare([prior],DAY,DAY)[0])
        prefix=dict(x,bars={i:b for i,b in x["bars"].items() if i<=25})
        observed,_=weighted.prepare([prefix],DAY,DAY)
        for field in ("i","e","stop","t","qualified","score","components"):
            self.assertEqual(full[DAY][0][field],observed[DAY][0][field])
        self.assertEqual(observed[DAY][0]["exit"][2],"pending")

    def test_priority_and_no_outcome_based_routing(self):
        v=dict(s="ORIGINAL",i=20);w=dict(s="WEIGHTED",i=30,c=1000,vol=1000000)
        late=dict(s="COMPRESSION",i=35);early=dict(s="COMPRESSION",i=25)
        self.assertEqual(engine.route({DAY:[v]},{DAY:[w]},{DAY:[early]})[DAY],[v])
        self.assertEqual(engine.route({}, {DAY:[w]}, {DAY:[late]})[DAY],[w])
        self.assertEqual(engine.route({}, {DAY:[w]}, {DAY:[early]})[DAY],[early,w])

    def test_validated_report_cannot_fabricate_profit_or_pending(self):
        t=dict(date="2022-01-03",ticker="TEST",minute=25,exit_minute=40,shares=10,entry=100,stop=95,target=110,net=90,gross=100,fee=10,reason="target",arm="test")
        summary=dict(trades=1,days=1,pending=0,net=90,fees=10,dd=0,win_rate=100)
        self.assertEqual(validate_ledger(summary,[t],100000)["net"],90)
        with self.assertRaises(ValueError):validate_ledger(dict(summary,net=900),[t],100000)
        with self.assertRaises(ValueError):validate_ledger(summary,[dict(t,reason="pending")],100000)


@override_settings(DEBUG=True,ALLOWED_HOSTS=["localhost","127.0.0.1","[::1]","testserver","evil.example.test"])
class HybridAccessTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name="Hybrid Alpha",slug="hybrid-alpha",code="HY-A")
        self.other=Organization.objects.create(name="Hybrid Beta",slug="hybrid-beta",code="HY-B")
        for key,org,role,plan in (("analyst",self.org,Role.RoleName.RESEARCH_ANALYST,""),
                                  ("member",self.org,Role.RoleName.ORG_MEMBER,"GOLD"),
                                  ("free",self.org,Role.RoleName.ORG_MEMBER,"FREE"),
                                  ("foreign",self.other,Role.RoleName.RESEARCH_ANALYST,"")):
            u=User.objects.create_user(email=f"{key}@hybrid.example.test",password="fixture-password",is_verified=True)
            OrganizationMembership.objects.create(organization=org,user=u,role=ensure_default_role(role),signup_plan=plan)
            setattr(self,key,u)
        HybridResearchRun.objects.create(organization=self.org,fingerprint="a"*64,version=engine.VERSION,scope="archive",capital=100000,start=date(2022,1,3),end=date(2026,11,13),summary={"net":100},ledger=[],published=True)

    def test_investor_api_removed_and_not_assignable(self):
        c=Client(); c.force_login(self.member)
        self.assertEqual(c.get("/api/v1/recommendations/hybrid-research/",HTTP_X_ORGANIZATION_ID=str(self.org.pk)).status_code,404)
        self.assertEqual(StrategyDefinition.objects.filter(code="v55-hybrid").count(),0)
        self.assertEqual(StrategyScan.objects.count(),0)
        self.assertEqual(HybridResearchRun.objects.filter(organization=self.org,published=True).count(),1)

    def test_portal_is_tenant_and_role_scoped(self):
        c=Client(HTTP_HOST="localhost");url=reverse("org_portal:hybrid_v55",kwargs={"organization_slug":self.org.slug})
        c.force_login(self.analyst)
        detail=c.get(url)
        self.assertContains(detail,"V55 Hybrid")
        self.assertEqual(detail.context["active_nav"],"org_strategies")
        desk_path=reverse("org_portal:strategy_desk",kwargs={"organization_slug":self.org.slug})
        self.assertContains(detail,f' class="wi-nav-link is-active" href="{desk_path}"')
        desk=c.get(desk_path)
        self.assertContains(desk,"V55 Hybrid")
        self.assertIn("no-store",desk["Cache-Control"])
        for headers in ({"HTTP_HOST":"evil.example.test"},{"HTTP_FORWARDED":"for=192.0.2.1"},
                        {"HTTP_X_FORWARDED_FOR":"192.0.2.1"},{"HTTP_X_FORWARDED_HOST":"evil.example.test"},
                        {"HTTP_X_REAL_IP":"192.0.2.1"},{"HTTP_X_FORWARDED_PROTO":"https"}):
            self.assertEqual(c.get(url,**headers).status_code,403)
            hostile=c.get(reverse("org_portal:strategy_desk",kwargs={"organization_slug":self.org.slug}),**headers)
            self.assertNotContains(hostile,"V55 Hybrid")
        self.assertNotContains(desk,"Weighted Risky V55")
        self.assertEqual(c.get(f"/o/{self.org.slug}/workspace/strategies/weighted-risky/").status_code,404)
        self.assertEqual(c.get(url,REMOTE_ADDR="192.0.2.1").status_code,403)
        with override_settings(DEBUG=False):self.assertEqual(c.get(url).status_code,403)
        c.force_login(self.member);self.assertNotEqual(c.get(url).status_code,200)
        c.force_login(self.foreign);self.assertNotEqual(c.get(url).status_code,200)


    def test_forward_readiness_actions_require_market_calendar(self):
        import datetime as dt
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        from .v55 import paper
        from .v55.scheduler import trading_day
        self.assertFalse(trading_day(date(2026,12,26),automatic=True))
        self.assertTrue(trading_day(date(2026,12,28),automatic=True))
        c=Client(HTTP_HOST="localhost");c.force_login(self.analyst)
        url=reverse("org_portal:hybrid_v55",kwargs={"organization_slug":self.org.slug})
        clock=dt.datetime(2026,12,26,9,20,tzinfo=paper.IST)
        with TemporaryDirectory() as tmp, patch("apps.recommendations.hybrid_v55.forward.root",return_value=Path(tmp)), patch.object(paper,"now",return_value=clock), patch("apps.recommendations.v55.portal.start_scan") as start, patch.object(paper,"connect") as connect:
            response=c.get(url)
            self.assertNotContains(response,"Forward validation pending")
            self.assertContains(response,'>Equity</span>')
            self.assertContains(response,'form="hybrid-start-form"')
            self.assertContains(response,"does not reserve or use broker funds")
            self.assertContains(response,">Start scan</button>")
            self.assertContains(response,"Historical trade counts are not forward scan counts.")
            html=response.content.decode()
            self.assertLess(html.index("Today's shortlisted stocks"),html.index("Historical backtest"))
            self.assertContains(response,'<details class="sd-detail"><summary>Scan requirements &amp; evidence</summary>',html=False)
            self.assertContains(response,'<details class="sd-detail"><summary>Replay evidence</summary>',html=False)
            self.assertContains(response,'<details class="sd-detail"><summary>Strategy workflow &amp; rules</summary>',html=False)
            self.assertContains(response,"Simulated trade history")
            result=c.post(url,{"action":"run_paper","capital":20000},follow=True)
            self.assertContains(result,"NSE is closed or its calendar is unverified.")
            self.assertEqual(c.post(url,{"action":"start"}).status_code,403)
            start.assert_not_called();connect.assert_not_called()
        self.assertEqual(StrategyScan.objects.count(),0)
        self.assertEqual(StrategyDefinition.objects.filter(code="v55-hybrid").count(),0)

    def test_matched_panels_have_only_own_metrics_and_no_curve(self):
        from django.template.loader import render_to_string
        from apps.organizations.templatetags.indian_currency import inr
        run=HybridResearchRun.objects.get(organization=self.org)
        original=dict(net=182034.75,trades=681,days=520,win_rate=41.26,dd=16212.47,fees=28718.68,wins=281,losses=400,years={"2022":-100})
        run.summary=dict(net=203750.22,trades=739,days=578,win_rate=41.27,dd=19744.36,fees=33148.93,wins=305,losses=434,years={"2022":200},original_v55=original)
        run.save(update_fields=["summary"])
        c=Client(HTTP_HOST="localhost");c.force_login(self.analyst)
        for url,own,other in (
                (f"/o/{self.org.slug}/workspace/v55/",182034.75,203750.22),
                (f"/o/{self.org.slug}/workspace/strategies/v55-hybrid/",203750.22,182034.75)):
            response=c.get(url)
            self.assertContains(response,inr(own,True))
            self.assertNotContains(response,inr(other,True))
            self.assertNotContains(response,inr(21715.47,True))
            self.assertContains(response,"Year-wise net P&amp;L")
            self.assertNotContains(response,"Historical simulated equity curve")
            self.assertNotContains(response,"hy-chart")
        self.assertEqual(inr(-203750.22,True),"-\u20b92,03,750.22")
        self.assertEqual(inr(0,True),"\u20b90.00")
        self.assertEqual(inr(10000000),"\u20b91,00,00,000.00")

    def test_comparison_defers_ledger_until_trade_history_requested(self):
        from django.test import RequestFactory
        from .hybrid_v55.portal import comparison_context
        request=RequestFactory().get("/?scope=archive&wallet=100000",HTTP_HOST="localhost")
        with self.assertNumQueries(1):
            context=comparison_context(request,self.org)
            self.assertIn("ledger",context["run"].get_deferred_fields())
        with self.assertNumQueries(1):
            context=comparison_context(request,self.org,include_ledger=True)
            self.assertEqual(context["run"].ledger,[])
            self.assertNotIn("ledger",context["run"].get_deferred_fields())
