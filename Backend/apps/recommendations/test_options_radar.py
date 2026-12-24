"""Offline deterministic Options Radar and tenant isolation tests."""
from datetime import datetime, timedelta
from copy import deepcopy
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User, Role
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization, OrganizationMembership
from .strategy_models import StrategyDefinition, StrategyAssignment, StrategyScan
from .options_radar import engine, service
from .options_radar.api import AssignedStrategySignals

CLOCK=datetime(2026,12,24,10,0,tzinfo=engine.IST)


def snapshot(clock=CLOCK):
    spot=10000
    prices=[]
    for k in range(9500,10501,50):
        # Positive bid/ask and verified timestamps; synthetic quotes only.
        row={"strike":k}
        for typ in ("CE","PE"):
            intrinsic=max(0,spot-k) if typ=="CE" else max(0,k-spot)
            price=max(10,120-abs(k-spot)*.4)+intrinsic
            row[typ]={"oi":10000 if (typ=="PE" and k==9800) or (typ=="CE" and k==10200) else 1000,
                      "oi_change":100,"iv":18,"bid":price-1,"ask":price+1,
                      "contract":f"NIFTY-FIXTURE-{k}-{typ}","observed_at":clock.isoformat()}
        prices.append(row)
    return {"symbol":"NIFTY","observed_at":clock.isoformat(),"expiry":"2026-12-31",
            "spot":spot,"lot_size":65,"daily_closes":[10000.]*70,
            "intraday_open":10000,"monthly_atm_iv":18,
            "intraday_closes":[{"close":10000+(-1)**i*10,"completed_at":(clock-timedelta(minutes=5*(6-i))).isoformat()} for i in range(6)],
            "chain":prices}


class RadarMathTests(SimpleTestCase):
    def test_neutral_confidence_not_directional_bug(self):
        result=engine.analyze(snapshot(),CLOCK)
        self.assertEqual(result["view"],"neutral")
        self.assertEqual(result["confidence"],100)
        self.assertTrue(result["candidates"])
        self.assertTrue(all(c["key"] in engine.ALLOWED for c in result["candidates"]))
        for c in result["candidates"]:
            self.assertGreater(c["max_loss"],0)
            self.assertGreater(c["max_profit"],0)
            self.assertEqual(c["legs"][0]["side"],"BUY")
            self.assertEqual(len(c["legs"]),4)
            self.assertAlmostEqual(c["max_profit"],c["credit"]*65,places=1)

    def test_invalid_data_fails_closed(self):
        s=snapshot()
        s["chain"][10]["CE"]["bid"]=0
        self.assertFalse(engine.analyze(s,CLOCK)["eligible"])
        self.assertFalse(engine.analyze(snapshot(),CLOCK+timedelta(seconds=91))["eligible"])
        self.assertFalse(engine.analyze(snapshot(),CLOCK-timedelta(seconds=1))["eligible"])
        s=snapshot()
        s["expiry"]="2026-12-24"
        self.assertFalse(engine.analyze(s,CLOCK)["eligible"])
        s=snapshot()
        s["lot_size"]=0
        self.assertFalse(engine.analyze(s,CLOCK)["eligible"])

    def test_low_iv_not_selling(self):
        s=snapshot()
        for row in s["chain"]:
            for typ in ("CE","PE"):
                row[typ]["iv"]=10
        result=engine.analyze(s,CLOCK)
        self.assertEqual(result["view"],"volatile")
        self.assertEqual(result["confidence"],0)
        self.assertFalse(result["eligible"])

    def test_missing_hedge_never_naked(self):
        s=snapshot()
        for row in s["chain"]:
            if row["strike"]!=10000:
                row["PE"]["bid"]=0
                row["CE"]["bid"]=0
        result=engine.analyze(s,CLOCK)
        self.assertFalse(result["eligible"])
        self.assertNotIn("best",result)


class StrategyTenantTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name="Radar Alpha",slug="radar-alpha",code="RADAR-A")
        self.other=Organization.objects.create(name="Radar Beta",slug="radar-beta",code="RADAR-B")
        member_role=ensure_default_role(Role.RoleName.ORG_MEMBER)
        analyst_role=ensure_default_role(Role.RoleName.RESEARCH_ANALYST)
        self.user=User.objects.create_user(email="radar-member@example.test",password="fixture-password",is_verified=True)
        self.analyst=User.objects.create_user(email="radar-analyst@example.test",password="fixture-password",is_verified=True)
        self.foreign=User.objects.create_user(email="radar-other@example.test",password="fixture-password",is_verified=True)
        self.mem=OrganizationMembership.objects.create(organization=self.org,user=self.user,role=member_role)
        self.analyst_mem=OrganizationMembership.objects.create(organization=self.org,user=self.analyst,role=analyst_role)
        self.foreign_mem=OrganizationMembership.objects.create(organization=self.other,user=self.foreign,role=member_role)
        self.strategy=StrategyDefinition.objects.create(organization=self.org,code=engine.CODE,name="Radar",version=engine.VERSION,symbols=["NIFTY"])
        self.factory=APIRequestFactory()

    def feed(self,user,org):
        r=self.factory.get("/api/v1/recommendations/strategy-signals/",HTTP_X_ORGANIZATION_ID=str(org.id))
        force_authenticate(r,user)
        return AssignedStrategySignals.as_view()(r)

    def test_strategy_default_disabled_scope_and_multiple_assignments(self):
        self.assertFalse(self.strategy.enabled)
        with self.assertRaises(ValidationError):
            StrategyAssignment.objects.create(strategy=self.strategy,membership=self.foreign_mem)
        StrategyAssignment.objects.create(strategy=self.strategy,membership=self.mem)
        other=StrategyDefinition.objects.create(organization=self.org,code="another",name="Another")
        StrategyAssignment.objects.create(strategy=other,membership=self.mem)
        data=self.feed(self.user,self.org).data["data"]
        self.assertEqual(len(data["strategies"]),2)
        self.assertEqual(data["signals"],[])
        self.assertEqual(self.feed(self.foreign,self.other).data["data"]["strategies"],[])

    def test_portal_permissions_and_assignment(self):
        from django.test import Client
        from django.urls import reverse
        admin=User.objects.create_user(email="radar-admin@example.test",password="fixture-password",is_verified=True)
        OrganizationMembership.objects.create(organization=self.org,user=admin,role=ensure_default_role(Role.RoleName.ORG_ADMIN))
        path=reverse("org_portal:strategy_desk",kwargs={"organization_slug":self.org.slug})
        c=Client()
        c.force_login(admin)
        response=c.get(path)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,"Strategy desk")
        response=c.post(path,{"action":"assign","strategy":self.strategy.pk,"member":self.mem.pk,"enabled":"1"})
        self.assertEqual(response.status_code,302)
        self.assertTrue(StrategyAssignment.objects.filter(strategy=self.strategy,membership=self.mem,enabled=True).exists())
        response=c.post(path,{"action":"assign","strategy":self.strategy.pk,"member":self.foreign_mem.pk,"enabled":"1"})
        self.assertEqual(response.status_code,404)
        c.force_login(self.analyst)
        directory=c.get(path)
        self.assertEqual(directory.status_code,200)
        self.assertContains(directory,"Open V55 workspace")
        self.assertContains(directory,reverse("org_portal:v55",kwargs={"organization_slug":self.org.slug}))
        self.assertContains(directory,"?strategy="+self.strategy.code)
        detail=c.get(path,{"strategy":self.strategy.code})
        self.assertContains(detail,"Backend signal review")
        self.assertContains(detail,"Back to all strategies")
        self.assertEqual(c.get(path,{"strategy":"not-a-strategy"}).status_code,404)
        self.assertEqual(c.post(path,{"action":"assign","strategy":self.strategy.pk,"member":self.mem.pk,"enabled":"0"}).status_code,403)
        c.force_login(self.foreign)
        self.assertNotEqual(c.get(path).status_code,200)

    def test_confirmation_expiry_and_publication_no_execution(self):
        self.strategy.enabled=True
        self.strategy.save(update_fields=["enabled"])
        StrategyAssignment.objects.create(strategy=self.strategy,membership=self.mem)
        d1=snapshot(CLOCK)
        d2=snapshot(CLOCK+timedelta(minutes=3))
        # Exercise admission using actual pure engine with mocked modeled EV only,
        # because synthetic chain premiums are not historical profitability evidence.
        with patch.object(engine,"expected_pnl",return_value=8.):
            s1=service.record_scan(self.strategy,d1,source="Synthetic fixture",now=CLOCK)
            s2=service.record_scan(self.strategy,d2,source="Synthetic fixture",now=CLOCK+timedelta(minutes=3))
        self.assertEqual(s1.status,"rejected")
        self.assertEqual(s2.status,"candidate")
        self.assertEqual(service.record_scan(self.strategy,d2,source="Synthetic fixture",now=CLOCK+timedelta(minutes=3)).pk,s2.pk)
        with self.assertRaises(ValidationError):
            service.publish_scan(s2,self.user,CLOCK+timedelta(minutes=3))
        with self.assertRaises(ValidationError):
            service.publish_scan(s2,self.analyst,CLOCK+timedelta(minutes=5))
        service.publish_scan(s2,self.analyst,CLOCK+timedelta(minutes=3))
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=CLOCK+timedelta(minutes=3)):
            data=self.feed(self.user,self.org).data["data"]
            self.assertEqual(len(data["signals"]),1)
            self.assertFalse(data["signals"][0]["execution_enabled"])
            self.assertEqual(self.feed(self.foreign,self.other).data["data"]["signals"],[])
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=CLOCK+timedelta(minutes=5)):
            self.assertEqual(self.feed(self.user,self.org).data["data"]["signals"],[])
        self.strategy.enabled=False
        self.strategy.save(update_fields=["enabled"])
        with patch("apps.recommendations.options_radar.api.timezone.now", return_value=CLOCK+timedelta(minutes=3)):
            self.assertEqual(self.feed(self.user,self.org).data["data"]["signals"],[])

class RadarSizingTests(SimpleTestCase):
    def test_20k_fails_closed_on_margin_and_risk(self):
        from .options_radar.sizing import lots_for_review
        base=dict(available_funds=20000,risk_fraction=.005,max_loss_per_lot=1000,charges_per_lot=20,
                  verified_initial_margin_per_lot=10000,verified_final_margin_per_lot=8000)
        self.assertEqual(lots_for_review(**base),0)
        self.assertEqual(lots_for_review(**{**base,"max_loss_per_lot":60}),1)
        self.assertEqual(lots_for_review(**{**base,"max_loss_per_lot":60,"verified_initial_margin_per_lot":25000}),0)
        self.assertEqual(lots_for_review(**{**base,"max_loss_per_lot":60,"verified_initial_margin_per_lot":None}),0)
