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
        self.assertEqual(idx_res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(idx_res.data["data"]), 3)
