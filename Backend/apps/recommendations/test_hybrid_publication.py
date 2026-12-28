"""Offline coverage for analyst-only preparation; no publication or broker calls."""
from datetime import datetime, timedelta
from unittest.mock import patch
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from apps.accounts.models import User,Role
from apps.accounts.services import ensure_default_role
from apps.organizations.models import Organization,OrganizationMembership
from .strategy_models import StrategyDefinition,StrategyScan
from .hybrid_v55 import publication as p
from .options_radar.service import publish_scan
from .v55 import paper

@override_settings(DEBUG=True)
class HybridPublicationTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name="Review",slug="review",code="REV")
        self.other=Organization.objects.create(name="Foreign",slug="foreign",code="FOR")
        self.analyst=User.objects.create_user(email="analyst@fixture.test",password="fixture",is_verified=True)
        self.member=User.objects.create_user(email="member@fixture.test",password="fixture",is_verified=True)
        OrganizationMembership.objects.create(user=self.analyst,organization=self.org,role=ensure_default_role(Role.RoleName.RESEARCH_ANALYST))
        OrganizationMembership.objects.create(user=self.member,organization=self.org,role=ensure_default_role(Role.RoleName.ORG_MEMBER))
        self.clock=datetime(2026,12,28,9,41,10,tzinfo=paper.IST)
        self.enterContext(patch("apps.recommendations.hybrid_v55.forward.active_local_kite_session",
                                return_value=("fixture","fixture",self.org.pk)))
        self.state=dict(status="running",organization=self.org.pk,day=str(self.clock.date()),market_source=p.JOURNAL_SOURCE,last_completed=25,
            entries=[dict(ticker="FIXTURE",date=str(self.clock.date()),minute=25,arm="confluence",kind="market-derived entry observation",
                observed_at=self.clock.isoformat(),stop=99.,entry=100.,target=105.)],counts={})
        self.definition=StrategyDefinition.objects.create(organization=self.org,code=p.CODE,name="Hybrid",version=p.VERSION,enabled=True,symbols=["FIXTURE"])
        a=patch.object(p.forward,"read_state",return_value=self.state);a.start();self.addCleanup(a.stop)
        a=patch.object(p,"blocked_scopes",return_value=[]);a.start();self.addCleanup(a.stop)
    def test_candidate_is_idempotent_and_not_published(self):
        first=p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock)
        second=p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock)
        self.assertEqual(first.pk,second.pk)
        self.assertEqual(first.status,"candidate")
        self.assertIsNone(first.published_at)
        self.assertFalse(first.result["execution_available"])
        self.assertEqual(StrategyScan.objects.count(),1)
    def test_denied_wrong_role_tenant_and_disabled_symbol(self):
        for org,user,symbol in ((self.org,self.member,"FIXTURE"),(self.other,self.analyst,"FIXTURE"),(self.org,self.analyst,"MISSING")):
            with self.assertRaises(ValidationError):p.prepare_candidate(org,user,symbol,self.clock)
        self.definition.enabled=False;self.definition.save()
        with self.assertRaises(ValidationError):p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock)
        self.assertEqual(StrategyScan.objects.count(),0)
    def test_denies_stale_and_synthetic(self):
        with self.assertRaises(ValidationError):p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock+timedelta(seconds=100))
        with patch.object(p.forward,"active_local_kite_session",return_value=("fixture","fixture",self.other.pk)):
            with self.assertRaises(ValidationError):p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock)
        self.state["market_source"]="fixture"
        with self.assertRaises(ValidationError):p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock)
        self.assertEqual(StrategyScan.objects.count(),0)
    def test_publication_rechecks_current_source(self):
        row=p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock)
        self.state["entries"][0]["target"]=110.
        with self.assertRaises(ValidationError):publish_scan(row,self.analyst,now=self.clock)
        row.refresh_from_db();self.assertEqual(row.status,"candidate")
    def test_demo_manual_publication_requires_explicit_analyst(self):
        row=p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock)
        with self.assertRaises(ValidationError):publish_scan(row,self.member,now=self.clock)
        row=publish_scan(row,self.analyst,now=self.clock)
        self.assertEqual(row.status,"published")
        self.assertEqual(row.published_by,self.analyst)
        self.assertFalse(row.result["execution_available"])
    def test_empty_allowlist_still_requires_actual_journal_symbol(self):
        self.definition.symbols=[];self.definition.save()
        with self.assertRaises(ValidationError):p.prepare_candidate(self.org,self.analyst,"UNKNOWN",self.clock)
        scan=p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock)
        self.assertEqual(publish_scan(scan,self.analyst,now=self.clock).status,"published")
    def test_local_configuration_and_investor_feed(self):
        from io import StringIO
        from django.core.management import call_command,CommandError
        from apps.recommendations.strategy_models import StrategyAssignment
        from apps.recommendations.options_radar.api import AssignedStrategySignals
        from rest_framework.test import APIRequestFactory,force_authenticate
        membership=OrganizationMembership.objects.get(user=self.member,organization=self.org)
        membership.signup_plan="PLATINUM";membership.save(update_fields=["signup_plan"])
        from apps.subscriptions.models import SubscriptionPlan, UserSubscription
        plan=SubscriptionPlan.objects.create(organization=self.org,plan_name="Fixture",plan_code="MANFIX",price=100)
        UserSubscription.objects.create(user=self.member,subscription_plan=plan,start_date=self.clock-timedelta(days=1),
            end_date=self.clock+timedelta(days=1),status="ACTIVE")
        out=StringIO()
        call_command("configure_hybrid_feed",organization=self.org.slug,member_id=membership.pk,stdout=out)
        self.assertFalse(StrategyAssignment.objects.exists())
        with self.assertRaises(CommandError):call_command("configure_hybrid_feed",organization=self.other.slug,member_id=membership.pk,apply=True,stdout=out)
        call_command("configure_hybrid_feed",organization=self.org.slug,member_id=membership.pk,apply=True,stdout=out)
        self.assertEqual(StrategyAssignment.objects.count(),1)
        row=p.prepare_candidate(self.org,self.analyst,"FIXTURE",self.clock)
        request=APIRequestFactory().get("/api/v1/recommendations/strategy-signals/",HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        force_authenticate(request,self.member)
        with patch("apps.recommendations.options_radar.api.timezone.now",return_value=self.clock):
            data=AssignedStrategySignals.as_view()(request).data["data"]
            self.assertEqual(data["signals"],[])
            self.assertTrue(next(x for x in data["catalog"] if x["code"]==p.CODE)["available"])
        publish_scan(row,self.analyst,now=self.clock)
        request=APIRequestFactory().get("/api/v1/recommendations/strategy-signals/",HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        force_authenticate(request,self.member)
        with patch("apps.recommendations.options_radar.api.timezone.now",return_value=self.clock):
            signals=AssignedStrategySignals.as_view()(request).data["data"]["signals"]
        self.assertEqual(len(signals),1)
        self.assertFalse(signals[0]["execution_enabled"])

    @override_settings(HYBRID_AUTO_PUBLISH_ORGANIZATIONS=["review"],
                       HYBRID_ASSISTED_REVIEW_ORGANIZATIONS=["review"])
    def test_auto_publish_review_requires_current_source_entitlement_and_exact_terms(self):
        from decimal import Decimal
        from django.utils import timezone
        from apps.instruments.models import Exchange, Instrument
        from apps.subscriptions.models import SubscriptionPlan, UserSubscription
        from .models import Recommendation
        from .strategy_models import StrategyAssignment
        from .hybrid_v55 import order_review
        self.state["entries"][0]["shares"]=10
        exchange,_=Exchange.objects.get_or_create(exchange_code="NSE",defaults={"exchange_name":"NSE"})
        Instrument.objects.create(exchange=exchange,trading_symbol="FIXTURE",underlying_symbol="FIXTURE",
                                  tick_size=Decimal(".05"))
        membership=OrganizationMembership.objects.get(user=self.member,organization=self.org)
        membership.signup_plan="PLATINUM";membership.save(update_fields=["signup_plan"])
        StrategyAssignment.objects.create(strategy=self.definition,membership=membership)
        with patch.object(p.paper,"now",return_value=self.clock):
            self.state["synthetic"]=True
            self.assertEqual(p.auto_publish(self.org,self.analyst,self.clock),[])
            self.state.pop("synthetic")
            published=p.auto_publish(self.org,self.analyst,self.clock)
            self.assertEqual(len(published),1)
            self.assertEqual(p.auto_publish(self.org,self.analyst,self.clock),[])
        scan=StrategyScan.objects.get(pk=published[0])
        rec=Recommendation.objects.get(recommendation_code=f"HYBRID-SIGNAL-{scan.pk}")
        self.assertEqual(rec.legs.get().recommended_quantity,10)
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock))
        plan=SubscriptionPlan.objects.create(organization=self.org,plan_name="Fixture",plan_code="FIXTURE",price=100)
        current=timezone.now()
        subscription=UserSubscription.objects.create(user=self.member,subscription_plan=plan,start_date=min(current,self.clock)-timedelta(days=1),end_date=max(current,self.clock)+timedelta(days=1),status="ACTIVE")
        self.assertEqual(order_review.review_id(scan,self.member,self.clock),rec.pk)
        from .options_radar.api import AssignedStrategySignals
        from rest_framework.test import APIRequestFactory, force_authenticate
        request=APIRequestFactory().get("/api/v1/recommendations/strategy-signals/",HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        force_authenticate(request,self.member)
        with patch("apps.recommendations.options_radar.api.timezone.now",return_value=self.clock):
            feed=AssignedStrategySignals.as_view()(request).data["data"]
            signal=feed["signals"][0]
        hybrid=next(item for item in feed["catalog"] if item["code"]==p.CODE)
        self.assertEqual(hybrid["status"],"Published signals available")
        self.assertEqual(signal["live_review_id"],rec.pk)
        self.assertTrue(signal["execution_enabled"])
        from apps.executions.services import initiate_execution
        from common.exceptions import ValidationError as APIValidationError
        with patch.object(p.paper,"now",return_value=self.clock):
            for mode,org in (("AUTOMATED",self.org),("MANUAL",self.org),("ASSISTED",self.other)):
                with self.assertRaises(APIValidationError):
                    initiate_execution(user=self.member,recommendation=rec,execution_mode=mode,
                                       idempotency_key=f"fixture-{mode}",organization=org)
        from .strategy_models import StrategyPreference
        for age in (89,90,91):
            at=self.clock.replace(second=0)+timedelta(seconds=age)
            self.assertEqual(order_review.review_id(scan,self.member,at),rec.pk if age==89 else None)
        self.state["status"]="stopped"
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock))
        self.state["status"]="running"
        pref=StrategyPreference.objects.create(membership=membership,completed=False,codes=[p.CODE])
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock))
        pref.completed=True
        pref.codes=["v55-long"]
        pref.save()
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock))
        pref.codes=[p.CODE]
        pref.save()
        membership.is_active=False
        membership.save()
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock))
        membership.is_active=True
        membership.signup_plan="FREE"
        membership.save()
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock))
        membership.signup_plan="PLATINUM"
        membership.save()
        self.assertEqual(order_review.review_id(scan,self.member,self.clock),rec.pk)
        self.assertIsNone(order_review.review_id(scan,self.analyst,self.clock))
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock+timedelta(seconds=100)))
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock-timedelta(seconds=1)))
        rec.legs.update(recommended_quantity=11)
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock))
        rec.legs.update(recommended_quantity=10)
        subscription.status="EXPIRED";subscription.save(update_fields=["status"])
        self.assertIsNone(order_review.review_id(scan,self.member,self.clock))
        with patch("apps.recommendations.options_radar.api.timezone.now",return_value=self.clock):
            self.assertEqual(AssignedStrategySignals.as_view()(request).data["data"]["signals"],[])

    def test_automatic_publication_default_off(self):
        self.assertEqual(p.auto_publish(self.org,self.analyst,self.clock),[])
        self.assertFalse(StrategyScan.objects.exists())

    def test_scanner_namespaces_cannot_be_created_or_renamed_through_generic_service(self):
        from .models import Recommendation
        from .services import update_recommendation
        from common.exceptions import ValidationError as APIValidationError
        for old,new in (("HYBRID-SIGNAL-1","ORDINARY"),("ORDINARY","HYBRID-SIGNAL-1"),
                        ("V55-SIGNAL-1","ORDINARY"),("ORDINARY","V55-SIGNAL-1")):
            fixture=Recommendation(recommendation_code=old,status="DRAFT")
            with self.assertRaises(APIValidationError):
                update_recommendation(recommendation=fixture,updated_by=self.analyst,validated_data={"recommendation_code":new})
            self.assertEqual(fixture.recommendation_code,old)

    @override_settings(HYBRID_AUTO_PUBLISH_ORGANIZATIONS=["review"],
                       HYBRID_ASSISTED_REVIEW_ORGANIZATIONS=["review"])
    def test_hybrid_signal_to_explicit_confirmed_mock_order_end_to_end(self):
        self._confirmed_order(long=False)

    @override_settings(V55_AUTO_REVIEW_ORGANIZATIONS=["review"])
    def test_long_signal_to_explicit_confirmed_mock_order_end_to_end(self):
        self.clock=self.clock.replace(minute=32)
        self.definition.code="v55-long"
        self.definition.version="1"
        self.definition.save(update_fields=["code","version"])
        self._confirmed_order(long=True)

    def _confirmed_order(self, *, long):
        from decimal import Decimal
        from types import SimpleNamespace
        from unittest.mock import Mock
        from django.utils import timezone
        from apps.instruments.models import Exchange, Instrument
        from apps.subscriptions.models import SubscriptionPlan, UserSubscription
        from apps.brokers.models import Broker, UserBrokerAccount
        from apps.executions import services
        from apps.executions.models import TradeExecution, DailyEntryBudget
        from apps.orders.models import BrokerOrder
        from integrations.brokers.base import OrderResponse
        from .strategy_models import StrategyAssignment
        from .options_radar.api import AssignedStrategySignals
        from .views import RecommendationDetailView, RecommendationExecuteView
        from .v55 import sizing
        from rest_framework.test import APIRequestFactory, force_authenticate
        self.state["entries"][0]["shares"]=10
        exchange,_=Exchange.objects.get_or_create(exchange_code="NSE",defaults={"exchange_name":"NSE"})
        Instrument.objects.create(exchange=exchange,trading_symbol="FIXTURE",underlying_symbol="FIXTURE",
                                  tick_size=Decimal(".05"))
        membership=OrganizationMembership.objects.get(user=self.member,organization=self.org)
        membership.signup_plan="PLATINUM";membership.save(update_fields=["signup_plan"])
        StrategyAssignment.objects.create(strategy=self.definition,membership=membership)
        now=timezone.now()
        plan=SubscriptionPlan.objects.create(organization=self.org,plan_name="Fixture",plan_code="FIXTURE",price=100)
        UserSubscription.objects.create(user=self.member,subscription_plan=plan,start_date=min(now,self.clock)-timedelta(days=1),
            end_date=max(now,self.clock)+timedelta(days=1),status="ACTIVE")
        broker=Broker.objects.get(broker_code="ZERODHA",organization=None)
        account=UserBrokerAccount(user=self.member,organization=self.org,broker=broker,broker_client_id="fixture-A")
        account.mark_connected(access_token="fixture-only",refresh_token=None,expires_at=None);account.save()
        alternate=UserBrokerAccount(user=self.member,organization=self.org,broker=broker,broker_client_id="fixture-B")
        alternate.mark_connected(access_token="fixture-only",refresh_token=None,expires_at=None);alternate.save()
        adapter=Mock()
        adapter.get_funds.return_value=SimpleNamespace(segments={"equity":{"enabled":True,"net":"20000",
            "available":{"cash":"20000","collateral":"0"}}})
        adapter.place_order.return_value=OrderResponse("fixture-order",None,"OPEN",0,10,Decimal("0"))
        adapter.get_trade_book.return_value=[]
        http=self.enterContext(patch("requests.Session.request",side_effect=AssertionError("Network prohibited")))
        self.enterContext(patch.object(services.BrokerAdapterFactory,"get_adapter_for_account",return_value=adapter))
        self.enterContext(patch.object(services,"account_capabilities",return_value={"orders":True}))
        self.enterContext(patch.object(sizing,"account_capabilities",return_value={"orders":True}))
        self.enterContext(patch("apps.analytics.services.recalculate_strategy_pnl"))
        self.enterContext(patch("apps.executions.tasks.submit_execution_orders_task.delay"))
        frozen=self.enterContext(patch.object(p.paper,"now",return_value=self.clock))
        api_now=self.enterContext(patch("django.utils.timezone.now",return_value=self.clock))
        factory=APIRequestFactory()
        def request(view,path,*,data=None,rec_id=None,query=None):
            attrs={"HTTP_X_ORGANIZATION_ID":str(self.org.pk)}
            req=factory.get(path,query or {},**attrs) if data is None else factory.post(path,data,format="json",**attrs)
            force_authenticate(req,self.member)
            return view.as_view()(req,**({"rec_id":rec_id} if rec_id else {}))
        if long:
            import json
            from tempfile import TemporaryDirectory
            from pathlib import Path
            from .v55 import api, portal
            folder=Path(self.enterContext(TemporaryDirectory()))
            self.enterContext(patch.object(portal,"journal",return_value=folder))
            self.enterContext(patch.object(api,"journal",return_value=folder))
            self.enterContext(patch.object(portal,"active_local_kite_session",return_value=("fixture","fixture",self.org.pk)))
            lock=folder/f"{self.clock.date()}.lock"
            lock.touch()
            evidence=dict(source="kite_historical_candles",signal_at=self.clock.replace(second=0).isoformat(),
                          observed_at=self.clock.isoformat(),pattern=27,entry=100.,stop=99.,target=105.,proposed_quantity=10)
            signal=dict(ticker="FIXTURE",entry_time="09:31",entry=100.,stop=99.,target=105.,shares=10,
                        reason="pending",evidence=evidence)
            state=dict(trades=[signal],asof=self.clock.isoformat(),market_source="kite-v55-verified-scoped",
                       organization=self.org.pk,day=str(self.clock.date()),coverage_complete=True)
            lock.with_suffix(".json").write_text(json.dumps(state))
            portal.publish_pending(state,lock,self.org,self.analyst)
            feed=request(api.PaperFeed,"/api/v1/recommendations/paper/").data["data"]
            self.assertEqual((feed[0]["live_entry"],feed[0]["live_stop"],feed[0]["live_target"]),(100.,99.,105.))
            self.assertEqual(feed[0]["model_quantity_ceiling"],10)
        else:
            self.assertEqual(len(p.auto_publish(self.org,self.analyst,self.clock)),1)
            feed=request(AssignedStrategySignals,"/api/v1/recommendations/strategy-signals/").data["data"]["signals"]
            self.assertTrue(feed[0]["execution_enabled"])
        self.assertFalse(TradeExecution.objects.exists())
        adapter.place_order.assert_not_called()
        self.assertEqual(len(feed),1)
        rec_id=feed[0]["live_review_id"]
        path=f"/api/v1/recommendations/{rec_id}/"
        detail=request(RecommendationDetailView,path,rec_id=rec_id)
        self.assertEqual(detail.status_code,200)
        from apps.instruments.models import BrokerInstrument
        def sizing_review():
            return request(RecommendationDetailView,path,rec_id=rec_id,query={"preview":"v55-size","account_id":account.pk})
        self.assertGreaterEqual(sizing_review().status_code,400)
        mapping=BrokerInstrument.objects.create(broker=broker,instrument=Instrument.objects.get(trading_symbol="FIXTURE"),
            broker_trading_symbol="WRONG",broker_instrument_token="12345",effective_from=self.clock.date())
        self.assertGreaterEqual(sizing_review().status_code,400)
        mapping.broker_trading_symbol="FIXTURE"
        mapping.effective_from=self.clock.date()-timedelta(days=2)
        mapping.effective_to=self.clock.date()-timedelta(days=1)
        mapping.save()
        self.assertGreaterEqual(sizing_review().status_code,400)
        mapping.effective_to=None
        mapping.save()
        quote=sizing_review()
        self.assertEqual(quote.status_code,200)
        terms=quote.data["data"]
        self.assertEqual(terms["quantity"],10)
        self.assertLessEqual(Decimal(terms["planned_risk"]),Decimal("100"))
        adapter.place_order.assert_not_called()
        payload=dict(execution_mode="ASSISTED",user_broker_account_id=account.pk,recommendation_version=2 if long else 1,
                     idempotency_key="fixture-confirm",v55_size_ticket=terms["ticket"])
        from apps.organizations.models import TradingPause
        from apps.organizations.risk_controls import strategy_key
        pause=TradingPause.objects.create(key=strategy_key(self.org.pk),organization=self.org,active=True)
        self.assertGreaterEqual(request(RecommendationExecuteView,path+"execute/",rec_id=rec_id,data=payload).status_code,400)
        pause.active=False
        pause.save()
        available=adapter.get_funds.return_value.segments["equity"]["available"]
        available["cash"]="100"
        self.assertGreaterEqual(request(RecommendationExecuteView,path+"execute/",rec_id=rec_id,data=payload).status_code,400)
        available["cash"]="20000"
        from django.core import signing
        with patch.object(signing.time,"time",return_value=signing.time.time()+36):
            self.assertGreaterEqual(request(RecommendationExecuteView,path+"execute/",rec_id=rec_id,data=payload).status_code,400)
        adapter.place_order.assert_not_called()
        self.assertFalse(TradeExecution.objects.exists())
        # A different broker account or expired observation cannot reuse that review.
        denied=request(RecommendationExecuteView,path+"execute/",rec_id=rec_id,data={**payload,"user_broker_account_id":alternate.pk})
        self.assertGreaterEqual(denied.status_code,400)
        mapping.broker_instrument_token="1111"
        mapping.save()
        denied=request(RecommendationExecuteView,path+"execute/",rec_id=rec_id,data=payload)
        self.assertGreaterEqual(denied.status_code,400)
        mapping.broker_instrument_token="12345"
        mapping.save()
        frozen.return_value=api_now.return_value=self.clock+timedelta(seconds=100)
        denied=request(RecommendationExecuteView,path+"execute/",rec_id=rec_id,data=payload)
        self.assertGreaterEqual(denied.status_code,400)
        frozen.return_value=api_now.return_value=self.clock
        self.assertFalse(TradeExecution.objects.exists())
        approved=request(RecommendationExecuteView,path+"execute/",rec_id=rec_id,data=payload)
        self.assertEqual(approved.status_code,201,approved.data)
        execution=TradeExecution.objects.get()
        self.assertEqual(sizing.uncommitted_cash(account,Decimal("20000")), Decimal("18998"))
        self.assertEqual(sizing.uncommitted_cash(alternate,Decimal("20000")), Decimal("20000"))
        services.process_assisted_execution_orders(execution.pk)
        services.process_assisted_execution_orders(execution.pk)
        adapter.place_order.assert_called_once()
        order=adapter.place_order.call_args.args[0]
        self.assertEqual((order.transaction_type,order.quantity,order.order_type,order.product_type,order.price),
                         ("BUY",10,"LIMIT","MIS",Decimal("100")))
        self.assertEqual(BrokerOrder.objects.count(),1)
        self.assertEqual(DailyEntryBudget.objects.get().committed,Decimal("1000"))
        retry=request(RecommendationExecuteView,path+"execute/",rec_id=rec_id,data=payload)
        self.assertEqual(retry.status_code,200)
        duplicate=request(RecommendationExecuteView,path+"execute/",rec_id=rec_id,data={**payload,"idempotency_key":"fixture-fresh"})
        self.assertGreaterEqual(duplicate.status_code,400)
        self.assertEqual(TradeExecution.objects.count(),1)
        adapter.place_order.assert_called_once()
        http.assert_not_called()
