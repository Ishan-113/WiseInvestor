"""Comprehensive mocked tests for Zerodha Kite Connect v3 and multi-broker engine."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase, override_settings
from django.urls import reverse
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
from apps.executions.models import TradeExecution, TradeExecutionLeg
from apps.executions.services import process_assisted_execution_orders, reconcile_execution
from apps.instruments.models import BrokerInstrument, Exchange, Instrument
from apps.orders.models import BrokerOrder
from apps.organizations.models import Organization, OrganizationMembership
from apps.portfolio.models import Holding, Position
from apps.recommendations.models import Recommendation, RecommendationLeg
from integrations.brokers.base import OrderRequest
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerOperationNotSupportedError,
    BrokerRateLimitError,
    BrokerSessionExpiredError,
)
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.brokers.zerodha import ZerodhaBrokerAdapter, compute_zerodha_token_expiry
from integrations.brokers.zerodha_client import ZerodhaKiteClient


def _mock_response(
    status_code: int = 200,
    json_data: dict | None = None,
    *,
    json_error: bool = False,
):
    resp = MagicMock()
    resp.status_code = status_code
    if json_error:
        resp.json.side_effect = ValueError("Invalid JSON")
    else:
        resp.json.return_value = json_data
    return resp


ZERODHA_TEST_SETTINGS = dict(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    BROKER_DEFAULT_MAX_ACCOUNTS=5,
    BROKER_ALLOW_STATELESS_CALLBACK=False,
    ZERODHA_API_KEY="kite_test_api_key_placeholder",
    ZERODHA_API_SECRET="kite_test_api_secret_placeholder",
    ZERODHA_REDIRECT_URL="https://app.wiseinvestor.local/broker-callback",
    ZERODHA_API_BASE_URL="https://api.kite.trade",
    ZERODHA_LOGIN_URL="https://kite.zerodha.com/connect/login",
    ZERODHA_TIMEOUT_SECONDS=5.0,
)


@override_settings(**ZERODHA_TEST_SETTINGS)
class ZerodhaBrokerTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="zerodha-user@wiseinvestor.in",
            password="StrongPassword!123",
            first_name="Zerodha",
            last_name="Investor",
            is_verified=True,
            is_active=True,
        )
        assign_role(self.user, Role.RoleName.USER)
        self.client.force_authenticate(user=self.user)
        self.zerodha_broker = Broker.objects.get(
            broker_code="ZERODHA", organization__isnull=True
        )
        self.mock_broker = Broker.objects.get(
            broker_code="MOCK", organization__isnull=True
        )

    def _connect_zerodha(
        self,
        *,
        user_id: str = "ZD1001",
        request_token: str = "req_tok_123",
        account_alias: str = "Primary Kite",
        broker_client_id: str = "",
        headers: dict | None = None,
    ) -> tuple[dict, MagicMock]:
        headers = headers or {}
        start = self.client.post(
            reverse("brokers:broker-connect"),
            {
                "broker_code": "ZERODHA",
                "account_alias": account_alias,
                "broker_client_id": broker_client_id,
            },
            format="json",
            **headers,
        )
        self.assertEqual(start.status_code, status.HTTP_200_OK, start.data)
        state = start.data["data"]["state"]
        token_payload = {
            "status": "success",
            "data": {
                "user_id": user_id,
                "user_name": "Test Investor",
                "user_shortname": "Test",
                "email": "kite@example.com",
                "user_type": "individual",
                "broker": "ZERODHA",
                "exchanges": ["NSE", "BSE", "NFO"],
                "products": ["CNC", "MIS", "NRML"],
                "order_types": ["MARKET", "LIMIT"],
                "access_token": "kite_access_tok_secret_value",
                "public_token": "kite_pub_tok",
                "refresh_token": "",
                "login_time": "2026-12-10 09:15:00",
            },
        }
        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(200, token_payload)
            cb = self.client.get(
                reverse("brokers:broker-callback"),
                {
                    "broker_code": "ZERODHA",
                    "state": state,
                    "request_token": request_token,
                    "status": "success",
                    "action": "login",
                },
                **headers,
            )
        self.assertEqual(cb.status_code, status.HTTP_200_OK, cb.data)
        return cb.data["data"], mock_req

    # ------------------------------------------------------------------
    # Authentication & Security
    # ------------------------------------------------------------------
    def test_catalog_and_login_url_generation_and_missing_configuration(self):
        with override_settings(ZERODHA_API_KEY="", ZERODHA_API_SECRET=""):
            cat_unconf = self.client.get(reverse("brokers:broker-list"))
            rows = {r["broker_code"]: r for r in cat_unconf.data["data"]}
            self.assertIn("ZERODHA", rows)
            self.assertTrue(rows["ZERODHA"]["adapter_ready"])
            self.assertFalse(rows["ZERODHA"]["is_configured"])
            self.assertFalse(rows["ZERODHA"]["is_available_for_connection"])
            self.assertFalse(rows["ZERODHA"]["supports_orders"])

            fail_init = self.client.post(
                reverse("brokers:broker-connect"),
                {"broker_code": "ZERODHA"},
                format="json",
            )
            self.assertEqual(fail_init.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(fail_init.data["error"]["code"], "BROKER_NOT_CONFIGURED")

        cat_conf = self.client.get(reverse("brokers:broker-list"))
        z_row = next(r for r in cat_conf.data["data"] if r["broker_code"] == "ZERODHA")
        self.assertTrue(z_row["is_available_for_connection"])
        self.assertFalse(z_row["supports_orders"])
        serialized = json.dumps(z_row)
        self.assertNotIn("kite_test_api_secret_placeholder", serialized)
        self.assertNotIn("kite_test_api_key_placeholder", serialized)

        start = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA"},
            format="json",
        )
        self.assertEqual(start.status_code, status.HTTP_200_OK)
        auth_url = start.data["data"]["authorization_url"]
        state = start.data["data"]["state"]
        parsed = urlsplit(auth_url)
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "kite.zerodha.com")
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["v"], ["3"])
        self.assertEqual(qs["api_key"], ["kite_test_api_key_placeholder"])
        self.assertIn("redirect_params", qs)
        self.assertEqual(parse_qs(qs["redirect_params"][0])["state"], [state])

        with override_settings(ZERODHA_LOGIN_URL="http://insecure.example.com/login"):
            with self.assertRaises(BrokerConfigurationError):
                ZerodhaBrokerAdapter.build_authorization_url(state="s1")

    def test_checksum_and_encrypted_token_exchange_and_non_disclosure(self):
        captured_logs: list[str] = []

        class _ListHandler(logging.Handler):
            def emit(self, record):
                captured_logs.append(self.format(record))

        handler = _ListHandler()
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        try:
            account, mock_req = self._connect_zerodha(
                user_id="ZD555",
                request_token="req_tok_check",
                account_alias="Kite Check",
            )
        finally:
            root_logger.removeHandler(handler)

        # Verify POST /session/token headers, URL, and exact SHA-256 checksum
        mock_req.assert_called_once()
        call_kwargs = mock_req.call_args.kwargs
        self.assertEqual(call_kwargs["method"], "POST")
        self.assertEqual(call_kwargs["url"], "https://api.kite.trade/session/token")
        self.assertEqual(call_kwargs["headers"]["X-Kite-Version"], "3")
        expected_checksum = hashlib.sha256(
            b"kite_test_api_key_placeholderreq_tok_checkkite_test_api_secret_placeholder"
        ).hexdigest()
        self.assertEqual(
            call_kwargs["data"],
            {
                "api_key": "kite_test_api_key_placeholder",
                "request_token": "req_tok_check",
                "checksum": expected_checksum,
            },
        )

        # Encrypted token persistence + zero disclosure
        stored = UserBrokerAccount.objects.get(id=account["id"])
        self.assertEqual(stored.broker_client_id, "ZD555")
        self.assertEqual(stored.get_access_token(), "kite_access_tok_secret_value")
        self.assertEqual(stored.get_refresh_token(), "")
        self.assertNotIn("kite_access_tok_secret_value", stored.access_token_encrypted)

        events_text = json.dumps(
            list(BrokerConnectionEvent.objects.filter(user=self.user).values("event_type", "detail"))
        )
        sessions_text = json.dumps(
            list(BrokerAuthSession.objects.filter(user_broker_account=stored).values("token_reference", "error_message"))
        )
        for blob in (
            json.dumps(account),
            events_text,
            sessions_text,
            json.dumps(stored.metadata),
            "\n".join(captured_logs),
        ):
            for secret in (
                "kite_test_api_secret_placeholder",
                "kite_access_tok_secret_value",
                "req_tok_check",
                expected_checksum,
            ):
                self.assertNotIn(secret, blob)

        # Confirm capability & read-only summary in serializer
        self.assertFalse(account["capabilities"]["orders"])
        self.assertTrue(account["capabilities"]["holdings"])
        self.assertTrue(account["capabilities"]["positions"])

    def test_callback_validation_failures_replay_wrong_broker_and_identity_mismatch(self):
        # 1. Wrong broker rejected before exchange
        start = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA"},
            format="json",
        )
        state = start.data["data"]["state"]
        with patch("requests.Session.request") as mock_req:
            wrong_broker = self.client.get(
                reverse("brokers:broker-callback"),
                {"broker_code": "MOCK", "state": state, "request_token": "tok"},
            )
            mock_req.assert_not_called()
        self.assertEqual(wrong_broker.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(wrong_broker.data["error"]["code"], "BROKER_CODE_MISMATCH")

        # 2. Cancellation/failure callback rejected before HTTP exchange
        with patch("requests.Session.request") as mock_req:
            cancelled = self.client.get(
                reverse("brokers:broker-callback"),
                {"broker_code": "ZERODHA", "state": state, "status": "cancelled"},
            )
            mock_req.assert_not_called()
        self.assertEqual(cancelled.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(cancelled.data["error"]["code"], "BROKER_AUTHORIZATION_FAILED")

        # Replay fails cleanly
        replay = self.client.get(
            reverse("brokers:broker-callback"),
            {"broker_code": "ZERODHA", "state": state, "request_token": "tok"},
        )
        self.assertEqual(replay.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(replay.data["error"]["code"], "INVALID_BROKER_STATE")

        # 3. Missing request_token rejected with zero HTTP calls
        start2 = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA"},
            format="json",
        )
        with patch("requests.Session.request") as mock_req:
            missing_tok = self.client.get(
                reverse("brokers:broker-callback"),
                {"broker_code": "ZERODHA", "state": start2.data["data"]["state"]},
            )
            mock_req.assert_not_called()
        self.assertEqual(missing_tok.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(missing_tok.data["error"]["code"], "MISSING_REQUEST_TOKEN")

        # 4. Identity mismatch rejected when client_id was supplied
        start3 = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "broker_client_id": "EXPECTED_ZD"},
            format="json",
        )
        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(
                200,
                {
                    "status": "success",
                    "data": {"user_id": "DIFFERENT_ZD", "access_token": "tok"},
                },
            )
            mismatch = self.client.get(
                reverse("brokers:broker-callback"),
                {
                    "broker_code": "ZERODHA",
                    "state": start3.data["data"]["state"],
                    "request_token": "req_1",
                },
            )
        self.assertEqual(mismatch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(mismatch.data["error"]["code"], "BROKER_IDENTITY_MISMATCH")

        # 5. Missing access_token / malformed token response handled safely
        start4 = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA"},
            format="json",
        )
        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(
                200,
                {"status": "success", "data": {"user_id": "ZD1"}},
            )
            bad_env = self.client.get(
                reverse("brokers:broker-callback"),
                {
                    "broker_code": "ZERODHA",
                    "state": start4.data["data"]["state"],
                    "request_token": "req_2",
                },
            )
        self.assertEqual(bad_env.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(bad_env.data["error"]["code"], "BROKER_AUTHENTICATION_FAILED")

    # ------------------------------------------------------------------
    # Token Expiry, Session Validation, Reconnect, Disconnect
    # ------------------------------------------------------------------
    def test_token_expiry_calculation_validation_token_exception_reconnect_and_disconnect(self):
        # Before 06:00 AM IST -> expires same day 06:00 IST (00:30 UTC)
        early_utc = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)  # 05:30 IST
        exp1 = compute_zerodha_token_expiry(early_utc)
        self.assertEqual(exp1, datetime(2026, 12, 10, 0, 30, tzinfo=timezone.utc))

        # After 06:00 AM IST -> expires next day 06:00 IST (00:30 UTC next day)
        day_utc = datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc)  # 09:30 IST
        exp2 = compute_zerodha_token_expiry(day_utc)
        self.assertEqual(exp2, datetime(2026, 12, 11, 0, 30, tzinfo=timezone.utc))

        account, _ = self._connect_zerodha(user_id="ZD_LIFE")
        acct_obj = UserBrokerAccount.objects.get(id=account["id"])
        adapter = BrokerAdapterFactory.get_adapter_for_account(acct_obj)

        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(
                200,
                {"status": "success", "data": {"user_id": "ZD_LIFE", "user_name": "Life User"}},
            )
            self.assertTrue(adapter.validate_session())

            mock_req.return_value = _mock_response(
                403,
                {
                    "status": "error",
                    "message": "Invalid session",
                    "data": None,
                    "error_type": "TokenException",
                },
            )
            self.assertFalse(adapter.validate_session())

            # Runtime TokenException on funds endpoint marks RECONNECT_REQUIRED immediately
            funds_res = self.client.get(
                reverse("brokers:account-funds", args=[account["id"]])
            )
        self.assertEqual(funds_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(funds_res.data["error"]["code"], "BROKER_RECONNECT_REQUIRED")
        acct_obj.refresh_from_db()
        self.assertEqual(acct_obj.status, UserBrokerAccount.Status.RECONNECT_REQUIRED)

        # Reconnect mismatched user identity fails, matching user succeeds
        rec_start = self.client.post(
            reverse("brokers:account-reconnect", args=[account["id"]])
        )
        self.assertEqual(rec_start.status_code, status.HTTP_200_OK)
        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(
                200,
                {"status": "success", "data": {"user_id": "WRONG_USER", "access_token": "tok2"}},
            )
            bad_rec = self.client.get(
                reverse("brokers:broker-callback"),
                {
                    "broker_code": "ZERODHA",
                    "state": rec_start.data["data"]["state"],
                    "request_token": "req_bad",
                },
            )
        self.assertEqual(bad_rec.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(bad_rec.data["error"]["code"], "BROKER_IDENTITY_MISMATCH")

        rec_start2 = self.client.post(
            reverse("brokers:account-reconnect", args=[account["id"]])
        )
        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(
                200,
                {"status": "success", "data": {"user_id": "ZD_LIFE", "access_token": "new_access_tok"}},
            )
            ok_rec = self.client.get(
                reverse("brokers:broker-callback"),
                {
                    "broker_code": "ZERODHA",
                    "state": rec_start2.data["data"]["state"],
                    "request_token": "req_good",
                },
            )
        self.assertEqual(ok_rec.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_rec.data["data"]["status"], UserBrokerAccount.Status.CONNECTED)

        # Disconnect performs best-effort DELETE /session/token and wipes encrypted tokens
        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(200, {"status": "success", "data": True})
            disc = self.client.delete(reverse("brokers:account-detail", args=[account["id"]]))
            mock_req.assert_called_once()
            self.assertEqual(mock_req.call_args.kwargs["method"], "DELETE")
            self.assertEqual(
                mock_req.call_args.kwargs["url"], "https://api.kite.trade/session/token"
            )
        self.assertEqual(disc.status_code, status.HTTP_200_OK)
        acct_obj.refresh_from_db()
        self.assertEqual(acct_obj.status, UserBrokerAccount.Status.DISCONNECTED)
        self.assertEqual(acct_obj.access_token_encrypted, "")

    # ------------------------------------------------------------------
    # Read-Only Client Edge Cases & Error Matrix
    # ------------------------------------------------------------------
    def test_client_errors_nulls_empty_malformed_and_http_statuses(self):
        import requests

        client = ZerodhaKiteClient(
            api_key="k1",
            api_secret="s1",
            timeout_seconds=2.0,
        )
        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(401, {"status": "error", "message": "unauth"})
            with self.assertRaises(BrokerSessionExpiredError):
                client.get_profile(access_token="tok")

            mock_req.return_value = _mock_response(
                403, {"status": "error", "error_type": "PermissionException", "message": "denied"}
            )
            with self.assertRaises(Exception) as perm_ctx:
                client.get_profile(access_token="tok")
            self.assertEqual(perm_ctx.exception.code, "BROKER_PERMISSION_DENIED")

            mock_req.return_value = _mock_response(
                429, {"status": "error", "error_type": "GeneralException", "message": "Too many"}
            )
            with self.assertRaises(BrokerRateLimitError):
                client.get_holdings(access_token="tok")

            mock_req.return_value = _mock_response(503, {"status": "error", "message": "down"})
            with self.assertRaises(Exception) as srv_ctx:
                client.get_positions(access_token="tok")
            self.assertEqual(srv_ctx.exception.code, "BROKER_UPSTREAM_ERROR")

            mock_req.return_value = _mock_response(200, json_error=True)
            with self.assertRaises(Exception) as bad_json:
                client.get_margins(access_token="tok")
            self.assertEqual(bad_json.exception.code, "BROKER_MALFORMED_RESPONSE")

            mock_req.side_effect = requests.Timeout("timed out")
            with self.assertRaises(Exception) as to_ctx:
                client.get_holdings(access_token="tok")
            self.assertEqual(to_ctx.exception.code, "BROKER_TIMEOUT")

            mock_req.side_effect = requests.ConnectionError("dns failure")
            with self.assertRaises(Exception) as net_ctx:
                client.get_holdings(access_token="tok")
            self.assertEqual(net_ctx.exception.code, "BROKER_NETWORK_ERROR")

        # Empty / null payloads normalize safely via ZerodhaBrokerAdapter
        adapter = ZerodhaBrokerAdapter(client_id="ZD1", access_token="tok")
        with patch("requests.Session.request") as mock_req:
            mock_req.side_effect = [
                _mock_response(200, {"status": "success", "data": None}),
                _mock_response(200, {"status": "success", "data": {"net": None, "day": []}}),
                _mock_response(
                    200,
                    {
                        "status": "success",
                        "data": {
                            "equity": {
                                "enabled": True,
                                "net": 1500.25,
                                "available": {"cash": 2000.25, "live_balance": None, "collateral": None},
                                "utilised": {"debits": 500.0},
                            },
                            "commodity": {"enabled": False, "net": 9999},
                        },
                    },
                ),
            ]
            self.assertEqual(adapter.get_holdings(), [])
            self.assertEqual(adapter.get_positions_breakdown(), {"net": [], "day": []})
            funds = adapter.get_funds()
            self.assertEqual(funds.available_cash, Decimal("1500.25"))
            self.assertEqual(funds.utilized_margin, Decimal("500.00"))
            self.assertFalse(funds.segments["commodity"]["enabled"])

    # ------------------------------------------------------------------
    # Synchronization: First Sync, Repeated Sync, Net vs Day, Partial Failure
    # ------------------------------------------------------------------
    def test_sync_persists_profile_funds_holdings_net_day_positions_and_prevents_duplicates(self):
        account, _ = self._connect_zerodha(user_id="ZD_SYNC")
        margins_payload = {
            "status": "success",
            "data": {
                "equity": {
                    "enabled": True,
                    "net": 99725.05000000002,
                    "available": {
                        "adhoc_margin": 0,
                        "cash": 245431.6,
                        "opening_balance": 245431.6,
                        "live_balance": 99725.05000000002,
                        "collateral": 0,
                        "intraday_payin": 0,
                    },
                    "utilised": {"debits": 145706.55, "exposure": 38981.25, "span": 105963.6},
                },
                "commodity": {
                    "enabled": True,
                    "net": 10000.0,
                    "available": {"cash": 10000.0, "live_balance": 10000.0, "collateral": 0},
                    "utilised": {"debits": 0},
                },
            },
        }
        profile_payload = {
            "status": "success",
            "data": {
                "user_id": "ZD_SYNC",
                "user_name": "Sync User",
                "user_shortname": "Sync",
                "email": "sync@example.com",
                "broker": "ZERODHA",
                "exchanges": ["NSE", "NFO"],
                "products": ["CNC", "NRML"],
            },
        }
        holdings_payload = {
            "status": "success",
            "data": [
                {
                    "tradingsymbol": "SBIN",
                    "exchange": "NSE",
                    "instrument_token": 779530,
                    "isin": "INE062A01020",
                    "product": "CNC",
                    "quantity": 3,
                    "t1_quantity": 1,
                    "collateral_quantity": 0,
                    "average_price": 573.4,
                    "last_price": 593.75,
                    "pnl": 61.05,
                }
            ],
        }
        positions_payload = {
            "status": "success",
            "data": {
                "net": [
                    {
                        "tradingsymbol": "ACC26JULFUT",
                        "exchange": "NFO",
                        "instrument_token": 13615106,
                        "product": "NRML",
                        "quantity": 100,
                        "overnight_quantity": 50,
                        "multiplier": 1,
                        "average_price": 2000.0,
                        "buy_price": 2000.0,
                        "sell_price": 0,
                        "last_price": 2050.0,
                        "realised": 0,
                        "unrealised": 5000.0,
                        "m2m": 1500.0,
                        "pnl": 5000.0,
                    }
                ],
                "day": [
                    {
                        "tradingsymbol": "ACC26JULFUT",
                        "exchange": "NFO",
                        "instrument_token": 13615106,
                        "product": "NRML",
                        "quantity": 50,
                        "overnight_quantity": 0,
                        "multiplier": 1,
                        "average_price": 2020.0,
                        "buy_price": 2020.0,
                        "sell_price": 0,
                        "last_price": 2050.0,
                        "realised": 0,
                        "unrealised": 1500.0,
                        "m2m": 1500.0,
                        "pnl": 1500.0,
                    },
                    {
                        "tradingsymbol": "INFY",
                        "exchange": "NSE",
                        "instrument_token": 408065,
                        "product": "MIS",
                        "quantity": 10,
                        "overnight_quantity": 0,
                        "multiplier": 1,
                        "average_price": 1800.0,
                        "buy_price": 1800.0,
                        "sell_price": 0,
                        "last_price": 1810.0,
                        "realised": 0,
                        "unrealised": 100.0,
                        "m2m": 100.0,
                        "pnl": 100.0,
                    },
                ],
            },
        }

        with patch("requests.Session.request") as mock_req:
            mock_req.side_effect = [
                _mock_response(200, profile_payload),
                _mock_response(200, margins_payload),
                _mock_response(200, holdings_payload),
                _mock_response(200, positions_payload),
                # Second sync identical payloads (verifies zero duplicates)
                _mock_response(200, profile_payload),
                _mock_response(200, margins_payload),
                _mock_response(200, holdings_payload),
                _mock_response(200, positions_payload),
            ]
            sync1 = self.client.post(
                reverse("brokers:account-sync", args=[account["id"]]),
                format="json",
            )
            sync2 = self.client.post(
                reverse("brokers:account-sync", args=[account["id"]]),
                format="json",
            )

        self.assertEqual(sync1.status_code, status.HTTP_200_OK, sync1.data)
        self.assertEqual(sync2.status_code, status.HTTP_200_OK, sync2.data)
        self.assertTrue(sync1.data["data"]["read_only"])
        self.assertEqual(sync1.data["data"]["holdings_count"], 1)
        self.assertEqual(sync1.data["data"]["net_positions_count"], 1)
        self.assertEqual(sync1.data["data"]["day_positions_count"], 2)
        self.assertEqual(sync1.data["data"]["funds"]["available_cash"], "109725.05")
        self.assertIn("equity", sync1.data["data"]["funds"]["segments"])
        self.assertIn("commodity", sync1.data["data"]["funds"]["segments"])

        # Repeated sync produces zero duplicate rows and net != day
        self.assertEqual(Holding.objects.filter(user_broker_account_id=account["id"]).count(), 1)
        self.assertEqual(Position.objects.filter(user_broker_account_id=account["id"]).count(), 1)
        pos = Position.objects.get(user_broker_account_id=account["id"])
        self.assertEqual(pos.net_quantity, 100)  # net quantity 100 NOT overwritten by day quantity 50
        self.assertEqual(pos.unrealized_pnl, Decimal("5000.00"))
        sbin = Instrument.objects.get(trading_symbol="SBIN")
        self.assertEqual(sbin.isin, "INE062A01020")
        self.assertEqual(sbin.instrument_token, "779530")
        self.assertTrue(
            BrokerInstrument.objects.filter(
                broker=self.zerodha_broker, instrument=sbin, broker_instrument_token="779530"
            ).exists()
        )
        acct_obj = UserBrokerAccount.objects.get(id=account["id"])
        self.assertEqual(acct_obj.metadata["positions_breakdown"]["net_count"], 1)
        self.assertEqual(acct_obj.metadata["positions_breakdown"]["day_count"], 2)

    def test_partial_multi_account_portfolio_sync_isolates_failure(self):
        z_acc, _ = self._connect_zerodha(user_id="ZD_MULTI", account_alias="Z-Expired")
        # Connect a working MOCK account too
        mock_start = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "MOCK", "account_alias": "M-Healthy"},
            format="json",
        )
        mock_cb = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": mock_start.data["data"]["state"], "request_token": "tok"},
        )
        m_id = mock_cb.data["data"]["id"]

        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(
                403,
                {"status": "error", "error_type": "TokenException", "message": "expired"},
            )
            res = self.client.post(reverse("portfolio:portfolio-sync"), format="json")

        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        self.assertEqual(
            [item["account_id"] for item in res.data["data"]["synced_accounts"]],
            [m_id],
        )
        self.assertIn(z_acc["id"], res.data["data"]["skipped_account_ids"])
        self.assertEqual(res.data["data"]["failed_accounts"][0]["code"], "BROKER_RECONNECT_REQUIRED")
        self.assertEqual(
            UserBrokerAccount.objects.get(id=z_acc["id"]).status,
            UserBrokerAccount.Status.RECONNECT_REQUIRED,
        )

    # ------------------------------------------------------------------
    # Multi-Tenant Fail-Closed & Org Isolation
    # ------------------------------------------------------------------
    def test_multi_org_fail_closed_and_callback_org_retention(self):
        org_a = Organization.objects.create(name="Org Alpha", slug="org-alpha-z", code="ORGAZ")
        org_b = Organization.objects.create(name="Org Beta", slug="org-beta-z", code="ORGBZ")
        role = Role.objects.get(role_name=Role.RoleName.USER)
        OrganizationMembership.objects.create(organization=org_a, user=self.user, role=role, is_active=True, is_default=True)
        OrganizationMembership.objects.create(organization=org_b, user=self.user, role=role, is_active=True, is_default=False)

        # Missing org header fails closed
        no_hdr = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA"},
            format="json",
        )
        self.assertEqual(no_hdr.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(no_hdr.data["error"]["code"], "ORGANIZATION_CONTEXT_REQUIRED")

        # Initiate under Org A, reject mismatched callback under Org B
        start_a = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_alias": "Alpha Kite"},
            format="json",
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        state_a = start_a.data["data"]["state"]
        with patch("requests.Session.request") as mock_req:
            bad_org = self.client.get(
                reverse("brokers:broker-callback"),
                {"broker_code": "ZERODHA", "state": state_a, "request_token": "tok"},
                HTTP_X_ORGANIZATION_ID=str(org_b.id),
            )
            mock_req.assert_not_called()
        self.assertEqual(bad_org.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(bad_org.data["error"]["code"], "BROKER_ORGANIZATION_MISMATCH")

        # Complete callback retaining org from state (even when redirect omits header)
        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(
                200,
                {"status": "success", "data": {"user_id": "ZD_ORGA", "access_token": "tok_a"}},
            )
            ok_cb = self.client.get(
                reverse("brokers:broker-callback"),
                {"broker_code": "ZERODHA", "state": state_a, "request_token": "tok"},
            )
        self.assertEqual(ok_cb.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_cb.data["data"]["organization_id"], org_a.id)

        # Org B cannot view or sync Org A's Zerodha account
        list_b = self.client.get(
            reverse("brokers:account-list"),
            HTTP_X_ORGANIZATION_ID=str(org_b.id),
        )
        self.assertEqual(list_b.data["data"], [])

    # ------------------------------------------------------------------
    # Strict No-Trading Boundary
    # ------------------------------------------------------------------
    def test_strict_no_trading_boundary_across_adapter_executions_and_orders(self):
        account, _ = self._connect_zerodha(user_id="ZD_READONLY")
        acct_obj = UserBrokerAccount.objects.get(id=account["id"])
        adapter = BrokerAdapterFactory.get_adapter_for_account(acct_obj)

        order_req = OrderRequest(
            exchange="NSE",
            trading_symbol="SBIN",
            broker_instrument_token="779530",
            transaction_type="BUY",
            quantity=1,
        )
        with patch("requests.Session.request") as mock_req:
            with self.assertRaises(BrokerOperationNotSupportedError):
                adapter.place_order(order_req)
            with self.assertRaises(BrokerOperationNotSupportedError):
                adapter.modify_order("ORD1", {})
            with self.assertRaises(BrokerOperationNotSupportedError):
                adapter.cancel_order("ORD1")
            with self.assertRaises(BrokerOperationNotSupportedError):
                adapter.get_order_book()
            with self.assertRaises(BrokerOperationNotSupportedError):
                adapter.get_trade_book()
            with self.assertRaises(BrokerOperationNotSupportedError):
                adapter.convert_position({})
            with self.assertRaises(BrokerOperationNotSupportedError):
                adapter.authorize_holdings({})
            with self.assertRaises(BrokerOperationNotSupportedError):
                adapter.get_quotes([{"exchange": "NSE", "trading_symbol": "SBIN"}])
            mock_req.assert_not_called()

        # Execution API & Order Cancel API reject read-only Zerodha before HTTP
        nse, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        sbin, _ = Instrument.objects.get_or_create(
            exchange=nse,
            trading_symbol="SBIN",
            defaults={"underlying_symbol": "SBIN"},
        )
        admin = User.objects.create_user(
            email="ra-zerodha-test@wiseinvestor.in",
            password="StrongPassword!123",
            is_verified=True,
            is_active=True,
        )
        rec = Recommendation.objects.create(
            recommendation_code="REC-ZD-RO-1",
            title="SBIN Read-only Boundary",
            category=Recommendation.Category.EQUITY,
            underlying_symbol="SBIN",
            exchange=nse,
            created_by=admin,
            status=Recommendation.Status.PUBLISHED,
            visibility=Recommendation.Visibility.FREE,
        )
        rec_leg = RecommendationLeg.objects.create(
            recommendation=rec,
            leg_number=1,
            instrument=sbin,
            transaction_type="BUY",
            product_type="CNC",
            quantity_type="UNITS",
            recommended_quantity=1,
        )

        with patch("requests.Session.request") as mock_req:
            exec_res = self.client.post(
                reverse("recommendations:recommendation-execute", args=[rec.id]),
                {
                    "execution_mode": "ASSISTED",
                    "user_broker_account_id": acct_obj.id,
                    "lots": 1,
                },
                format="json",
            )
            mock_req.assert_not_called()
        self.assertEqual(exec_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(exec_res.data["error"]["code"], "BROKER_TRADING_NOT_SUPPORTED")

        # Defense-in-depth: Celery runner, reconcile, and order cancel refuse Zerodha too
        exe = TradeExecution.objects.create(
            execution_code="EXE-ZD-GUARD-1",
            user=self.user,
            recommendation=rec,
            user_broker_account=acct_obj,
            execution_mode=TradeExecution.ExecutionMode.ASSISTED,
            total_lots=1,
            execution_status=TradeExecution.ExecutionStatus.PENDING,
            idempotency_key="guard-idem-zd-1",
        )
        leg = TradeExecutionLeg.objects.create(
            trade_execution=exe,
            recommendation_leg=rec_leg,
            leg_number=1,
            instrument=sbin,
            transaction_type="BUY",
            requested_quantity=1,
            order_type="MARKET",
            product_type="CNC",
        )
        bo = BrokerOrder.objects.create(
            trade_execution_leg=leg,
            user_broker_account=acct_obj,
            broker_order_id="GUARD-ORD-1",
            trading_symbol="SBIN",
            transaction_type="BUY",
            order_type="MARKET",
            product_type="CNC",
            quantity=1,
            pending_quantity=1,
            order_status=BrokerOrder.OrderStatus.OPEN,
        )
        with patch("requests.Session.request") as mock_req:
            with self.assertRaises(BrokerOperationNotSupportedError):
                process_assisted_execution_orders(execution_id=exe.id)
            with self.assertRaises(BrokerOperationNotSupportedError):
                reconcile_execution(execution=exe)
            cancel_res = self.client.post(reverse("orders:order-cancel", args=[bo.id]))
            mock_req.assert_not_called()
        self.assertEqual(cancel_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(cancel_res.data["error"]["code"], "BROKER_TRADING_NOT_SUPPORTED")
