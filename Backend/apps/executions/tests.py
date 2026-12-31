"""
End-to-end integration tests verifying WiseInvestor business rules (BR-001..BR-016),
multi-leg MockBrokerAdapter execution, partial fills, rejections, idempotency,
subscription webhooks, P&L calculation, historical CSV import, and portfolio sync.
"""
from datetime import date
from decimal import Decimal
import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.audit.models import AdminAuditLog
from apps.brokers.models import Broker, UserBrokerAccount
from apps.executions.models import TradeExecution, TradeExecutionLeg
from apps.instruments.models import Exchange, Instrument
from apps.orders.models import BrokerOrder, BrokerOrderEvent, BrokerOrderFill
from apps.payments.models import Payment, PaymentWebhookEvent
from apps.portfolio.models import StrategyPnL
from apps.recommendations.models import Recommendation, RecommendationHistory
from integrations.brokers.mock import MockBrokerAdapter
from integrations.payments.base import MockPaymentGatewayAdapter


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
    FEATURE_FLAGS={"AUTOMATED_EXECUTION_ENABLED": False, "MOCK_BROKER_ENABLED": True},
)
class WiseInvestorPlatformTests(TestCase):
    def setUp(self):
        MockBrokerAdapter.reset_mock_stores()
        self.client = APIClient()

        self.analyst = User.objects.create_user(
            email="analyst@wiseinvestor.in",
            password="StrongPassword!123",
            first_name="Research",
            last_name="Analyst",
            is_verified=True,
            is_active=True,
        )
        assign_role(self.analyst, Role.RoleName.RESEARCH_ANALYST)

        self.user_a = User.objects.create_user(
            email="usera@wiseinvestor.in",
            password="StrongPassword!123",
            first_name="InvestorA",
            is_verified=True,
            is_active=True,
        )
        assign_role(self.user_a, Role.RoleName.USER)

        self.user_b = User.objects.create_user(
            email="userb@wiseinvestor.in",
            password="StrongPassword!123",
            first_name="InvestorB",
            is_verified=True,
            is_active=True,
        )
        assign_role(self.user_b, Role.RoleName.USER)

        self.nfo, _ = Exchange.objects.get_or_create(
            exchange_code="NFO",
            defaults={"exchange_name": "NSE Futures & Options"},
        )
        self.nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE",
            defaults={"exchange_name": "National Stock Exchange"},
        )

        self.ce_buy = Instrument.objects.create(
            exchange=self.nfo,
            instrument_token="NFO-24500CE",
            trading_symbol="NIFTY26NOV24500CE",
            underlying_symbol="NIFTY",
            instrument_type=Instrument.InstrumentType.CE,
            segment="NFO-OPT",
            expiry_date=date(2026, 11, 26),
            strike_price=Decimal("24500.00"),
            option_type="CE",
            lot_size=25,
            tick_size=Decimal("0.0500"),
        )
        self.ce_sell = Instrument.objects.create(
            exchange=self.nfo,
            instrument_token="NFO-24700CE",
            trading_symbol="NIFTY26NOV24700CE",
            underlying_symbol="NIFTY",
            instrument_type=Instrument.InstrumentType.CE,
            segment="NFO-OPT",
            expiry_date=date(2026, 11, 26),
            strike_price=Decimal("24700.00"),
            option_type="CE",
            lot_size=25,
            tick_size=Decimal("0.0500"),
        )
        self.pe_buy = Instrument.objects.create(
            exchange=self.nfo,
            instrument_token="NFO-24300PE",
            trading_symbol="NIFTY26NOV24300PE",
            underlying_symbol="NIFTY",
            instrument_type=Instrument.InstrumentType.PE,
            segment="NFO-OPT",
            expiry_date=date(2026, 11, 26),
            strike_price=Decimal("24300.00"),
            option_type="PE",
            lot_size=25,
            tick_size=Decimal("0.0500"),
        )
        self.pe_sell = Instrument.objects.create(
            exchange=self.nfo,
            instrument_token="NFO-24100PE",
            trading_symbol="NIFTY26NOV24100PE",
            underlying_symbol="NIFTY",
            instrument_type=Instrument.InstrumentType.PE,
            segment="NFO-OPT",
            expiry_date=date(2026, 11, 26),
            strike_price=Decimal("24100.00"),
            option_type="PE",
            lot_size=25,
            tick_size=Decimal("0.0500"),
        )

    def _connect_mock_broker(self, user: User) -> UserBrokerAccount:
        self.client.force_authenticate(user=user)
        conn_res = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "MOCK", "account_alias": f"{user.first_name}-Sandbox"},
            format="json",
        )
        self.assertEqual(conn_res.status_code, status.HTTP_200_OK)
        state = conn_res.data["data"]["state"]
        cb_res = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": state, "request_token": "mock_req_tok"},
        )
        self.assertEqual(cb_res.status_code, status.HTTP_200_OK)
        acct_id = cb_res.data["data"]["id"]
        # Ensure encrypted tokens are never exposed in API responses
        self.assertNotIn("access_token_encrypted", cb_res.data["data"])
        return UserBrokerAccount.objects.get(id=acct_id)

    def test_investor_quantity_equity_mock_shares_and_admin_ceiling(self):
        from apps.recommendations.services import create_recommendation
        from apps.executions.models import StrategyQuantityLimit
        from apps.organizations.models import Organization
        org = Organization.objects.create(name="Quantity fixture", slug="quantity-fixture", code="QFIX")
        inst = Instrument.objects.create(exchange=self.nse, instrument_token="QFIXEQ",
            trading_symbol="QFIXEQ", underlying_symbol="QFIXEQ", instrument_type="EQ",
            segment="NSE-EQ",lot_size=1,tick_size=Decimal("0.05"))
        rec = create_recommendation(created_by=self.analyst,
            validated_data={"title":"Investor equity fixture", "category":"EQUITY",
                "exchange":self.nse, "underlying_symbol":"QFIXEQ","status":"PUBLISHED",
                "investor_defined_quantity":True},
            legs_data=[{"instrument":inst,"transaction_type":"BUY","product_type":"CNC",
                "quantity_type":"UNITS","recommended_quantity":1}])
        account = self._connect_mock_broker(self.user_a)
        # Use the actual public investor API with the mock adapter only.
        self.client.force_authenticate(user=self.user_a)
        url=reverse("recommendations:recommendation-execute",args=[rec.pk])
        data={"execution_mode":"ASSISTED","user_broker_account_id":account.pk,
              "lots":30,"investor_quantity_confirmed":True,"idempotency_key":"equity-qty-fixture"}
        with self.captureOnCommitCallbacks(execute=True):
            response=self.client.post(url,data,format="json")
        self.assertEqual(response.status_code,201,response.data)
        self.assertEqual(TradeExecution.objects.get(recommendation=rec).legs.get().requested_quantity,30)
        # Explicit administrator cap retains the right to bound new investor-sized entries.
        from apps.executions.entry_limits import quantity_ceiling
        self.assertGreater(quantity_ceiling(rec,rec.legs.get(),org.pk),30)
        StrategyQuantityLimit.objects.create(organization=org,strategy_code="research-recommendation",max_quantity=20)
        self.assertEqual(quantity_ceiling(rec,rec.legs.get(),org.pk),20)

    def test_investor_quantity_explicit_confirm_mock_basket_and_idempotency(self):
        from apps.recommendations.services import create_recommendation
        rec = create_recommendation(created_by=self.analyst,
            validated_data={"title":"Investor sized fixture", "category":"OPTIONS",
                "exchange":self.nfo, "underlying_symbol":"NIFTY", "status":"PUBLISHED",
                "investor_defined_quantity":True},
            legs_data=[{"instrument":self.ce_buy,"transaction_type":"BUY","product_type":"NRML",
                "quantity_type":"LOTS","recommended_quantity":1},
                {"instrument":self.ce_sell,"transaction_type":"SELL","product_type":"NRML",
                "quantity_type":"LOTS","recommended_quantity":2}])
        account = self._connect_mock_broker(self.user_a)
        self.client.force_authenticate(user=self.user_a)
        url = reverse("recommendations:recommendation-execute", args=[rec.pk])
        base = {"execution_mode":"ASSISTED", "user_broker_account_id":account.pk,
                "lots":3,"idempotency_key":"investor-qty-fixture"}
        self.assertEqual(self.client.post(url, base, format="json").status_code, 400)
        missing = dict(base, investor_quantity_confirmed=True)
        missing.pop("lots")
        self.assertEqual(self.client.post(url, missing, format="json").status_code, 400)
        body = dict(base, investor_quantity_confirmed=True)
        illegal = dict(body, leg_overrides=[{"leg_number":1,"quantity":1}])
        self.assertEqual(self.client.post(url, illegal, format="json").status_code, 400)
        self.assertFalse(TradeExecution.objects.filter(recommendation=rec).exists())
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, body, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        execution = TradeExecution.objects.get(recommendation=rec)
        self.assertEqual(list(execution.legs.order_by("leg_number").values_list("requested_quantity",flat=True)), [75,150])
        self.assertEqual(self.client.post(url, body, format="json").status_code, 200)
        self.assertEqual(TradeExecution.objects.filter(recommendation=rec).count(),1)
        self.assertNotEqual(self.client.post(url, dict(body,lots=4), format="json").status_code, 201)
        self.assertEqual(TradeExecution.objects.filter(recommendation=rec).count(),1)

    def test_four_leg_recommendation_versioning_and_multi_user_execution(self):
        # Regular user cannot create recommendations (BR-010)
        self.client.force_authenticate(user=self.user_a)
        forbidden = self.client.post(
            reverse("admin_api:admin-recommendations-list"),
            {"title": "Illegal"},
            format="json",
        )
        self.assertEqual(forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Analyst creates 4-leg Iron Condor
        self.client.force_authenticate(user=self.analyst)
        create_res = self.client.post(
            reverse("admin_api:admin-recommendations-list"),
            {
                "title": "NIFTY Iron Condor",
                "description": "4-leg range-bound options strategy",
                "strategy_type": "NEUTRAL",
                "category": "OPTIONS",
                "underlying_symbol": "NIFTY",
                "exchange": self.nfo.id,
                "risk_level": "LOW",
                "visibility": "FREE",
                "legs": [
                    {
                        "leg_number": 1,
                        "instrument": self.ce_sell.id,
                        "transaction_type": "SELL",
                        "product_type": "NRML",
                        "quantity_type": "LOTS",
                        "recommended_quantity": 1,
                        "entry_price_min": "140.00",
                        "entry_price_max": "145.00",
                    },
                    {
                        "leg_number": 2,
                        "instrument": self.ce_buy.id,
                        "transaction_type": "BUY",
                        "product_type": "NRML",
                        "quantity_type": "LOTS",
                        "recommended_quantity": 1,
                    },
                    {
                        "leg_number": 3,
                        "instrument": self.pe_sell.id,
                        "transaction_type": "SELL",
                        "product_type": "NRML",
                        "quantity_type": "LOTS",
                        "recommended_quantity": 1,
                    },
                    {
                        "leg_number": 4,
                        "instrument": self.pe_buy.id,
                        "transaction_type": "BUY",
                        "product_type": "NRML",
                        "quantity_type": "LOTS",
                        "recommended_quantity": 1,
                    },
                ],
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        rec_id = create_res.data["data"]["id"]
        self.assertEqual(len(create_res.data["data"]["legs"]), 4)

        # Publish recommendation
        pub_res = self.client.post(
            reverse("admin_api:admin-recommendations-transition", args=[rec_id]),
            {"target_status": "PUBLISHED", "reason": "Approved for subscribers"},
            format="json",
        )
        self.assertEqual(pub_res.status_code, status.HTTP_200_OK)
        self.assertEqual(pub_res.data["data"]["status"], "PUBLISHED")

        # User A connects broker and executes 2 lots
        acct_a = self._connect_mock_broker(self.user_a)
        self.client.force_authenticate(user=self.user_a)
        with self.captureOnCommitCallbacks(execute=True):
            exec_a = self.client.post(
                reverse("recommendations:recommendation-execute", args=[rec_id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": acct_a.id,
                    "lots": 2,
                    "idempotency_key": "idem-usera-1",
                },
                format="json",
            )
        self.assertEqual(exec_a.status_code, status.HTTP_201_CREATED)
        exec_a_detail = self.client.get(
            reverse("executions:execution-detail", args=[exec_a.data["data"]["id"]])
        )
        self.assertEqual(exec_a_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(exec_a_detail.data["data"]["execution_status"], "COMPLETED")
        self.assertEqual(exec_a_detail.data["data"]["legs"][0]["requested_quantity"], 50)
        self.assertEqual(exec_a_detail.data["data"]["legs"][0]["filled_quantity"], 50)

        # Duplicate execution request with same idempotency_key returns existing batch without duplicate orders (BR-016)
        replay_a = self.client.post(
            reverse("recommendations:recommendation-execute", args=[rec_id]),
            {
                "execution_mode": "ASSISTED",
                "user_broker_account_id": acct_a.id,
                "lots": 2,
                "idempotency_key": "idem-usera-1",
            },
            format="json",
        )
        self.assertEqual(replay_a.status_code, status.HTTP_200_OK)
        self.assertEqual(BrokerOrder.objects.filter(user_broker_account=acct_a).count(), 4)

        # StrategyPnL computed for User A
        self.assertTrue(
            StrategyPnL.objects.filter(trade_execution_id=exec_a.data["data"]["id"]).exists()
        )

        # User B executes 5 lots independently
        acct_b = self._connect_mock_broker(self.user_b)
        self.client.force_authenticate(user=self.user_b)
        with self.captureOnCommitCallbacks(execute=True):
            exec_b = self.client.post(
                reverse("recommendations:recommendation-execute", args=[rec_id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": acct_b.id,
                    "lots": 5,
                    "idempotency_key": "idem-userb-1",
                },
                format="json",
            )
        self.assertEqual(exec_b.status_code, status.HTTP_201_CREATED)
        exec_b_detail = self.client.get(
            reverse("executions:execution-detail", args=[exec_b.data["data"]["id"]])
        )
        self.assertEqual(exec_b_detail.data["data"]["legs"][0]["requested_quantity"], 125)

        # Analyst modifies published recommendation -> RecommendationHistory & AuditLog updated; User A snapshot untouched
        self.client.force_authenticate(user=self.analyst)
        upd_res = self.client.put(
            reverse("admin_api:admin-recommendations-detail", args=[rec_id]),
            {"title": "NIFTY Iron Condor Amended", "change_reason": "Updated target"},
            format="json",
        )
        self.assertEqual(upd_res.status_code, status.HTTP_200_OK)
        self.assertTrue(RecommendationHistory.objects.filter(recommendation_id=rec_id).exists())
        self.assertTrue(AdminAuditLog.objects.filter(entity_id=str(rec_id)).exists())

        exec_a_obj = TradeExecution.objects.get(id=exec_a.data["data"]["id"])
        self.assertEqual(exec_a_obj.recommendation_snapshot["title"], "NIFTY Iron Condor")

    def test_partial_fill_and_isolated_leg_rejection(self):
        self.client.force_authenticate(user=self.analyst)
        create_res = self.client.post(
            reverse("admin_api:admin-recommendations-list"),
            {
                "title": "Bull Call Spread",
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "underlying_symbol": "NIFTY",
                "exchange": self.nfo.id,
                "status": "PUBLISHED",
                "legs": [
                    {
                        "leg_number": 1,
                        "instrument": self.ce_buy.id,
                        "transaction_type": "BUY",
                        "recommended_quantity": 1,
                    },
                    {
                        "leg_number": 2,
                        "instrument": self.ce_sell.id,
                        "transaction_type": "SELL",
                        "recommended_quantity": 1,
                    },
                ],
            },
            format="json",
        )
        rec_id = create_res.data["data"]["id"]

        acct_a = self._connect_mock_broker(self.user_a)
        self.client.force_authenticate(user=self.user_a)
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(
                reverse("recommendations:recommendation-execute", args=[rec_id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": acct_a.id,
                    "lots": 1,
                    "idempotency_key": "idem-partial-reject",
                    "leg_overrides": [
                        {"leg_number": 1, "simulation_mode": "PARTIAL"},
                        {"leg_number": 2, "simulation_mode": "REJECT"},
                    ],
                },
                format="json",
            )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        detail = self.client.get(
            reverse("executions:execution-detail", args=[res.data["data"]["id"]])
        )
        data = detail.data["data"]
        self.assertEqual(data["execution_status"], "PARTIAL")
        self.assertEqual(data["legs"][0]["execution_status"], "PARTIAL")
        self.assertGreater(data["legs"][0]["filled_quantity"], 0)
        self.assertLess(data["legs"][0]["filled_quantity"], 25)
        self.assertEqual(data["legs"][1]["execution_status"], "FAILED")
        self.assertEqual(BrokerOrderEvent.objects.count(), 2)
        self.assertEqual(BrokerOrderFill.objects.count(), 1)

    @override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.test", PAYMENT_CHECKOUT_MODE="DEMO")
    def test_premium_entitlement_and_idempotent_payment_webhook(self):
        self.client.force_authenticate(user=self.analyst)
        prem_res = self.client.post(
            reverse("admin_api:admin-recommendations-list"),
            {
                "title": "Premium Nifty Spread",
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "underlying_symbol": "NIFTY",
                "exchange": self.nfo.id,
                "visibility": "PREMIUM",
                "status": "PUBLISHED",
                "legs": [
                    {
                        "leg_number": 1,
                        "instrument": self.ce_buy.id,
                        "transaction_type": "BUY",
                        "recommended_quantity": 1,
                    }
                ],
            },
            format="json",
        )
        rec_id = prem_res.data["data"]["id"]

        # Unsubscribed user blocked from viewing or executing premium recommendation (BR-011)
        self.client.force_authenticate(user=self.user_a)
        detail_blocked = self.client.get(
            reverse("recommendations:recommendation-detail", args=[rec_id])
        )
        self.assertEqual(detail_blocked.status_code, status.HTTP_403_FORBIDDEN)

        # Subscribe to PRO_MONTHLY
        sub_res = self.client.post(
            reverse("subscriptions:subscribe"),
            {"plan_code": "PRO_MONTHLY"},
            format="json",
        )
        self.assertEqual(sub_res.status_code, status.HTTP_201_CREATED)
        gateway_order_id = sub_res.data["data"]["checkout"]["gateway_order_id"]

        # Simulate signed payment webhook
        webhook_payload = {
            "gateway": "MOCK_PAY",
            "event_id": "evt_123456",
            "event_type": "payment.captured",
            "gateway_order_id": gateway_order_id,
            "gateway_payment_id": "pay_mock_999",
        }
        raw_body = json.dumps(webhook_payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        sig = MockPaymentGatewayAdapter.sign_payload(webhook_payload)

        self.client.force_authenticate(user=None)
        wh_1 = self.client.generic(
            "POST",
            reverse("payments:payment-webhook"),
            raw_body,
            content_type="application/json",
            HTTP_X_WEBHOOK_SIGNATURE=sig,
        )
        self.assertEqual(wh_1.status_code, status.HTTP_200_OK)
        self.assertFalse(wh_1.data["data"]["duplicate"])

        # Duplicate webhook replay is idempotent
        wh_2 = self.client.generic(
            "POST",
            reverse("payments:payment-webhook"),
            raw_body,
            content_type="application/json",
            HTTP_X_WEBHOOK_SIGNATURE=sig,
        )
        self.assertEqual(wh_2.status_code, status.HTTP_200_OK)
        self.assertTrue(wh_2.data["data"]["duplicate"])
        self.assertEqual(PaymentWebhookEvent.objects.count(), 1)
        self.assertEqual(
            Payment.objects.get(gateway_order_id=gateway_order_id).payment_status,
            Payment.Status.CAPTURED,
        )

        # Subscribed user can now access premium recommendation
        self.client.force_authenticate(user=self.user_a)
        detail_ok = self.client.get(
            reverse("recommendations:recommendation-detail", args=[rec_id])
        )
        self.assertEqual(detail_ok.status_code, status.HTTP_200_OK)

    def test_historical_csv_import_and_execution_blocked(self):
        csv_content = (
            "recommendation_code,title,strategy_type,category,underlying_symbol,exchange_code,"
            "trading_symbol,instrument_type,lot_size,leg_number,transaction_type,product_type,"
            "quantity_type,recommended_quantity,entry_price_min,entry_price_max,gross_pnl,net_pnl,"
            "outcome_date\n"
            "HIST-001,Reliance Swing,BULLISH,EQUITY,RELIANCE,NSE,RELIANCE,EQ,1,1,BUY,CNC,UNITS,10,2750,2760,1500,1420,2026-10-15\n"
        )
        upload = SimpleUploadedFile(
            "historical.csv", csv_content.encode("utf-8"), content_type="text/csv"
        )
        self.client.force_authenticate(user=self.analyst)
        imp_res = self.client.post(
            reverse("admin_api:admin-recommendations-import"),
            {"file": upload},
            format="multipart",
        )
        self.assertEqual(imp_res.status_code, status.HTTP_201_CREATED)
        hist_rec = Recommendation.objects.get(recommendation_code="HIST-001")
        self.assertEqual(hist_rec.recommendation_type, Recommendation.RecommendationType.HISTORICAL)

        # Cannot execute historical recommendation (BR-009)
        self.client.force_authenticate(user=self.user_a)
        exec_res = self.client.post(
            reverse("recommendations:recommendation-execute", args=[hist_rec.id]),
            {"execution_mode": "MANUAL", "lots": 1},
            format="json",
        )
        self.assertEqual(exec_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(exec_res.data["error"]["code"], "HISTORICAL_EXECUTION_FORBIDDEN")

    def test_automated_mode_blocked_and_portfolio_sync_works(self):
        self.client.force_authenticate(user=self.analyst)
        rec = self.client.post(
            reverse("admin_api:admin-recommendations-list"),
            {
                "title": "Nifty Call",
                "strategy_type": "BULLISH",
                "category": "OPTIONS",
                "underlying_symbol": "NIFTY",
                "exchange": self.nfo.id,
                "status": "PUBLISHED",
                "legs": [
                    {
                        "leg_number": 1,
                        "instrument": self.ce_buy.id,
                        "transaction_type": "BUY",
                        "recommended_quantity": 1,
                    }
                ],
            },
            format="json",
        ).data["data"]

        acct_a = self._connect_mock_broker(self.user_a)
        self.client.force_authenticate(user=self.user_a)

        auto_res = self.client.post(
            reverse("recommendations:recommendation-execute", args=[rec["id"]]),
            {
                "execution_mode": "AUTOMATED",
                "user_broker_account_id": acct_a.id,
                "lots": 1,
            },
            format="json",
        )
        self.assertEqual(auto_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(auto_res.data["error"]["code"], "AUTOMATED_EXECUTION_DISABLED")

        # Portfolio sync & summary
        sync_res = self.client.post(reverse("portfolio:portfolio-sync"), format="json")
        self.assertEqual(sync_res.status_code, status.HTTP_200_OK)
        summary_res = self.client.get(reverse("portfolio:portfolio-summary"))
        self.assertEqual(summary_res.status_code, status.HTTP_200_OK)
        self.assertEqual(summary_res.data["data"]["connected_broker_count"], 1)
        self.assertGreaterEqual(summary_res.data["data"]["holdings_count"], 2)

        # Market indices & quotes
        idx_res = self.client.get(reverse("marketdata:indices"))
        # The mock portfolio is not a connected Zerodha market-data account.
        self.assertEqual(idx_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(idx_res.data["error"]["code"], "MARKET_DATA_ACCOUNT_REQUIRED")

    @override_settings(BROKER_DEFAULT_MAX_ACCOUNTS=5)
    def test_multi_tenant_portfolio_execution_order_and_legacy_isolation(self):
        from django.utils import timezone
        from apps.organizations.models import Organization, OrganizationMembership
        from apps.portfolio.models import Holding, Position

        org_a = Organization.objects.create(
            name="Tenant Alpha", slug="tenant-alpha", code="ALPHA"
        )
        org_b = Organization.objects.create(
            name="Tenant Beta", slug="tenant-beta", code="BETA"
        )
        org_member_role = Role.objects.get(role_name=Role.RoleName.ORG_MEMBER)
        assign_role(self.user_a, Role.RoleName.ORG_MEMBER)
        OrganizationMembership.objects.create(
            organization=org_a,
            user=self.user_a,
            role=org_member_role,
            is_active=True,
            is_default=True,
        )
        OrganizationMembership.objects.create(
            organization=org_b,
            user=self.user_a,
            role=org_member_role,
            is_active=True,
            is_default=False,
        )

        # Create Org-scoped published recommendations
        self.client.force_authenticate(user=self.analyst)
        rec_a = Recommendation.objects.create(
            recommendation_code="REC-ALPHA-001",
            title="Alpha Trade",
            strategy_type="BULLISH",
            category="OPTIONS",
            underlying_symbol="NIFTY",
            exchange=self.nfo,
            organization=org_a,
            created_by=self.analyst,
            status=Recommendation.Status.PUBLISHED,
        )
        rec_a.legs.create(
            leg_number=1,
            instrument=self.ce_buy,
            transaction_type="BUY",
            recommended_quantity=1,
        )
        rec_b = Recommendation.objects.create(
            recommendation_code="REC-BETA-001",
            title="Beta Trade",
            strategy_type="BEARISH",
            category="OPTIONS",
            underlying_symbol="NIFTY",
            exchange=self.nfo,
            organization=org_b,
            created_by=self.analyst,
            status=Recommendation.Status.PUBLISHED,
        )
        rec_b.legs.create(
            leg_number=1,
            instrument=self.ce_sell,
            transaction_type="SELL",
            recommended_quantity=1,
        )

        # Connect Org A, Org B, and an unscoped legacy account for user_a
        self.client.force_authenticate(user=self.user_a)

        def _connect_for_org(org, alias, client_id):
            start = self.client.post(
                reverse("brokers:broker-connect"),
                {"broker_code": "MOCK", "account_alias": alias, "broker_client_id": client_id},
                format="json",
                **({"HTTP_X_ORGANIZATION_ID": str(org.id)} if org else {}),
            )
            self.assertEqual(start.status_code, status.HTTP_200_OK)
            cb = self.client.get(
                reverse("brokers:broker-callback"),
                {"state": start.data["data"]["state"], "request_token": f"tok-{client_id}"},
                **({"HTTP_X_ORGANIZATION_ID": str(org.id)} if org else {}),
            )
            self.assertEqual(cb.status_code, status.HTTP_200_OK)
            return UserBrokerAccount.objects.get(id=cb.data["data"]["id"])

        acct_a = _connect_for_org(org_a, "Alpha Acct", "CL-ALPHA")
        acct_b = _connect_for_org(org_b, "Beta Acct", "CL-BETA")
        legacy_acct = UserBrokerAccount.objects.create(
            user=self.user_a,
            organization=None,
            broker=acct_a.broker,
            broker_client_id="CL-LEGACY",
            account_alias="Legacy Unscoped",
            status=UserBrokerAccount.Status.CONNECTED,
            is_connected=True,
        )

        # Seed distinct holdings/positions for Org A, Org B, and legacy account
        now = timezone.now()
        Holding.objects.create(
            user=self.user_a,
            user_broker_account=acct_a,
            instrument=self.ce_buy,
            quantity=10,
            average_price=Decimal("100.00"),
            current_price=Decimal("110.00"),
            investment_value=Decimal("1000.00"),
            current_value=Decimal("1100.00"),
            unrealized_pnl=Decimal("100.00"),
            last_synced_at=now,
        )
        Holding.objects.create(
            user=self.user_a,
            user_broker_account=acct_b,
            instrument=self.ce_sell,
            quantity=20,
            average_price=Decimal("200.00"),
            current_price=Decimal("210.00"),
            investment_value=Decimal("4000.00"),
            current_value=Decimal("4200.00"),
            unrealized_pnl=Decimal("200.00"),
            last_synced_at=now,
        )
        Holding.objects.create(
            user=self.user_a,
            user_broker_account=legacy_acct,
            instrument=self.ce_buy,
            quantity=5,
            average_price=Decimal("500.00"),
            current_price=Decimal("520.00"),
            investment_value=Decimal("2500.00"),
            current_value=Decimal("2600.00"),
            unrealized_pnl=Decimal("100.00"),
            last_synced_at=now,
        )
        Position.objects.create(
            user=self.user_a,
            user_broker_account=acct_a,
            instrument=self.ce_buy,
            product_type="NRML",
            net_quantity=25,
            realized_pnl=Decimal("50.00"),
            unrealized_pnl=Decimal("25.00"),
            last_synced_at=now,
        )
        Position.objects.create(
            user=self.user_a,
            user_broker_account=acct_b,
            instrument=self.ce_sell,
            product_type="NRML",
            net_quantity=-50,
            realized_pnl=Decimal("300.00"),
            unrealized_pnl=Decimal("100.00"),
            last_synced_at=now,
        )

        # Execute Org A and Org B recommendations under their respective tenants
        with self.captureOnCommitCallbacks(execute=True):
            exec_a = self.client.post(
                reverse("recommendations:recommendation-execute", args=[rec_a.id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": acct_a.id,
                    "lots": 1,
                    "idempotency_key": "tenant-alpha-exe",
                },
                format="json",
                HTTP_X_ORGANIZATION_ID=str(org_a.id),
            )
            self.assertEqual(exec_a.status_code, status.HTTP_201_CREATED)

            exec_b = self.client.post(
                reverse("recommendations:recommendation-execute", args=[rec_b.id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": acct_b.id,
                    "lots": 1,
                    "idempotency_key": "tenant-beta-exe",
                },
                format="json",
                HTTP_X_ORGANIZATION_ID=str(org_b.id),
            )
            self.assertEqual(exec_b.status_code, status.HTTP_201_CREATED)

        # 1. Org A cannot read Org B or legacy portfolio holdings/positions/summary/pnl/analytics
        holdings_a = self.client.get(
            reverse("portfolio:portfolio-holdings"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(holdings_a.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [h["user_broker_account"] for h in holdings_a.data["data"]],
            [acct_a.id],
        )

        positions_a = self.client.get(
            reverse("portfolio:portfolio-positions"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(
            [p["user_broker_account"] for p in positions_a.data["data"]],
            [acct_a.id],
        )

        summary_a = self.client.get(
            reverse("portfolio:portfolio-summary"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(summary_a.status_code, status.HTTP_200_OK)
        self.assertEqual(summary_a.data["data"]["connected_broker_count"], 1)
        self.assertEqual(summary_a.data["data"]["holdings_count"], 1)
        self.assertEqual(summary_a.data["data"]["positions_count"], 1)
        self.assertEqual(summary_a.data["data"]["invested_value"], "1000.00")

        analytics_a = self.client.get(
            reverse("analytics:analytics-overview"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(analytics_a.data["data"]["invested_value"], "1000.00")

        pnl_a = self.client.get(
            reverse("portfolio:portfolio-pnl"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(
            [s["trade_execution"] for s in pnl_a.data["data"]["strategies"]],
            [exec_a.data["data"]["id"]],
        )

        # Explicit Org A account list and portfolio sync exclude Org B and legacy unscoped accounts
        accts_a = self.client.get(
            reverse("brokers:account-list"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual([a["id"] for a in accts_a.data["data"]], [acct_a.id])

        sync_a = self.client.post(
            reverse("portfolio:portfolio-sync"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(sync_a.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["account_id"] for item in sync_a.data["data"]["synced_accounts"]],
            [acct_a.id],
        )

        # Syncing explicit Org B account_id from Org A fails
        cross_sync = self.client.post(
            reverse("portfolio:portfolio-sync"),
            {"user_broker_account_id": acct_b.id},
            format="json",
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(cross_sync.status_code, status.HTTP_404_NOT_FOUND)

        # 2. Org A cannot operate on Org B or legacy broker accounts via execution/orders APIs
        for forbidden_acct in (acct_b.id, legacy_acct.id):
            blocked_exec = self.client.post(
                reverse("recommendations:recommendation-execute", args=[rec_a.id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": forbidden_acct,
                    "lots": 1,
                },
                format="json",
                HTTP_X_ORGANIZATION_ID=str(org_a.id),
            )
            self.assertEqual(blocked_exec.status_code, status.HTTP_404_NOT_FOUND)

        exec_list_a = self.client.get(
            reverse("executions:execution-list"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        exec_ids_a = [item["id"] for item in exec_list_a.data["results"]]
        self.assertEqual(exec_ids_a, [exec_a.data["data"]["id"]])

        cross_exec_detail = self.client.get(
            reverse("executions:execution-detail", args=[exec_b.data["data"]["id"]]),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(cross_exec_detail.status_code, status.HTTP_404_NOT_FOUND)

        cross_exec_reconcile = self.client.post(
            reverse("executions:execution-reconcile", args=[exec_b.data["data"]["id"]]),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(cross_exec_reconcile.status_code, status.HTTP_404_NOT_FOUND)

        report_a = self.client.get(
            reverse("reports:performance-report"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(report_a.status_code, status.HTTP_200_OK)
        self.assertEqual(report_a.data["data"]["live_broker_verified"]["executions_count"], 1)

        order_list_a = self.client.get(
            reverse("orders:order-list"),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        order_ids_a = [o["id"] for o in order_list_a.data["results"]]
        order_b = BrokerOrder.objects.get(user_broker_account=acct_b)
        self.assertNotIn(order_b.id, order_ids_a)

        cross_order_cancel = self.client.post(
            reverse("orders:order-cancel", args=[order_b.id]),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(cross_order_cancel.status_code, status.HTTP_404_NOT_FOUND)

        # Manual and broker-assisted order creation using legacy or foreign account under explicit Org A must fail
        for mode in ("ASSISTED", "MANUAL"):
            for forbidden_acct in (acct_b.id, legacy_acct.id):
                res = self.client.post(
                    reverse("recommendations:recommendation-execute", args=[rec_a.id]),
                    {
                        "execution_mode": mode,
                        "user_broker_account_id": forbidden_acct,
                        "lots": 1,
                    },
                    format="json",
                    HTTP_X_ORGANIZATION_ID=str(org_a.id),
                )
                self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

        # 2b. Fail-closed behavior for multi-organization user omitting org context
        for url in (
            reverse("brokers:broker-list"),
            reverse("brokers:account-list"),
            reverse("portfolio:portfolio-summary"),
            reverse("portfolio:portfolio-holdings"),
            reverse("portfolio:portfolio-positions"),
            reverse("portfolio:portfolio-pnl"),
            reverse("analytics:analytics-overview"),
            reverse("reports:performance-report"),
            reverse("executions:execution-list"),
            reverse("orders:order-list"),
        ):
            missing_res = self.client.get(url)
            self.assertEqual(missing_res.status_code, status.HTTP_400_BAD_REQUEST, url)
            self.assertEqual(
                missing_res.data["error"]["code"],
                "ORGANIZATION_CONTEXT_REQUIRED",
                url,
            )

        for url, payload in (
            (reverse("brokers:broker-connect"), {"broker_code": "MOCK"}),
            (reverse("portfolio:portfolio-sync"), {}),
            (
                reverse("recommendations:recommendation-execute", args=[rec_a.id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": acct_a.id,
                    "lots": 1,
                },
            ),
        ):
            missing_post = self.client.post(url, payload, format="json")
            self.assertEqual(missing_post.status_code, status.HTTP_400_BAD_REQUEST, url)
            self.assertEqual(
                missing_post.data["error"]["code"],
                "ORGANIZATION_CONTEXT_REQUIRED",
                url,
            )

        # A legacy multi-membership identity must choose a tenant even for
        # recommendations; public standalone browsing remains allowed separately.
        for url in (reverse("marketdata:indices"), reverse("recommendations:recommendation-list"),
                    reverse("recommendations:recommendation-detail", args=[rec_a.id])):
            missing_scope = self.client.get(url)
            self.assertEqual(missing_scope.status_code, status.HTTP_400_BAD_REQUEST, url)
            self.assertEqual(missing_scope.data["error"]["code"], "ORGANIZATION_CONTEXT_REQUIRED", url)
        for org, rec, foreign in ((org_a, rec_a, rec_b), (org_b, rec_b, rec_a)):
            headers = {"HTTP_X_ORGANIZATION_ID": str(org.id)}
            scoped_feed = self.client.get(reverse("recommendations:recommendation-list"), **headers)
            self.assertEqual(scoped_feed.status_code, status.HTTP_200_OK)
            self.assertEqual([item["id"] for item in scoped_feed.data["results"]], [rec.id])
            self.assertEqual(self.client.get(reverse("recommendations:recommendation-detail", args=[rec.id]), **headers).status_code,
                             status.HTTP_200_OK)
            self.assertEqual(self.client.get(reverse("recommendations:recommendation-detail", args=[foreign.id]), **headers).status_code,
                             status.HTTP_404_NOT_FOUND)

        # 2c. Invalid, non-existent, inactive, and unauthorized organization headers fail cleanly
        bad_id_res = self.client.get(
            reverse("portfolio:portfolio-summary"),
            HTTP_X_ORGANIZATION_ID="abc",
        )
        self.assertEqual(bad_id_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(bad_id_res.data["error"]["code"], "INVALID_ORGANIZATION_ID")

        missing_org_res = self.client.get(
            reverse("portfolio:portfolio-summary"),
            HTTP_X_ORGANIZATION_ID="999999",
        )
        self.assertEqual(missing_org_res.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(missing_org_res.data["error"]["code"], "ORGANIZATION_NOT_FOUND")

        org_c = Organization.objects.create(
            name="Unauthorized Gamma", slug="unauth-gamma", code="GAMMA"
        )
        unauth_res = self.client.post(
            reverse("recommendations:recommendation-execute", args=[rec_a.id]),
            {
                "execution_mode": "ASSISTED",
                "user_broker_account_id": acct_a.id,
                "lots": 1,
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(org_c.id),
        )
        self.assertEqual(unauth_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(unauth_res.data["error"]["code"], "ORGANIZATION_ACCESS_DENIED")

        org_inactive = Organization.objects.create(
            name="Inactive Delta",
            slug="inactive-delta",
            code="DELTA",
            is_active=False,
        )
        OrganizationMembership.objects.create(
            organization=org_inactive,
            user=self.user_a,
            role=org_member_role,
            is_active=True,
        )
        inactive_res = self.client.get(
            reverse("portfolio:portfolio-summary"),
            HTTP_X_ORGANIZATION_ID=str(org_inactive.id),
        )
        self.assertEqual(inactive_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(inactive_res.data["error"]["code"], "ORGANIZATION_INACTIVE")

        # 3. Legacy unscoped accounts & automatic resolution when single-org user omits header
        OrganizationMembership.objects.filter(
            user=self.user_a, organization__in=[org_b, org_inactive]
        ).delete()
        implicit_accts = self.client.get(reverse("brokers:account-list"))
        self.assertEqual(implicit_accts.status_code, status.HTTP_200_OK)
        self.assertCountEqual(
            [a["id"] for a in implicit_accts.data["data"]],
            [acct_a.id, legacy_acct.id],
        )
        implicit_holdings = self.client.get(reverse("portfolio:portfolio-holdings"))
        self.assertEqual(implicit_holdings.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {h["user_broker_account"] for h in implicit_holdings.data["data"]},
            {acct_a.id, legacy_acct.id},
        )
        # Single-org implicit execution resolves rec_a & acct_a automatically
        with self.captureOnCommitCallbacks(execute=True):
            single_exec = self.client.post(
                reverse("recommendations:recommendation-execute", args=[rec_a.id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": acct_a.id,
                    "lots": 1,
                    "idempotency_key": "single-org-implicit-exe",
                },
                format="json",
            )
        self.assertEqual(single_exec.status_code, status.HTTP_201_CREATED)

        # 4. Standalone user (0 active memberships) keeps standalone MOCK flow & cannot access revoked org accounts
        OrganizationMembership.objects.filter(user=self.user_a).delete()
        standalone_accts = self.client.get(reverse("brokers:account-list"))
        self.assertEqual(standalone_accts.status_code, status.HTTP_200_OK)
        self.assertEqual([a["id"] for a in standalone_accts.data["data"]], [legacy_acct.id])
        standalone_orders = self.client.get(reverse("orders:order-list"))
        self.assertEqual(standalone_orders.status_code, status.HTTP_200_OK)
        self.assertEqual(standalone_orders.data["results"], [])

        global_rec = Recommendation.objects.create(
            recommendation_code="REC-GLOBAL-001",
            title="Standalone Nifty Call",
            strategy_type="BULLISH",
            category="OPTIONS",
            underlying_symbol="NIFTY",
            exchange=self.nfo,
            organization=None,
            created_by=self.analyst,
            status=Recommendation.Status.PUBLISHED,
        )
        global_rec.legs.create(
            leg_number=1,
            instrument=self.ce_buy,
            transaction_type="BUY",
            recommended_quantity=1,
        )
        with self.captureOnCommitCallbacks(execute=True):
            standalone_exec = self.client.post(
                reverse("recommendations:recommendation-execute", args=[global_rec.id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": legacy_acct.id,
                    "lots": 1,
                    "idempotency_key": "standalone-exe-1",
                },
                format="json",
            )
        self.assertEqual(standalone_exec.status_code, status.HTTP_201_CREATED)
        # Standalone user cannot use revoked Org A account
        revoked_exec = self.client.post(
            reverse("recommendations:recommendation-execute", args=[global_rec.id]),
            {
                "execution_mode": "ASSISTED",
                "user_broker_account_id": acct_a.id,
                "lots": 1,
            },
            format="json",
        )
        self.assertEqual(revoked_exec.status_code, status.HTTP_404_NOT_FOUND)

    def test_equity_recommendation_ignores_lots_and_normalizes_units(self):
        eq_inst = Instrument.objects.create(
            exchange=self.nse,
            instrument_token="NSE-ICICIBANK",
            trading_symbol="ICICIBANK",
            underlying_symbol="ICICIBANK",
            instrument_type=Instrument.InstrumentType.EQ,
            segment="NSE-EQ",
            lot_size=25,  # deliberate non-1 metadata to verify equity never multiplies by lot_size
            tick_size=Decimal("0.0500"),
        )
        rec = Recommendation.objects.create(
            recommendation_code="REC-EQ-NOLOTS",
            title="ICICIBANK Equity Pick",
            strategy_type="BULLISH",
            category=Recommendation.Category.EQUITY,
            underlying_symbol="ICICIBANK",
            exchange=self.nse,
            created_by=self.analyst,
            status=Recommendation.Status.PUBLISHED,
        )
        # Simulate a legacy row stored with LOTS to ensure serializer + execution stay share-only.
        rec.legs.create(
            leg_number=1,
            instrument=eq_inst,
            transaction_type="BUY",
            product_type="NRML",
            quantity_type="LOTS",
            recommended_quantity=12,
        )

        acct = self._connect_mock_broker(self.user_a)
        detail_res = self.client.get(reverse("recommendations:recommendation-detail", args=[rec.id]))
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        leg_payload = detail_res.data["data"]["legs"][0]
        self.assertEqual(leg_payload["quantity_type"], "UNITS")
        self.assertEqual(leg_payload["lot_size"], 1)
        self.assertEqual(leg_payload["recommended_quantity"], 12)

        with self.captureOnCommitCallbacks(execute=True):
            exec_res = self.client.post(
                reverse("recommendations:recommendation-execute", args=[rec.id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": acct.id,
                    "lots": 1,
                    "idempotency_key": "eq-nolots-12",
                },
                format="json",
            )
        self.assertEqual(exec_res.status_code, status.HTTP_201_CREATED)
        execution = TradeExecution.objects.get(id=exec_res.data["data"]["id"])
        exec_leg = execution.legs.get()
        self.assertEqual(exec_leg.requested_quantity, 12)
