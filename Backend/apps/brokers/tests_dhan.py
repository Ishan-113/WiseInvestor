"""Comprehensive mocked tests for DhanHQ v2 direct credentials & read-only portfolio sync."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone as django_timezone
import requests
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.brokers.models import (
    Broker,
    BrokerAuthSession,
    BrokerConnectionEvent,
    UserBrokerAccount,
)
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from apps.executions.models import TradeExecution, TradeExecutionLeg
from apps.executions.services import process_assisted_execution_orders, reconcile_execution
from apps.instruments.models import Exchange, Instrument
from apps.orders.models import BrokerOrder
from apps.organizations.models import Organization, OrganizationMembership
from apps.portfolio.models import Holding, Position
from apps.recommendations.models import Recommendation, RecommendationLeg
from common.exceptions import BrokerIntegrationError
from common.middleware import SensitiveDataLogFilter
from integrations.brokers.base import OrderRequest
from integrations.brokers.dhan import (
    IST,
    DhanBrokerAdapter,
    parse_dhan_token_validity,
)
from integrations.brokers.dhan_client import DhanApiClient
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerOperationNotSupportedError,
    BrokerRateLimitError,
    BrokerSessionExpiredError,
)
from integrations.brokers.factory import BrokerAdapterFactory


def _mock_response(
    status_code: int = 200,
    json_data: dict | list | None = None,
    *,
    text: str | None = None,
    json_error: bool = False,
):
    resp = MagicMock()
    resp.status_code = status_code
    if text is not None:
        resp.text = text
    elif json_data is None and status_code == 204:
        resp.text = ""
    else:
        resp.text = "{}"
    if json_error:
        resp.json.side_effect = ValueError("Invalid JSON")
    else:
        resp.json.return_value = json_data
    return resp


def _future_dhan_validity_str(*, days: int = 1) -> str:
    future_ist = datetime.now(timezone.utc).astimezone(IST) + timedelta(days=days)
    return future_ist.strftime("%d/%m/%Y %H:%M")


def _past_dhan_validity_str() -> str:
    past_ist = datetime.now(timezone.utc).astimezone(IST) - timedelta(hours=2)
    return past_ist.strftime("%d/%m/%Y %H:%M")


DHAN_TEST_SETTINGS = dict(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    BROKER_DEFAULT_MAX_ACCOUNTS=5,
    DHAN_API_BASE_URL="https://api.dhan.co",
    DHAN_LOGIN_URL="https://auth.dhan.co",
    DHAN_TIMEOUT_SECONDS=5.0,
    DHAN_RATE_LIMIT_RPS=10,
)


@override_settings(**DHAN_TEST_SETTINGS)
class DhanBrokerTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="dhan-user@wiseinvestor.in",
            password="StrongPassword!123",
            first_name="Dhan",
            last_name="Investor",
            is_verified=True,
            is_active=True,
        )
        assign_role(self.user, Role.RoleName.USER)
        self.client.force_authenticate(user=self.user)
        self.dhan_broker = Broker.objects.get(
            broker_code="DHAN", organization__isnull=True
        )

    def _connect_dhan(
        self,
        *,
        client_id: str = "1000000001",
        returned_client_id: str | None = None,
        access_token: str = "eyJhbGciOiJIUzI1NiJ9.dhan-test-jwt-secret",
        account_alias: str = "Dhan Primary",
        account_id: int | None = None,
        token_validity: str | None = None,
        active_segment: str = "Equity, Derivative, Currency, Commodity",
        headers: dict | None = None,
    ) -> tuple[dict, MagicMock]:
        headers = headers or {}
        resolved_client = returned_client_id or client_id
        validity = token_validity or _future_dhan_validity_str()
        profile_payload = {
            "dhanClientId": resolved_client,
            "tokenValidity": validity,
            "activeSegment": active_segment,
            "ddpi": "Active",
            "mtf": "Active",
            "dataPlan": "Active",
            "dataValidity": validity,
        }
        payload = {
            "broker_code": "DHAN",
            "broker_client_id": client_id,
            "access_token": access_token,
            "account_alias": account_alias,
        }
        if account_id is not None:
            payload["account_id"] = account_id

        with patch(
            "requests.Session.request",
            return_value=_mock_response(200, profile_payload),
        ) as mock_req:
            res = self.client.post(
                reverse("brokers:broker-credentials-connect"),
                payload,
                format="json",
                **headers,
            )
        return res, mock_req

    @override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev")
    def test_personal_consent_connects_same_account_and_rejects_replay(self):
        credentials = {
            "broker_client_id": "1000000001",
            "api_key": "app-key-test",
            "api_secret": "app-secret-test",
            "account_alias": "Dhan pilot",
        }
        profile = {
            "dhanClientId": "1000000001",
            "tokenValidity": _future_dhan_validity_str(),
            "activeSegment": "Equity",
        }
        with patch("requests.Session.request", side_effect=[
            _mock_response(200, {"status": "success", "consentAppId": "consent-test"}),
            _mock_response(200, {
                "dhanClientId": "1000000001",
                "accessToken": "issued-dhan-token",
                "expiryTime": (datetime.now(IST) + timedelta(hours=1)).isoformat(),
            }),
            _mock_response(200, profile),
        ]) as request:
            start = self.client.post("/api/v1/brokers/dhan/consent/start/", credentials,
                                     format="json", HTTP_HOST="localhost")
            self.assertEqual(start.status_code, 200)
            data = start.data["data"]
            self.assertEqual(data["login_url"],
                             "https://auth.dhan.co/login/consentApp-login?consentAppId=consent-test")
            payload = dict(credentials, attempt_id=data["attempt_id"], token_id="return-token-id")
            wrong = self.client.post("/api/v1/brokers/dhan/consent/finish/",
                                     dict(payload, api_key="other-app"), format="json",
                                     HTTP_HOST="localhost")
            self.assertEqual(wrong.status_code, 400)
            result = self.client.post("/api/v1/brokers/dhan/consent/finish/", payload,
                                      format="json", HTTP_HOST="localhost")
            self.assertEqual(result.status_code, 200)
            self.assertNotIn("issued-dhan-token", result.content.decode())
            self.assertNotIn("app-secret-test", result.content.decode())
            replay = self.client.post("/api/v1/brokers/dhan/consent/finish/", payload,
                                      format="json", HTTP_HOST="localhost")
            self.assertEqual(replay.status_code, 400)
            self.assertEqual(request.call_count, 3)
            self.assertEqual(UserBrokerAccount.objects.filter(user=self.user, broker=self.dhan_broker).count(), 1)

    def test_dhan_catalog_metadata_and_factory_registration(self):
        self.assertTrue(BrokerAdapterFactory.is_registered("DHAN"))
        self.assertTrue(DhanBrokerAdapter.is_configured())
        caps = DhanBrokerAdapter.get_capabilities()
        self.assertTrue(caps.authentication)
        self.assertTrue(caps.profile)
        self.assertTrue(caps.funds)
        self.assertTrue(caps.holdings)
        self.assertTrue(caps.positions)
        self.assertTrue(caps.orders)
        self.assertTrue(caps.quotes)
        self.assertFalse(caps.websocket)

        res = self.client.get(reverse("brokers:broker-list"))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        dhan = next(
            item for item in res.data["data"] if item["broker_code"] == "DHAN"
        )
        self.assertEqual(dhan["connection_mode"], "CREDENTIALS")
        self.assertTrue(dhan["is_active"])
        self.assertTrue(dhan["adapter_ready"])
        self.assertTrue(dhan["is_configured"])
        self.assertTrue(dhan["is_available_for_connection"])
        self.assertTrue(dhan["supports_orders"])
        self.assertTrue(dhan["supports_funds"])
        self.assertTrue(dhan["supports_holdings"])
        self.assertTrue(dhan["supports_positions"])
        field_keys = [f["key"] for f in dhan["setup_fields"]]
        self.assertEqual(
            field_keys, ["account_alias", "broker_client_id", "access_token"]
        )
        token_field = next(
            f for f in dhan["setup_fields"] if f["key"] == "access_token"
        )
        self.assertTrue(token_field["is_sensitive"])
        self.assertTrue(token_field["required"])

    def test_connect_with_credentials_verifies_profile_encrypts_token_and_redacts_logs(self):
        secret_token = "eyJhbGciOiJIUzI1NiJ9.super-secret-dhan-jwt-token"
        log_records: list[str] = []

        class _CaptureHandler(logging.Handler):
            def emit(self, record):
                log_records.append(self.format(record))

        handler = _CaptureHandler()
        handler.addFilter(SensitiveDataLogFilter())
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        try:
            res, mock_req = self._connect_dhan(
                client_id="1000001234",
                access_token=secret_token,
                account_alias="Dhan Equity",
            )
        finally:
            root_logger.removeHandler(handler)

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        data = res.data["data"]
        self.assertEqual(data["status"], "CONNECTED")
        self.assertEqual(data["broker"]["broker_code"], "DHAN")
        self.assertEqual(data["broker_client_id"], "1000001234")
        self.assertEqual(data["account_alias"], "Dhan Equity")
        self.assertTrue(data["is_primary"])
        self.assertTrue(data["is_usable"])
        self.assertFalse(data["capabilities"]["orders"])
        self.assertNotIn("access_token_encrypted", data)
        self.assertNotIn("access_token", data)
        self.assertNotIn(secret_token, str(res.data))
        self.assertEqual(data["profile"]["user_id"], "1000001234")
        self.assertIn("NSE", data["profile"]["exchanges"])
        self.assertIn("NFO", data["profile"]["exchanges"])
        self.assertIn("MCX", data["profile"]["exchanges"])

        mock_req.assert_called_once()
        req_kwargs = mock_req.call_args.kwargs
        self.assertEqual(req_kwargs["method"], "GET")
        self.assertEqual(req_kwargs["url"], "https://api.dhan.co/v2/profile")
        self.assertEqual(req_kwargs["headers"]["access-token"], secret_token)
        self.assertEqual(req_kwargs["headers"]["client-id"], "1000001234")

        account = UserBrokerAccount.objects.get(id=data["id"])
        self.assertEqual(account.get_access_token(), secret_token)
        self.assertNotIn(secret_token, account.access_token_encrypted)
        self.assertEqual(
            BrokerAuthSession.objects.filter(
                user_broker_account=account,
                authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
            ).count(),
            1,
        )
        event_types = set(
            BrokerConnectionEvent.objects.filter(
                user_broker_account=account
            ).values_list("event_type", flat=True)
        )
        self.assertEqual(
            event_types,
            {
                BrokerConnectionEvent.EventType.CALLBACK_SUCCEEDED,
                BrokerConnectionEvent.EventType.ACCOUNT_CONNECTED,
            },
        )
        self.assertTrue(
            BrokerConnectionEvent.objects.filter(
                user=self.user,
                event_type=BrokerConnectionEvent.EventType.CONNECTION_INITIATED,
            ).exists()
        )
        for event in BrokerConnectionEvent.objects.filter(user_broker_account=account):
            self.assertNotIn(secret_token, str(event.detail))
        for entry in log_records:
            self.assertNotIn(secret_token, entry)

    def test_connect_rejects_invalid_inputs_mode_mismatch_expired_token_and_identity_mismatch(self):
        # 1. OAuth connect/ endpoints must reject CREDENTIALS broker
        oauth_res = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "DHAN"},
            format="json",
        )
        self.assertEqual(oauth_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(oauth_res.data["error"]["code"], "INVALID_CONNECTION_MODE")

        # 2. credentials/connect rejects OAuth broker (ZERODHA)
        cred_on_zerodha = self.client.post(
            reverse("brokers:broker-credentials-connect"),
            {
                "broker_code": "ZERODHA",
                "broker_client_id": "ZD100",
                "access_token": "valid_looking_token",
            },
            format="json",
        )
        self.assertEqual(cred_on_zerodha.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            cred_on_zerodha.data["error"]["code"], "INVALID_CONNECTION_MODE"
        )

        # 3. Placeholder / whitespace tokens rejected by serializer
        bad_token = self.client.post(
            reverse("brokers:broker-credentials-connect"),
            {
                "broker_code": "DHAN",
                "broker_client_id": "1000000001",
                "access_token": "replace-with-dhan-token",
            },
            format="json",
        )
        self.assertEqual(bad_token.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Expired tokenValidity rejected
        expired_res, _ = self._connect_dhan(
            client_id="1000000001",
            token_validity=_past_dhan_validity_str(),
        )
        self.assertEqual(expired_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            expired_res.data["error"]["code"], "BROKER_AUTHENTICATION_FAILED"
        )

        # 5. Token belonging to a different dhanClientId rejected
        mismatch_res, _ = self._connect_dhan(
            client_id="1000000001",
            returned_client_id="9999999999",
        )
        self.assertEqual(mismatch_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(mismatch_res.data["error"]["code"], "BROKER_IDENTITY_MISMATCH")

        # 6. Dhan API 401/error during verification returns clean 400 without leaking token
        secret = "secret-bad-token-xyz"
        with patch(
            "requests.Session.request",
            return_value=_mock_response(
                401,
                {
                    "errorType": "Invalid_Authentication",
                    "errorCode": "DH-901",
                    "errorMessage": f"Token {secret} is invalid",
                },
            ),
        ):
            rejected = self.client.post(
                reverse("brokers:broker-credentials-connect"),
                {
                    "broker_code": "DHAN",
                    "broker_client_id": "1000000001",
                    "access_token": secret,
                },
                format="json",
            )
        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            rejected.data["error"]["code"], "BROKER_AUTHENTICATION_FAILED"
        )
        self.assertNotIn(secret, str(rejected.data))

    def test_reconnect_existing_expired_or_disconnected_dhan_account(self):
        connect_res, _ = self._connect_dhan(
            client_id="1000002222",
            access_token="dhan-token-v1",
            account_alias="Dhan Desk",
        )
        self.assertEqual(connect_res.status_code, status.HTTP_200_OK)
        account_id = connect_res.data["data"]["id"]

        # Reconnect endpoint for OAuth must reject CREDENTIALS accounts cleanly
        oauth_reconnect = self.client.post(
            reverse("brokers:account-reconnect", args=[account_id])
        )
        self.assertEqual(oauth_reconnect.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            oauth_reconnect.data["error"]["code"], "INVALID_CONNECTION_MODE"
        )

        # Simulate expiry and reconnect with same client ID & fresh token
        account = UserBrokerAccount.objects.get(id=account_id)
        account.mark_reconnect_required(reason="Token expired", code="TOKEN_EXPIRED")
        account.save()

        # Mismatched client ID on reconnect target fails cleanly
        wrong_id_res, _ = self._connect_dhan(
            account_id=account_id,
            client_id="1000009999",
            returned_client_id="1000009999",
            access_token="dhan-token-other",
        )
        self.assertEqual(wrong_id_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            wrong_id_res.data["error"]["code"], "BROKER_IDENTITY_MISMATCH"
        )

        reconnect_res, _ = self._connect_dhan(
            account_id=account_id,
            client_id="1000002222",
            access_token="dhan-token-v2",
            account_alias="Dhan Desk Updated",
        )
        self.assertEqual(reconnect_res.status_code, status.HTTP_200_OK, reconnect_res.data)
        self.assertEqual(reconnect_res.data["data"]["id"], account_id)
        self.assertEqual(reconnect_res.data["data"]["status"], "CONNECTED")
        self.assertEqual(
            reconnect_res.data["data"]["account_alias"], "Dhan Desk Updated"
        )
        self.assertIn("reconnected", reconnect_res.data["message"].lower())

        account.refresh_from_db()
        self.assertEqual(account.get_access_token(), "dhan-token-v2")
        self.assertTrue(
            BrokerConnectionEvent.objects.filter(
                user_broker_account=account,
                event_type=BrokerConnectionEvent.EventType.ACCOUNT_RECONNECTED,
            ).exists()
        )

    def test_direct_reconnect_cannot_undo_concurrent_explicit_disconnect(self):
        first, _ = self._connect_dhan(client_id="1000005555")
        self.assertEqual(first.status_code, 200)
        account_id = first.data["data"]["id"]

        def request(*args, **kwargs):
            if kwargs.get("method") == "DELETE":
                return _mock_response(200, {})
            disconnect = self.client.delete(reverse("brokers:account-detail", args=[account_id]))
            self.assertEqual(disconnect.status_code, 200)
            return _mock_response(200, {
                "dhanClientId": "1000005555", "tokenValidity": _future_dhan_validity_str(),
                "activeSegment": "Equity", "ddpi": "Active", "mtf": "Active",
                "dataPlan": "Active", "dataValidity": _future_dhan_validity_str(),
            })

        with patch("requests.Session.request", side_effect=request):
            stale = self.client.post(reverse("brokers:broker-credentials-connect"), {
                "broker_code": "DHAN", "broker_client_id": "1000005555",
                "access_token": "stale-test-token", "account_alias": "Dhan Test",
                "account_id": account_id,
            }, format="json")
        self.assertEqual(stale.status_code, 400)
        self.assertEqual(stale.data["error"]["code"], "BROKER_CREDENTIALS_CHANGED")
        account = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(account.status, UserBrokerAccount.Status.DISCONNECTED)
        self.assertFalse(account.access_token_encrypted)

        fresh, _ = self._connect_dhan(account_id=account_id, client_id="1000005555", access_token="fresh-test-token")
        self.assertEqual(fresh.status_code, 200)
        account.refresh_from_db()
        self.assertEqual(account.status, UserBrokerAccount.Status.CONNECTED)
        self.assertEqual(account.get_access_token(), "fresh-test-token")

    def test_delayed_direct_verification_cannot_replace_newer_connection_generation(self):
        first, _ = self._connect_dhan(client_id="1000005555")
        self.assertEqual(first.status_code, 200)
        account_id = first.data["data"]["id"]

        def response(*args, **kwargs):
            fresh, _ = self._connect_dhan(client_id="1000005555", account_id=account_id,
                                          access_token="fresh-fixture-token")
            self.assertEqual(fresh.status_code, 200)
            return _mock_response(200, {
                "dhanClientId": "1000005555", "tokenValidity": _future_dhan_validity_str(),
                "activeSegment": "Equity", "ddpi": "Active", "mtf": "Active",
                "dataPlan": "Active", "dataValidity": _future_dhan_validity_str(),
            })

        with patch("requests.Session.request", side_effect=response):
            stale = self.client.post(reverse("brokers:broker-credentials-connect"), {
                "broker_code": "DHAN", "broker_client_id": "1000005555",
                "access_token": "stale-fixture-token", "account_id": account_id,
            }, format="json")
        self.assertEqual(stale.status_code, 400)
        self.assertEqual(stale.data["error"]["code"], "BROKER_CREDENTIALS_CHANGED")
        current = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(current.get_access_token(), "fresh-fixture-token")
        self.assertEqual(current.status, UserBrokerAccount.Status.CONNECTED)

    def test_sync_and_funds_normalize_dhan_payloads_and_handle_expiry(self):
        connect_res, _ = self._connect_dhan(
            client_id="1000003333",
            access_token="dhan-sync-token",
            account_alias="Dhan Portfolio",
        )
        account_id = connect_res.data["data"]["id"]
        validity = _future_dhan_validity_str()

        def _dhan_router(method, url, **kwargs):
            if url.endswith("/v2/profile"):
                return _mock_response(
                    200,
                    {
                        "dhanClientId": "1000003333",
                        "tokenValidity": validity,
                        "activeSegment": "Equity, Derivative",
                    },
                )
            if url.endswith("/v2/fundlimit"):
                return _mock_response(
                    200,
                    {
                        "dhanClientId": "1000003333",
                        "availabelBalance": 125000.50,
                        "sodLimit": 150000.00,
                        "collateralAmount": 20000.00,
                        "receiveableAmount": 500.00,
                        "utilizedAmount": 25000.00,
                        "blockedPayoutAmount": 0.0,
                        "withdrawableBalance": 124500.50,
                    },
                )
            if url.endswith("/v2/holdings"):
                return _mock_response(
                    200,
                    [
                        {
                            "exchange": "NSE",
                            "tradingSymbol": "TCS",
                            "securityId": "11536",
                            "isin": "INE467B01029",
                            "totalQty": 10,
                            "dpQty": 8,
                            "t1Qty": 2,
                            "availableQty": 8,
                            "collateralQty": 0,
                            "avgCostPrice": 3500.0,
                            "lastTradedPrice": 3800.0,
                        }
                    ],
                )
            if url.endswith("/v2/positions"):
                return _mock_response(
                    200,
                    [
                        {
                            "dhanClientId": "1000003333",
                            "tradingSymbol": "NIFTY26DEC24500CE",
                            "securityId": "54321",
                            "exchangeSegment": "NSE_FNO",
                            "productType": "MARGIN",
                            "netQty": 75,
                            "buyQty": 75,
                            "sellQty": 0,
                            "buyAvg": 120.0,
                            "sellAvg": 0.0,
                            "dayBuyQty": 75,
                            "daySellQty": 0,
                            "dayBuyValue": 9000.0,
                            "daySellValue": 0.0,
                            "carryForwardBuyQty": 0,
                            "carryForwardSellQty": 0,
                            "costPrice": 120.0,
                            "lastTradedPrice": 140.0,
                            "realizedProfit": 0.0,
                            "unrealizedProfit": 1500.0,
                            "multiplier": 1,
                        }
                    ],
                )
            raise AssertionError(f"Unexpected URL: {method} {url}")

        with patch("requests.Session.request", side_effect=_dhan_router):
            funds_res = self.client.get(
                reverse("brokers:account-funds", args=[account_id])
            )
            sync_res = self.client.post(
                reverse("brokers:account-sync", args=[account_id])
            )

        self.assertEqual(funds_res.status_code, status.HTTP_200_OK, funds_res.data)
        self.assertEqual(funds_res.data["data"]["available_cash"], "125000.50")
        self.assertEqual(funds_res.data["data"]["utilized_margin"], "25000.00")
        self.assertEqual(funds_res.data["data"]["total_balance"], "150000.00")
        self.assertEqual(funds_res.data["data"]["collateral"], "20000.00")

        self.assertEqual(sync_res.status_code, status.HTTP_200_OK, sync_res.data)
        sync_data = sync_res.data["data"]
        self.assertEqual(sync_data["broker_code"], "DHAN")
        self.assertFalse(sync_data["read_only"])
        self.assertEqual(sync_data["holdings_count"], 1)
        self.assertEqual(sync_data["net_positions_count"], 1)
        self.assertEqual(sync_data["day_positions_count"], 1)

        account = UserBrokerAccount.objects.get(id=account_id)
        holding = Holding.objects.select_related("instrument").get(
            user_broker_account=account
        )
        self.assertEqual(holding.instrument.trading_symbol, "TCS")
        self.assertEqual(holding.quantity, 10)
        self.assertEqual(holding.unrealized_pnl, Decimal("3000.00"))

        net_pos = Position.objects.select_related("instrument__exchange").get(
            user_broker_account=account
        )
        self.assertEqual(net_pos.instrument.exchange.exchange_code, "NFO")
        self.assertEqual(net_pos.product_type, "NRML")
        self.assertEqual(net_pos.net_quantity, 75)
        self.assertEqual(net_pos.unrealized_pnl, Decimal("1500.00"))

        # Subsequent 401 from Dhan marks account RECONNECT_REQUIRED
        with patch(
            "requests.Session.request",
            return_value=_mock_response(
                401,
                {
                    "errorType": "Invalid_Authentication",
                    "errorCode": "DH-901",
                    "errorMessage": "Access token expired",
                },
            ),
        ):
            expired_sync = self.client.post(
                reverse("brokers:account-sync", args=[account_id])
            )
        self.assertEqual(expired_sync.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            expired_sync.data["error"]["code"], "BROKER_RECONNECT_REQUIRED"
        )
        account.refresh_from_db()
        self.assertEqual(account.status, UserBrokerAccount.Status.RECONNECT_REQUIRED)

    def test_full_trading_and_quote_operations(self):
        connect_res, _ = self._connect_dhan(
            client_id="1000004444",
            access_token="dhan-trade-token",
        )
        acct_obj = UserBrokerAccount.objects.get(id=connect_res.data["data"]["id"])
        adapter = BrokerAdapterFactory.get_adapter_for_account(acct_obj)
        order_req = OrderRequest(
            exchange="NSE",
            trading_symbol="SBIN",
            broker_instrument_token="3045",
            transaction_type="BUY",
            order_type="MARKET",
            product_type="CNC",
            quantity=1,
        )

        mock_resp_place = MagicMock()
        mock_resp_place.status_code = 200
        mock_resp_place.json.return_value = {
            "orderId": "DHANORD-1",
            "orderStatus": "SUCCESS"
        }

        mock_resp_modify = MagicMock()
        mock_resp_modify.status_code = 200
        mock_resp_modify.json.return_value = {
            "orderId": "DHANORD-1",
            "orderStatus": "SUCCESS"
        }

        mock_resp_cancel = MagicMock()
        mock_resp_cancel.status_code = 200
        mock_resp_cancel.json.return_value = {
            "orderId": "DHANORD-1",
            "orderStatus": "CANCELLED"
        }

        mock_resp_orders = MagicMock()
        mock_resp_orders.status_code = 200
        mock_resp_orders.json.return_value = {
            "data": [{"orderId": "DHANORD-1", "tradingSymbol": "SBIN", "orderStatus": "SUCCESS", "quantity": 1}]
        }

        mock_resp_trades = MagicMock()
        mock_resp_trades.status_code = 200
        mock_resp_trades.json.return_value = {
            "data": [{"orderId": "DHANORD-1", "tradeId": "TRD-1", "tradingSymbol": "SBIN", "tradedQty": 1, "tradedPrice": 500.0}]
        }

        mock_resp_quote = MagicMock()
        mock_resp_quote.status_code = 200
        mock_resp_quote.json.return_value = {
            "data": [{"tradingSymbol": "SBIN", "exchange": "NSE", "lastPrice": 500.0}]
        }

        with patch("integrations.brokers.dhan.dhan_order_session", return_value=requests.Session()), patch(
            "requests.Session.request", side_effect=[
            mock_resp_place,
            mock_resp_modify,
            mock_resp_cancel,
            mock_resp_orders,
            mock_resp_trades,
            mock_resp_quote,
        ]):
            order_resp = adapter.place_order(order_req)
            self.assertEqual(order_resp.broker_order_id, "DHANORD-1")

            mod_resp = adapter.modify_order("DHANORD-1", {"quantity": 2})
            self.assertEqual(mod_resp.broker_order_id, "DHANORD-1")

            cancel_resp = adapter.cancel_order("DHANORD-1")
            self.assertEqual(cancel_resp.order_status, "CANCELLED")

            orders = adapter.get_order_book()
            self.assertEqual(len(orders), 1)

            trades = adapter.get_trade_book()
            self.assertEqual(len(trades), 1)

            quotes = adapter.get_quotes([{"exchange": "NSE", "trading_symbol": "SBIN"}])
            self.assertIn("SBIN", quotes)
            self.assertEqual(quotes["SBIN"].last_price, Decimal("500.0"))

    def test_dhan_enforces_account_limits_and_tenant_isolation(self):
        plan = SubscriptionPlan.objects.create(
            plan_name="Starter",
            plan_code="STARTER",
            price="499.00",
            max_broker_accounts=1,
            is_active=True,
        )
        now = django_timezone.now()
        UserSubscription.objects.create(
            user=self.user,
            subscription_plan=plan,
            start_date=now,
            end_date=now + timedelta(days=30),
            status=UserSubscription.Status.ACTIVE,
        )
        org_a = Organization.objects.create(name="Org A", code="ORGA", slug="org-a")
        org_b = Organization.objects.create(name="Org B", code="ORGB", slug="org-b")
        member_role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)
        OrganizationMembership.objects.create(
            user=self.user,
            organization=org_a,
            role=member_role,
            is_active=True,
        )
        OrganizationMembership.objects.create(
            user=self.user,
            organization=org_b,
            role=member_role,
            is_active=True,
        )

        res1, _ = self._connect_dhan(
            client_id="1000005555",
            access_token="dhan-org-a-tok",
            headers={"HTTP_X_ORGANIZATION_ID": str(org_a.id)},
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK, res1.data)
        acct_id = res1.data["data"]["id"]
        self.assertEqual(res1.data["data"]["organization_id"], org_a.id)

        # Second distinct account hits plan limit=1
        res2, _ = self._connect_dhan(
            client_id="1000006666",
            access_token="dhan-org-a-tok-2",
            headers={"HTTP_X_ORGANIZATION_ID": str(org_a.id)},
        )
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            res2.data["error"]["code"], "BROKER_ACCOUNT_LIMIT_REACHED"
        )

        # Org B cannot access or reconnect Org A's account
        cross_org = self.client.post(
            reverse("brokers:broker-credentials-connect"),
            {
                "broker_code": "DHAN",
                "account_id": acct_id,
                "broker_client_id": "1000005555",
                "access_token": "dhan-cross-org-tok",
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(org_b.id),
        )
        self.assertEqual(cross_org.status_code, status.HTTP_404_NOT_FOUND)

    def test_dhan_client_error_mapping_and_token_validity_parser(self):
        # Validity parser converts IST -> UTC and falls back safely
        now_utc = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        parsed = parse_dhan_token_validity("16/12/2026 15:30", now=now_utc)
        self.assertEqual(parsed, datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc))
        fallback = parse_dhan_token_validity("unparseable", now=now_utc)
        self.assertEqual(fallback, now_utc + timedelta(hours=24))

        # HTTPS URL validation
        with self.assertRaises(BrokerConfigurationError):
            DhanApiClient(api_base_url="http://api.dhan.co")

        client = DhanApiClient(rate_limit_rps=100)
        with patch(
            "requests.Session.request",
            return_value=_mock_response(
                429, {"errorCode": "DH-904", "errorMessage": "Too many requests"}
            ),
        ):
            with self.assertRaises(BrokerRateLimitError):
                client.get_fund_limit(access_token="tok", client_id="1000000001")

        with patch(
            "requests.Session.request",
            return_value=_mock_response(
                401, {"errorCode": "DH-901", "errorMessage": "Invalid token"}
            ),
        ):
            with self.assertRaises(BrokerSessionExpiredError):
                client.get_holdings(access_token="tok", client_id="1000000001")

        with patch(
            "requests.Session.request",
            return_value=_mock_response(200, json_error=True, text="<html>bad</html>"),
        ):
            with self.assertRaises(BrokerIntegrationError) as ctx:
                client.get_positions(access_token="tok", client_id="1000000001")
            self.assertEqual(ctx.exception.code, "BROKER_MALFORMED_RESPONSE")

        with patch(
            "requests.Session.request",
            side_effect=requests.Timeout("timed out"),
        ):
            with self.assertRaises(BrokerIntegrationError) as ctx:
                client.get_profile(access_token="tok", client_id="1000000001")
            self.assertEqual(ctx.exception.code, "BROKER_TIMEOUT")
