"""Comprehensive mocked tests for Zerodha Kite Connect v3 and multi-broker engine."""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from django.core.cache import cache
from django.core.management import CommandError, call_command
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
from apps.brokers.services import (
    STATE_CACHE_PREFIX,
    _claim_single_use_state,
    complete_broker_callback,
)
from apps.executions.models import TradeExecution, TradeExecutionLeg
from apps.analytics import services as analytics_services
from apps.executions.services import process_assisted_execution_orders, reconcile_execution
from apps.instruments.models import BrokerInstrument, Exchange, Instrument
from apps.orders.models import BrokerOrder
from apps.organizations.models import Organization, OrganizationMembership
from apps.portfolio.models import Holding, Position
from apps.recommendations.models import Recommendation, RecommendationLeg
from common.exceptions import BrokerIntegrationError, ValidationError
from common.middleware import SensitiveDataLogFilter
from integrations.brokers.base import BrokerProfileData, FundsData, OrderRequest
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerOperationNotSupportedError,
    BrokerRateLimitError,
    BrokerSessionExpiredError,
)
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.brokers.rate_limit import (
    SharedApiKeyRateLimiter,
    describe_cache_enforcement,
)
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
    ZERODHA_RATE_LIMIT_RPS=10,
)


@override_settings(**ZERODHA_TEST_SETTINGS)
class ZerodhaBrokerTests(TestCase):
    def setUp(self):
        cache.clear()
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

    def _save_zerodha_credentials(
        self,
        *,
        api_key: str = ZERODHA_TEST_SETTINGS["ZERODHA_API_KEY"],
        api_secret: str = ZERODHA_TEST_SETTINGS["ZERODHA_API_SECRET"],
        account_id: int | None = None,
        account_alias: str = "Primary Kite",
        broker_client_id: str = "",
        headers: dict | None = None,
    ) -> dict:
        headers = headers or {}
        payload = {
            "api_key": api_key,
            "api_secret": api_secret,
            "account_alias": account_alias,
            "broker_client_id": broker_client_id,
        }
        if account_id is not None:
            payload["account_id"] = account_id
        res = self.client.post(
            reverse("brokers:zerodha-credentials"),
            payload,
            format="json",
            **headers,
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK, res.data)
        return res.data["data"]["account"]

    def _connect_zerodha(
        self,
        *,
        user_id: str = "ZD1001",
        request_token: str = "req_tok_123",
        account_alias: str = "Primary Kite",
        broker_client_id: str = "",
        api_key: str = ZERODHA_TEST_SETTINGS["ZERODHA_API_KEY"],
        api_secret: str = ZERODHA_TEST_SETTINGS["ZERODHA_API_SECRET"],
        account_id: int | None = None,
        headers: dict | None = None,
    ) -> tuple[dict, MagicMock]:
        headers = headers or {}
        if account_id is None:
            saved = self._save_zerodha_credentials(
                api_key=api_key,
                api_secret=api_secret,
                account_alias=account_alias,
                broker_client_id=broker_client_id,
                headers=headers,
            )
            account_id = saved["id"]

        start = self.client.post(
            reverse("brokers:broker-connect"),
            {
                "broker_code": "ZERODHA",
                "account_id": account_id,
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
        # Even when global env API key/secret are empty, ZERODHA remains selectable
        # when callback configuration is valid; connect requires per-user credentials.
        with override_settings(ZERODHA_API_KEY="", ZERODHA_API_SECRET=""):
            cat_conf = self.client.get(reverse("brokers:broker-list"))
            rows = {r["broker_code"]: r for r in cat_conf.data["data"]}
            self.assertIn("ZERODHA", rows)
            self.assertTrue(rows["ZERODHA"]["adapter_ready"])
            self.assertTrue(rows["ZERODHA"]["is_configured"])
            self.assertTrue(rows["ZERODHA"]["is_available_for_connection"])
            self.assertFalse(rows["ZERODHA"]["supports_orders"])

            fail_init = self.client.post(
                reverse("brokers:broker-connect"),
                {"broker_code": "ZERODHA"},
                format="json",
            )
            self.assertEqual(fail_init.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(fail_init.data["error"]["code"], "BROKER_CREDENTIALS_REQUIRED")

        z_row = rows["ZERODHA"]
        serialized = json.dumps(z_row)
        self.assertNotIn("kite_test_api_secret_placeholder", serialized)
        self.assertNotIn("kite_test_api_key_placeholder", serialized)

        saved = self._save_zerodha_credentials(
            api_key="user_own_api_key_1234",
            api_secret="user_own_api_secret_5678",
        )
        start = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": saved["id"]},
            format="json",
        )
        self.assertEqual(start.status_code, status.HTTP_200_OK, start.data)
        auth_url = start.data["data"]["authorization_url"]
        state = start.data["data"]["state"]
        parsed = urlsplit(auth_url)
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "kite.zerodha.com")
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["v"], ["3"])
        self.assertEqual(qs["api_key"], ["user_own_api_key_1234"])
        self.assertIn("redirect_params", qs)
        self.assertEqual(parse_qs(qs["redirect_params"][0])["state"], [state])

        with override_settings(ZERODHA_LOGIN_URL="http://insecure.example.com/login"):
            with self.assertRaises(BrokerConfigurationError):
                ZerodhaBrokerAdapter.build_authorization_url(
                    state="s1", api_key="user_own_api_key_1234"
                )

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
        saved = self._save_zerodha_credentials(account_alias="Validation Kite")
        # 1. Wrong broker rejected before exchange
        start = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": saved["id"]},
            format="json",
        )
        self.assertEqual(start.status_code, status.HTTP_200_OK, start.data)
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
            {"broker_code": "ZERODHA", "account_id": saved["id"]},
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
            {
                "broker_code": "ZERODHA",
                "account_id": saved["id"],
                "broker_client_id": "EXPECTED_ZD",
            },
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
            {"broker_code": "ZERODHA", "account_id": saved["id"]},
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

    def test_explicit_disconnect_rejects_old_callback_and_allows_fresh_reconnect(self):
        account, _ = self._connect_zerodha(user_id="ZD_DISCONNECT")
        account_id = account["id"]
        start = self.client.post(reverse("brokers:account-reconnect", args=[account_id]))
        self.assertEqual(start.status_code, 200)
        state = start.data["data"]["state"]

        with patch("requests.Session.request", return_value=_mock_response(200, {"status": "success", "data": True})):
            self.assertEqual(self.client.delete(reverse("brokers:account-detail", args=[account_id])).status_code, 200)

        with patch("requests.Session.request") as mock_request:
            old_callback = self.client.get(reverse("brokers:broker-callback"), {
                "broker_code": "ZERODHA", "state": state, "request_token": "old-request-token",
            })
        self.assertEqual(old_callback.status_code, 400)
        self.assertEqual(old_callback.data["error"]["code"], "BROKER_CREDENTIALS_CHANGED")
        mock_request.assert_not_called()
        saved = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(saved.status, UserBrokerAccount.Status.DISCONNECTED)
        self.assertFalse(saved.access_token_encrypted)
        self.assertTrue(saved.has_credentials)

        result, mock_request = self._connect_zerodha(user_id="ZD_DISCONNECT", account_id=account_id)
        self.assertEqual(result["status"], UserBrokerAccount.Status.CONNECTED)
        mock_request.assert_called_once()

    def test_distinct_oauth_states_allow_only_one_new_connection_generation(self):
        for first in (0, 1):
            with self.subTest(first_callback=first):
                account, _ = self._connect_zerodha(user_id=f"ZD_GENERATION_{first}")
                account_id = account["id"]
                states = [self.client.post(reverse("brokers:account-reconnect", args=[account_id]))
                          for _ in range(2)]
                self.assertTrue(all(state.status_code == 200 for state in states))
                states = [state.data["data"]["state"] for state in states]

                def callback(index, token):
                    with patch("requests.Session.request", return_value=_mock_response(200, {
                        "status": "success", "data": {"user_id": f"ZD_GENERATION_{first}", "access_token": token},
                    })) as request:
                        response = self.client.get(reverse("brokers:broker-callback"), {
                            "state": states[index], "broker_code": "ZERODHA", "request_token": "fixture-code",
                        })
                    return response, request

                fresh, request = callback(first, "first-completed-fixture")
                self.assertEqual(fresh.status_code, 200)
                request.assert_called_once()
                stale, request = callback(1 - first, "stale-fixture")
                self.assertEqual(stale.status_code, 400)
                self.assertEqual(stale.data["error"]["code"], "BROKER_CREDENTIALS_CHANGED")
                request.assert_not_called()
                current = UserBrokerAccount.objects.get(pk=account_id)
                self.assertEqual(current.get_access_token(), "first-completed-fixture")
                self.assertEqual(current.status, UserBrokerAccount.Status.CONNECTED)
                next_result, _ = self._connect_zerodha(user_id=f"ZD_GENERATION_{first}", account_id=account_id)
                self.assertEqual(next_result["status"], UserBrokerAccount.Status.CONNECTED)

    def test_legacy_bound_oauth_state_without_generation_reference_requires_fresh_login(self):
        account, _ = self._connect_zerodha(user_id="ZD_LEGACY_STATE")
        account_id = account["id"]
        pending = self.client.post(reverse("brokers:account-reconnect", args=[account_id]))
        self.assertEqual(pending.status_code, 200)
        state = pending.data["data"]["state"]
        key = f"{STATE_CACHE_PREFIX}{state}"
        legacy_payload = cache.get(key)
        legacy_payload.pop("session_reference")
        cache.set(key, legacy_payload, timeout=60)
        with patch("requests.Session.request") as request:
            stale = self.client.get(reverse("brokers:broker-callback"), {
                "state": state, "broker_code": "ZERODHA", "request_token": "fixture-code",
            })
        self.assertEqual(stale.status_code, 400)
        self.assertEqual(stale.data["error"]["code"], "BROKER_CREDENTIALS_CHANGED")
        request.assert_not_called()
        fresh, _ = self._connect_zerodha(user_id="ZD_LEGACY_STATE", account_id=account_id)
        self.assertEqual(fresh["status"], UserBrokerAccount.Status.CONNECTED)

    def test_in_flight_oauth_result_cannot_replace_fresh_sequential_reauthorization(self):
        account, _ = self._connect_zerodha(user_id="ZD_IN_FLIGHT_GENERATION")
        account_id = account["id"]
        pending = self.client.post(reverse("brokers:account-reconnect", args=[account_id]))
        self.assertEqual(pending.status_code, 200)
        state = pending.data["data"]["state"]

        def exchange(*args, **kwargs):
            fresh, _ = self._connect_zerodha(user_id="ZD_IN_FLIGHT_GENERATION", account_id=account_id)
            self.assertEqual(fresh["status"], UserBrokerAccount.Status.CONNECTED)
            return _mock_response(200, {"status": "success", "data": {
                "user_id": "ZD_IN_FLIGHT_GENERATION", "access_token": "retired-fixture-token",
            }})

        with patch("requests.Session.request", side_effect=exchange):
            delayed = self.client.get(reverse("brokers:broker-callback"), {
                "state": state, "broker_code": "ZERODHA", "request_token": "fixture-code",
            })
        self.assertEqual(delayed.status_code, 400)
        self.assertEqual(delayed.data["error"]["code"], "BROKER_CREDENTIALS_CHANGED")
        current = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(current.get_access_token(), "kite_access_tok_secret_value")
        self.assertEqual(current.status, UserBrokerAccount.Status.CONNECTED)

    def test_disconnect_during_callback_exchange_rejects_stale_result(self):
        account, _ = self._connect_zerodha(user_id="ZD_IN_FLIGHT")
        account_id = account["id"]
        start = self.client.post(reverse("brokers:account-reconnect", args=[account_id]))
        self.assertEqual(start.status_code, 200)
        state = start.data["data"]["state"]
        disconnect_url = reverse("brokers:account-detail", args=[account_id])

        def exchange(*args, **kwargs):
            if kwargs.get("method") == "DELETE":
                return _mock_response(200, {"status": "success", "data": True})
            self.assertEqual(self.client.delete(disconnect_url).status_code, 200)
            return _mock_response(200, {"status": "success", "data": {
                "user_id": "ZD_IN_FLIGHT", "access_token": "stale-test-token",
            }})

        with patch("requests.Session.request", side_effect=exchange):
            callback = self.client.get(reverse("brokers:broker-callback"), {
                "broker_code": "ZERODHA", "state": state, "request_token": "in-flight-request-token",
            })
        self.assertEqual(callback.status_code, 400)
        self.assertEqual(callback.data["error"]["code"], "BROKER_CREDENTIALS_CHANGED")
        saved = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(saved.status, UserBrokerAccount.Status.DISCONNECTED)
        self.assertFalse(saved.access_token_encrypted)

    def test_delayed_expired_funds_response_cannot_invalidate_new_session(self):
        account, _ = self._connect_zerodha(user_id="ZD_NEW_SESSION")
        account_id = account["id"]

        def request(*args, **kwargs):
            if kwargs.get("method") == "POST":
                return _mock_response(200, {"status": "success", "data": {
                    "user_id": "ZD_NEW_SESSION", "access_token": "new-test-token",
                }})
            start = self.client.post(reverse("brokers:account-reconnect", args=[account_id]))
            self.assertEqual(start.status_code, 200)
            callback = self.client.get(reverse("brokers:broker-callback"), {
                "broker_code": "ZERODHA", "state": start.data["data"]["state"],
                "request_token": "fresh-request-token",
            })
            self.assertEqual(callback.status_code, 200)
            return _mock_response(403, {"status": "error", "message": "Invalid session", "error_type": "TokenException"})

        with patch("requests.Session.request", side_effect=request):
            old_funds = self.client.get(reverse("brokers:account-funds", args=[account_id]))
        self.assertEqual(old_funds.status_code, 400)
        saved = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(saved.status, UserBrokerAccount.Status.CONNECTED)
        self.assertEqual(saved.get_access_token(), "new-test-token")
        self.assertTrue(BrokerAuthSession.objects.filter(
            user_broker_account=saved,
            authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
            token_reference=hashlib.sha256(b"new-test-token").hexdigest()[:24],
        ).exists())

    def test_delayed_expired_funds_response_cannot_change_disconnected_session(self):
        account, _ = self._connect_zerodha(user_id="ZD_DISCONNECTED_SESSION")
        account_id = account["id"]

        def request(*args, **kwargs):
            if kwargs.get("method") == "DELETE":
                return _mock_response(200, {"status": "success", "data": True})
            disconnect = self.client.delete(reverse("brokers:account-detail", args=[account_id]))
            self.assertEqual(disconnect.status_code, 200)
            return _mock_response(403, {"status": "error", "message": "Invalid session", "error_type": "TokenException"})

        with patch("requests.Session.request", side_effect=request):
            old_funds = self.client.get(reverse("brokers:account-funds", args=[account_id]))
        self.assertEqual(old_funds.status_code, 400)
        saved = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(saved.status, UserBrokerAccount.Status.DISCONNECTED)
        self.assertFalse(saved.access_token_encrypted)
        self.assertFalse(saved.is_connected)

    def test_local_expiry_cannot_overwrite_fresh_session_during_account_detail(self):
        account, _ = self._connect_zerodha(user_id="ZD_LOCAL_EXPIRY")
        account_id = account["id"]
        UserBrokerAccount.objects.filter(pk=account_id).update(
            token_expiry=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
        original = UserBrokerAccount.is_token_expired.fget
        injected = False

        def expired(instance):
            nonlocal injected
            result = original(instance)
            if result and not injected and instance.pk == account_id:
                injected = True
                fresh = UserBrokerAccount.objects.get(pk=account_id)
                fresh.mark_connected(access_token="fresh-test-session", refresh_token=None,
                                     expires_at=datetime.now(timezone.utc) + timedelta(hours=2))
                fresh.save()
            return result

        with patch.object(UserBrokerAccount, "is_token_expired", property(expired)):
            detail = self.client.get(reverse("brokers:account-detail", args=[account_id]))
        self.assertTrue(injected)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["data"]["status"], UserBrokerAccount.Status.CONNECTED)
        saved = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(saved.status, UserBrokerAccount.Status.CONNECTED)
        self.assertEqual(saved.get_access_token(), "fresh-test-session")

    def test_local_expiry_still_marks_current_session_and_auth_record_expired(self):
        account, _ = self._connect_zerodha(user_id="ZD_LATE_EXPIRY")
        account_id = account["id"]
        UserBrokerAccount.objects.filter(pk=account_id).update(
            token_expiry=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
        with patch("requests.Session.request") as request:
            detail = self.client.get(reverse("brokers:account-detail", args=[account_id]))
        self.assertEqual(detail.status_code, 200)
        request.assert_not_called()
        saved = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(saved.status, UserBrokerAccount.Status.RECONNECT_REQUIRED)
        self.assertFalse(BrokerAuthSession.objects.filter(
            user_broker_account=saved,
            authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
        ).exists())

    def _save_fresh_sync_generation(self, account_id):
        fresh = UserBrokerAccount.objects.get(pk=account_id)
        fresh.mark_connected(access_token="new-fixture-token", refresh_token=None,
                             expires_at=datetime.now(timezone.utc) + timedelta(hours=2))
        fresh.metadata = {"new_generation": True}
        fresh.mark_sync_success()
        fresh.save()
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        stock, _ = Instrument.objects.get_or_create(exchange=exchange, trading_symbol="AUDIT-FIXTURE")
        Holding.objects.create(user=self.user, user_broker_account=fresh, instrument=stock,
                               quantity=2, last_synced_at=datetime.now(timezone.utc))

    def test_stale_successful_sync_cannot_delete_fresh_generation_holdings(self):
        account, _ = self._connect_zerodha(user_id="ZD_STALE_SYNC")
        account_id = account["id"]
        adapter = MagicMock()
        adapter.get_profile.return_value = BrokerProfileData(client_id="ZD_STALE_SYNC", name="Old fixture")
        adapter.get_funds.return_value = FundsData(Decimal(0), Decimal(0), Decimal(0))
        adapter.get_holdings.return_value = []

        def positions():
            self._save_fresh_sync_generation(account_id)
            return {"net": [], "day": []}

        adapter.get_positions_breakdown.side_effect = positions
        with patch("apps.brokers.services.BrokerAdapterFactory.get_adapter_for_account", return_value=adapter):
            stale = self.client.post(reverse("brokers:account-sync", args=[account_id]))
        self.assertEqual(stale.status_code, 400)
        self.assertEqual(stale.data["error"]["code"], "BROKER_SYNC_SESSION_CHANGED")
        current = UserBrokerAccount.objects.get(pk=account_id)
        self.assertTrue(current.metadata["new_generation"])
        self.assertEqual(current.last_sync_status, UserBrokerAccount.SyncStatus.OK)
        self.assertEqual(Holding.objects.filter(user_broker_account=current).count(), 1)

    def test_stale_generic_broker_sync_failure_cannot_overwrite_new_session(self):
        account, _ = self._connect_zerodha(user_id="ZD_STALE_FAILURE")
        account_id = account["id"]
        adapter = MagicMock()

        def profile():
            self._save_fresh_sync_generation(account_id)
            raise BrokerIntegrationError(message="Fixture timeout")

        adapter.get_profile.side_effect = profile
        with patch("apps.brokers.services.BrokerAdapterFactory.get_adapter_for_account", return_value=adapter):
            stale = self.client.post(reverse("brokers:account-sync", args=[account_id]))
        self.assertEqual(stale.status_code, 502)
        current = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(current.last_sync_status, UserBrokerAccount.SyncStatus.OK)
        self.assertFalse(BrokerConnectionEvent.objects.filter(user_broker_account=current,
                         event_type=BrokerConnectionEvent.EventType.SYNC_FAILED).exists())

    def test_stale_generic_portfolio_sync_failure_cannot_overwrite_new_session(self):
        account, _ = self._connect_zerodha(user_id="ZD_PORTFOLIO_STALE")
        account_id = account["id"]
        adapter = MagicMock()

        def positions():
            self._save_fresh_sync_generation(account_id)
            raise BrokerIntegrationError(message="Fixture timeout")

        adapter.get_positions_breakdown.side_effect = positions
        with patch("apps.analytics.services.BrokerAdapterFactory.get_adapter_for_account", return_value=adapter):
            stale = self.client.post(reverse("portfolio:portfolio-sync"), {
                "user_broker_account_id": account_id,
            }, format="json")
        self.assertEqual(stale.status_code, 502)
        current = UserBrokerAccount.objects.get(pk=account_id)
        self.assertEqual(current.last_sync_status, UserBrokerAccount.SyncStatus.OK)
        self.assertFalse(BrokerConnectionEvent.objects.filter(user_broker_account=current,
                         event_type=BrokerConnectionEvent.EventType.SYNC_FAILED).exists())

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
        adapter = ZerodhaBrokerAdapter(
            client_id="ZD1",
            api_key=ZERODHA_TEST_SETTINGS["ZERODHA_API_KEY"],
            access_token="tok",
        )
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
        self.assertFalse(sync1.data["data"]["read_only"])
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
        no_hdr_cred = self.client.post(
            reverse("brokers:zerodha-credentials"),
            {"api_key": "org_a_key_1234", "api_secret": "org_a_secret_5678"},
            format="json",
        )
        self.assertEqual(no_hdr_cred.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(no_hdr_cred.data["error"]["code"], "ORGANIZATION_CONTEXT_REQUIRED")

        no_hdr = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA"},
            format="json",
        )
        self.assertEqual(no_hdr.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(no_hdr.data["error"]["code"], "ORGANIZATION_CONTEXT_REQUIRED")

        # Save credentials under Org A, initiate under Org A, reject mismatched callback under Org B
        saved_a = self._save_zerodha_credentials(
            api_key="org_a_key_1234",
            api_secret="org_a_secret_5678",
            account_alias="Alpha Kite",
            headers={"HTTP_X_ORGANIZATION_ID": str(org_a.id)},
        )
        # Org B cannot initiate OAuth using Org A's account_id
        bad_init_b = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": saved_a["id"]},
            format="json",
            HTTP_X_ORGANIZATION_ID=str(org_b.id),
        )
        self.assertEqual(bad_init_b.status_code, status.HTTP_404_NOT_FOUND)

        start_a = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": saved_a["id"], "account_alias": "Alpha Kite"},
            format="json",
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(start_a.status_code, status.HTTP_200_OK, start_a.data)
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
    # Full Trading & Quote Operations
    # ------------------------------------------------------------------
    def test_full_trading_and_quote_operations(self):
        account, _ = self._connect_zerodha(user_id="ZD_TRADING")
        acct_obj = UserBrokerAccount.objects.get(id=account["id"])
        adapter = BrokerAdapterFactory.get_adapter_for_account(acct_obj)

        order_req = OrderRequest(
            exchange="NSE",
            trading_symbol="SBIN",
            broker_instrument_token="779530",
            transaction_type="BUY",
            quantity=1,
            order_type="MARKET",
            product_type="CNC",
        )

        mock_resp_place = MagicMock()
        mock_resp_place.status_code = 200
        mock_resp_place.json.return_value = {
            "status": "success",
            "data": {"order_id": "210000000000000", "status": "COMPLETE", "filled_quantity": 1, "average_price": 500.0}
        }

        mock_resp_modify = MagicMock()
        mock_resp_modify.status_code = 200
        mock_resp_modify.json.return_value = {
            "status": "success",
            "data": {"order_id": "210000000000000", "status": "OPEN"}
        }

        mock_resp_cancel = MagicMock()
        mock_resp_cancel.status_code = 200
        mock_resp_cancel.json.return_value = {
            "status": "success",
            "data": {"order_id": "210000000000000"}
        }

        mock_resp_orders = MagicMock()
        mock_resp_orders.status_code = 200
        mock_resp_orders.json.return_value = {
            "status": "success",
            "data": [{"order_id": "210000000000000", "tradingsymbol": "SBIN", "status": "COMPLETE", "quantity": 1}]
        }

        mock_resp_trades = MagicMock()
        mock_resp_trades.status_code = 200
        mock_resp_trades.json.return_value = {
            "status": "success",
            "data": [{"order_id": "210000000000000", "trade_id": "1", "tradingsymbol": "SBIN", "fill_quantity": 1, "average_price": 500.0}]
        }

        mock_resp_quote = MagicMock()
        mock_resp_quote.status_code = 200
        mock_resp_quote.json.return_value = {
            "status": "success",
            "data": {"NSE:SBIN": {"last_price": 500.0, "last_trade_time": "2026-12-23 09:35:00+05:30", "ohlc": {"open": 490, "high": 510, "low": 485, "close": 495}, "volume": 1000}}
        }

        with patch("integrations.brokers.zerodha.route_is_enforced", return_value=False), patch("requests.Session.request", side_effect=[
            mock_resp_place,
            mock_resp_modify,
            mock_resp_cancel,
            mock_resp_orders,
            mock_resp_trades,
            mock_resp_quote,
        ]):
            order_resp = adapter.place_order(order_req)
            self.assertEqual(order_resp.broker_order_id, "210000000000000")
            self.assertEqual(order_resp.order_status, "COMPLETE")

            mod_resp = adapter.modify_order("210000000000000", {"quantity": 2})
            self.assertEqual(mod_resp.broker_order_id, "210000000000000")

            cancel_resp = adapter.cancel_order("210000000000000")
            self.assertEqual(cancel_resp.order_status, "CANCELLED")

            orders = adapter.get_order_book()
            self.assertEqual(len(orders), 1)
            self.assertEqual(orders[0].trading_symbol, "SBIN")

            trades = adapter.get_trade_book()
            self.assertEqual(len(trades), 1)
            self.assertEqual(trades[0].broker_trade_id, "1")

            quotes = adapter.get_quotes([{"exchange": "NSE", "trading_symbol": "SBIN"}])
            self.assertIn("SBIN", quotes)
            self.assertEqual(quotes["SBIN"].last_price, Decimal("500.0"))
            self.assertEqual(quotes["SBIN"].quote_timestamp.isoformat(), "2026-12-23T09:35:00+05:30")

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

    def test_configuration_validation_checks_all_settings_without_leaking_secrets(self):
        with override_settings(DEBUG=False, ZERODHA_REDIRECT_URL=""):
            valid, issues = ZerodhaBrokerAdapter.validate_configuration()
            self.assertFalse(valid)
            self.assertTrue(any("ZERODHA_REDIRECT_URL" in item for item in issues))
            res = self.client.post(
                reverse("brokers:broker-connect"),
                {"broker_code": "ZERODHA"},
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(res.data["error"]["code"], "BROKER_NOT_CONFIGURED")
            serialized = json.dumps(res.data)
            self.assertIn("ZERODHA_REDIRECT_URL", serialized)
            self.assertNotIn("kite_test_api_key_placeholder", serialized)
            self.assertNotIn("kite_test_api_secret_placeholder", serialized)

        with override_settings(
            DEBUG=False,
            ZERODHA_REDIRECT_URL="http://127.0.0.1:8000/api/v1/brokers/callback/relay/",
        ):
            valid, issues = ZerodhaBrokerAdapter.validate_configuration()
            self.assertFalse(valid)
            self.assertTrue(any("HTTPS" in item for item in issues))

        with override_settings(
            DEBUG=True,
            ZERODHA_REDIRECT_URL="http://127.0.0.1:8000/api/v1/brokers/callback/relay/",
        ):
            self.assertTrue(ZerodhaBrokerAdapter.is_configured())

        with override_settings(
            DEBUG=True,
            ZERODHA_REDIRECT_URL="http://evil.example.com/callback/",
        ):
            self.assertFalse(ZerodhaBrokerAdapter.is_configured())

        with override_settings(
            DEBUG=False,
            ZERODHA_REDIRECT_URL="wiseinvestor://broker-callback",
        ):
            self.assertTrue(ZerodhaBrokerAdapter.is_configured())

        with override_settings(
            DEBUG=False,
            ZERODHA_TIMEOUT_SECONDS="invalid",
            ZERODHA_RATE_LIMIT_RPS=0,
        ):
            valid, issues = ZerodhaBrokerAdapter.validate_configuration()
            self.assertFalse(valid)
            self.assertTrue(any("ZERODHA_TIMEOUT_SECONDS" in i for i in issues))
            self.assertTrue(any("ZERODHA_RATE_LIMIT_RPS" in i for i in issues))

    @override_settings(ZERODHA_RATE_LIMIT_RPS=4)
    def test_shared_api_key_rate_limiter_enforces_cross_user_limit_concurrently(self):
        client_user_1 = ZerodhaKiteClient(
            api_key=ZERODHA_TEST_SETTINGS["ZERODHA_API_KEY"],
            rate_limit_rps=4,
        )
        client_user_2 = ZerodhaKiteClient(
            api_key=ZERODHA_TEST_SETTINGS["ZERODHA_API_KEY"],
            rate_limit_rps=4,
        )
        work_items = [
            (client_user_1, "tok-user-1") if i % 2 == 0 else (client_user_2, "tok-user-2")
            for i in range(8)
        ]
        barrier = threading.Barrier(8)
        results: list[str] = []
        results_lock = threading.Lock()

        def _worker(c: ZerodhaKiteClient, tok: str):
            barrier.wait(timeout=5)
            try:
                c.get_profile(access_token=tok)
                with results_lock:
                    results.append("OK")
            except BrokerRateLimitError as exc:
                self.assertEqual(exc.code, "BROKER_RATE_LIMITED")
                self.assertNotIn(
                    ZERODHA_TEST_SETTINGS["ZERODHA_API_KEY"], exc.message
                )
                with results_lock:
                    results.append("RATE_LIMITED")

        with patch("integrations.brokers.rate_limit.time.time", return_value=1700000123.25):
            with patch(
                "requests.Session.request",
                return_value=_mock_response(
                    200,
                    {"status": "success", "data": {"user_id": "ZD100", "user_name": "Test"}},
                ),
            ) as mock_req:
                with ThreadPoolExecutor(max_workers=8) as pool:
                    futures = [pool.submit(_worker, c, tok) for c, tok in work_items]
                    for fut in futures:
                        fut.result(timeout=10)

        self.assertEqual(results.count("OK"), 4)
        self.assertEqual(results.count("RATE_LIMITED"), 4)
        self.assertEqual(mock_req.call_count, 4)

    def test_rate_limiter_redis_lua_path_and_enforcement_description(self):
        local_desc = describe_cache_enforcement()
        self.assertFalse(local_desc["is_distributed"])
        self.assertIn("LocMem", local_desc["enforcement_scope"])

        store: dict[str, int] = {}
        store_lock = threading.Lock()

        class _FakeRedisClient:
            def __init__(self):
                self.eval_calls = []

            def eval(self, script, numkeys, key, ttl_ms):
                self.eval_calls.append((numkeys, key, ttl_ms))
                with store_lock:
                    store[key] = store.get(key, 0) + 1
                    return store[key]

        fake_redis = _FakeRedisClient()

        class _FakeRawCache:
            def get_client(self, key, write=False):
                return fake_redis

        class _FakeRedisBackend:
            _cache = _FakeRawCache()

            @staticmethod
            def make_key(k):
                return f"wi:1:{k}"

        fake_backend = _FakeRedisBackend()
        with patch(
            "integrations.brokers.rate_limit.caches",
            {"default": fake_backend},
        ):
            redis_desc = describe_cache_enforcement()
            self.assertTrue(redis_desc["is_distributed"])
            self.assertIn("Redis", redis_desc["enforcement_scope"])

            limiter = SharedApiKeyRateLimiter(
                provider="ZERODHA",
                limit_per_window=2,
                window_seconds=1.0,
            )
            with patch(
                "integrations.brokers.rate_limit.time.time",
                return_value=1700000456.1,
            ):
                self.assertEqual(
                    limiter.acquire(api_key="shared_key_user_a"), 1
                )
                self.assertEqual(
                    limiter.acquire(api_key="shared_key_user_a"), 2
                )
                with self.assertRaises(BrokerRateLimitError):
                    limiter.acquire(api_key="shared_key_user_a")
            self.assertEqual(len(fake_redis.eval_calls), 3)

    def test_atomic_state_claim_and_overlapping_callback_prevention(self):
        state_token = "atomic-race-state-123"
        cache.set(f"{STATE_CACHE_PREFIX}{state_token}", {"user_id": self.user.id}, timeout=60)
        barrier = threading.Barrier(8)
        outcomes: list[bool] = []
        outcomes_lock = threading.Lock()

        def _claim():
            barrier.wait(timeout=5)
            ok = _claim_single_use_state(state_token)
            with outcomes_lock:
                outcomes.append(ok)

        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [pool.submit(_claim) for _ in range(8)]
            for f in futs:
                f.result(timeout=10)

        self.assertEqual(outcomes.count(True), 1)
        self.assertEqual(outcomes.count(False), 7)
        self.assertIsNone(cache.get(f"{STATE_CACHE_PREFIX}{state_token}"))

        # End-to-end callback claim check when state payload is re-read concurrently
        saved_race = self._save_zerodha_credentials(account_alias="Race Kite")
        init_res = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": saved_race["id"]},
            format="json",
        )
        self.assertEqual(init_res.status_code, status.HTTP_200_OK, init_res.data)
        real_state = init_res.data["data"]["state"]
        cached_payload = cache.get(f"{STATE_CACHE_PREFIX}{real_state}")
        self.assertIsNotNone(cached_payload)

        token_payload = {
            "status": "success",
            "data": {
                "user_id": "ZD-RACE-1",
                "user_name": "Race Check",
                "access_token": "secret_zd_tok_race",
                "exchanges": ["NSE"],
                "products": ["CNC"],
                "order_types": ["MARKET"],
            },
        }
        with patch(
            "requests.Session.request",
            return_value=_mock_response(200, token_payload),
        ) as mock_req:
            account = complete_broker_callback(
                user=self.user,
                broker_code="ZERODHA",
                state=real_state,
                request_token="req_race_1",
            )
            self.assertEqual(account.broker_client_id, "ZD-RACE-1")
            self.assertEqual(mock_req.call_count, 1)

            # Simulate an overlapping thread that had already read state_payload before deletion
            cache.set(f"{STATE_CACHE_PREFIX}{real_state}", cached_payload, timeout=60)
            with self.assertRaises(Exception) as ctx:
                complete_broker_callback(
                    user=self.user,
                    broker_code="ZERODHA",
                    state=real_state,
                    request_token="req_race_1",
                )
            self.assertEqual(getattr(ctx.exception, "code", ""), "INVALID_BROKER_STATE")
            self.assertEqual(mock_req.call_count, 1)
        self.assertEqual(
            UserBrokerAccount.objects.filter(user=self.user, broker=self.zerodha_broker).count(),
            1,
        )

    def test_sensitive_tokens_and_checksum_sanitized_in_errors_and_logs(self):
        client = ZerodhaKiteClient(
            api_key=ZERODHA_TEST_SETTINGS["ZERODHA_API_KEY"],
            api_secret=ZERODHA_TEST_SETTINGS["ZERODHA_API_SECRET"],
        )
        token_expired_echo = {
            "status": "error",
            "error_type": "TokenException",
            "message": "access_token=live_secret_token_999",
        }
        with patch("requests.Session.request", return_value=_mock_response(403, token_expired_echo)):
            with self.assertRaises(BrokerSessionExpiredError) as ctx403:
                client.get_profile(access_token="live_secret_token_999")
        self.assertNotIn("live_secret_token_999", ctx403.exception.message)

        secret_echo = {
            "status": "error",
            "error_type": "GeneralException",
            "message": (
                "access_token=live_secret_token_999 "
                "request_token=req_secret_888 checksum=deadbeef1234 "
                f"api_key={ZERODHA_TEST_SETTINGS['ZERODHA_API_KEY']} "
                f"api_secret={ZERODHA_TEST_SETTINGS['ZERODHA_API_SECRET']}"
            ),
        }
        with self.assertLogs("integrations.brokers.zerodha_client", level="WARNING") as captured_logs:
            with patch("requests.Session.request", return_value=_mock_response(500, secret_echo)):
                with self.assertRaises(BrokerIntegrationError) as ctx500:
                    client.get_profile(access_token="live_secret_token_999")
        self.assertNotIn("live_secret_token_999", ctx500.exception.message)
        self.assertNotIn("req_secret_888", ctx500.exception.message)
        self.assertNotIn("deadbeef1234", ctx500.exception.message)
        self.assertNotIn(ZERODHA_TEST_SETTINGS["ZERODHA_API_KEY"], ctx500.exception.message)
        self.assertNotIn(ZERODHA_TEST_SETTINGS["ZERODHA_API_SECRET"], ctx500.exception.message)
        self.assertEqual(
            ctx500.exception.message,
            "access_token=REDACTED request_token=REDACTED checksum=REDACTED "
            "api_key=REDACTED api_secret=REDACTED",
        )
        joined_logs = "\n".join(captured_logs.output)
        self.assertNotIn("live_secret_token_999", joined_logs)
        self.assertNotIn("req_secret_888", joined_logs)
        self.assertNotIn("deadbeef1234", joined_logs)

    def test_sensitive_data_log_filter_redacts_urls_headers_and_tracebacks(self):
        fake_request_token = "filter_request_secret_31"
        fake_header_token = "filter_header_secret_32"
        record = logging.LogRecord(
            name="test.sensitive",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg=(
                "GET /callback/?ReQuEsT_ToKeN=%s&page=4 status=503\n"
                "X-Refresh-Token: %s"
            ),
            args=(fake_request_token, fake_header_token),
            exc_info=None,
        )
        SensitiveDataLogFilter().filter(record)
        captured = record.getMessage()

        self.assertNotIn(fake_request_token, captured)
        self.assertNotIn(fake_header_token, captured)
        self.assertIn("/callback/", captured)
        self.assertIn("page=4", captured)
        self.assertIn("status=503", captured)
        self.assertIn("X-Refresh-Token: REDACTED", captured)

    def test_callback_exception_log_redacts_callback_and_header_secrets(self):
        request_token = "callback_exception_request_41"
        state = "callback_exception_state_42"
        header_token = "callback_exception_header_43"
        self.client.raise_request_exception = False

        with patch(
            "apps.brokers.views.services.complete_broker_callback",
            side_effect=RuntimeError(
                "callback diagnostics "
                f"request_token={request_token} state={state} {header_token}"
            ),
        ):
            with self.assertLogs("common.exceptions", level="ERROR") as captured_logs:
                response = self.client.get(
                    reverse("brokers:broker-callback"),
                    {
                        "broker_code": "ZERODHA",
                        "request_token": request_token,
                        "state": state,
                    },
                    HTTP_X_ACCESS_TOKEN=header_token,
                )

        output = "\n".join(captured_logs.output)
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        for secret in (request_token, state, header_token):
            self.assertNotIn(secret, output)
        self.assertIn("RuntimeError", output)
        self.assertIn("callback diagnostics", output)
        self.assertIn("views.py", output)
        self.assertIn("self._complete", output)

    def test_credential_setup_exception_log_redacts_request_body_values(self):
        api_key = "credential_body_api_key_secret_51"
        api_secret = "credential_body_api_secret_52"
        self.client.raise_request_exception = False

        with patch(
            "apps.brokers.views.services.save_zerodha_credentials",
            side_effect=RuntimeError(
                f"credential setup diagnostics {api_key} {api_secret}"
            ),
        ):
            with self.assertLogs("common.exceptions", level="ERROR") as captured_logs:
                response = self.client.post(
                    reverse("brokers:zerodha-credentials"),
                    {
                        "api_key": api_key,
                        "api_secret": api_secret,
                        "account_alias": "Primary Kite",
                    },
                    format="json",
                )

        output = "\n".join(captured_logs.output)
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertNotIn(api_key, output)
        self.assertNotIn(api_secret, output)
        self.assertIn("RuntimeError", output)
        self.assertIn("credential setup diagnostics", output)
        self.assertIn("views.py", output)
        self.assertIn("self._save", output)

    def test_callback_token_exchange_error_log_keeps_diagnostics_and_redacts_values(self):
        api_key = "exchange_api_key_secret_61"
        api_secret = "exchange_api_secret_62"
        request_token = "exchange_request_token_secret_63"
        access_token = "exchange_access_token_secret_64"
        saved = self._save_zerodha_credentials(
            api_key=api_key,
            api_secret=api_secret,
        )
        start = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": saved["id"]},
            format="json",
        )
        self.assertEqual(start.status_code, status.HTTP_200_OK, start.data)
        state = start.data["data"]["state"]
        exchange_error = {
            "status": "error",
            "error_type": "GeneralException",
            "message": (
                "provider diagnostic "
                f"request_token={request_token} access_token={access_token} "
                f"api_key={api_key} api_secret={api_secret}"
            ),
        }

        with self.assertLogs(
            "integrations.brokers.zerodha_client", level="WARNING"
        ) as captured_logs:
            with patch(
                "requests.Session.request",
                return_value=_mock_response(500, exchange_error),
            ):
                response = self.client.get(
                    reverse("brokers:broker-callback"),
                    {
                        "broker_code": "ZERODHA",
                        "state": state,
                        "request_token": request_token,
                    },
                )

        output = "\n".join(captured_logs.output)
        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        for secret in (api_key, api_secret, request_token, access_token):
            self.assertNotIn(secret, output)
        self.assertIn("POST /session/token", output)
        self.assertIn("http=500", output)
        self.assertIn("GeneralException", output)

    def test_zerodha_callback_restores_removed_link_from_pending_setup(self):
        org = Organization.objects.create(name="Return Workspace", slug="return-kite", code="RETURNKITE")
        role = Role.objects.get(role_name=Role.RoleName.USER)
        OrganizationMembership.objects.create(organization=org, user=self.user, role=role)
        headers = {"HTTP_X_ORGANIZATION_ID": str(org.pk)}
        pending_info = self._save_zerodha_credentials(headers=headers)
        pending = UserBrokerAccount.objects.get(pk=pending_info["id"])
        old = UserBrokerAccount.objects.create(
            user=self.user, broker=self.zerodha_broker,
            organization=org, broker_client_id="ZD-REMOVED",
            status=UserBrokerAccount.Status.DISCONNECTED,
            last_authenticated_at=datetime.now(timezone.utc) - timedelta(days=2),
            metadata={UserBrokerAccount.REMOVED_CONNECTION_KEY: True, "history_marker": "keep"},
        )
        previous_version = old.credential_version
        result, mock_request = self._connect_zerodha(user_id="ZD-REMOVED", account_id=pending.pk, headers=headers)
        mock_request.assert_called_once()
        self.assertEqual(result["id"], old.pk)
        old.refresh_from_db()
        pending.refresh_from_db()
        self.assertEqual(old.status, UserBrokerAccount.Status.CONNECTED)
        self.assertTrue(old.has_credentials)
        self.assertFalse(old.is_removed_from_connections)
        self.assertEqual(old.credential_version, previous_version + 1)
        self.assertEqual(old.metadata["history_marker"], "keep")
        self.assertTrue(pending.is_removed_from_connections)
        self.assertFalse(pending.has_credentials)
        self.assertTrue(BrokerAuthSession.objects.filter(user_broker_account=old).exists())
        self.assertFalse(BrokerAuthSession.objects.filter(user_broker_account=pending).exists())
        self.assertEqual(BrokerOrder.objects.count(), 0)

    def test_zerodha_pending_restore_never_takes_active_or_other_workspace_link(self):
        org = Organization.objects.create(name="Current Workspace", slug="current-kite", code="CURRENTKITE")
        other = Organization.objects.create(name="Other Workspace", slug="other-kite", code="OTHERKITE")
        role = Role.objects.get(role_name=Role.RoleName.USER)
        for scope in (org, other):
            OrganizationMembership.objects.create(organization=scope, user=self.user, role=role)
        headers = {"HTTP_X_ORGANIZATION_ID": str(org.pk)}
        pending_info = self._save_zerodha_credentials(headers=headers)
        pending = UserBrokerAccount.objects.get(pk=pending_info["id"])
        for client_id, scope, old_status in (
            ("ZD-ACTIVE", org, UserBrokerAccount.Status.CONNECTED),
            ("ZD-ELSEWHERE", other, UserBrokerAccount.Status.DISCONNECTED),
        ):
            with self.subTest(client_id=client_id):
                old = UserBrokerAccount.objects.create(
                    user=self.user, broker=self.zerodha_broker, organization=scope,
                    broker_client_id=client_id, status=old_status,
                    is_connected=(old_status == UserBrokerAccount.Status.CONNECTED),
                    metadata={UserBrokerAccount.REMOVED_CONNECTION_KEY: True},
                )
                start = self.client.post(
                    reverse("brokers:broker-connect"),
                    {"broker_code": "ZERODHA", "account_id": pending.pk}, format="json", **headers,
                )
                self.assertEqual(start.status_code, 200, start.data)
                with patch("requests.Session.request") as mock_request:
                    mock_request.return_value = _mock_response(200, {"status": "success", "data": {
                        "user_id": client_id, "access_token": "fixture-not-a-real-token",
                    }})
                    callback = self.client.get(reverse("brokers:broker-callback"), {
                        "broker_code": "ZERODHA", "state": start.data["data"]["state"],
                        "request_token": "fixture-new-authorization",
                    }, **headers)
                self.assertEqual(callback.status_code, 400, callback.data)
                self.assertEqual(callback.data["error"]["code"], "DUPLICATE_BROKER_ACCOUNT")
                old.refresh_from_db()
                pending.refresh_from_db()
                self.assertEqual(old.status, old_status)
                self.assertEqual(pending.status, UserBrokerAccount.Status.PENDING)
                self.assertTrue(pending.has_credentials)
                self.assertFalse(BrokerAuthSession.objects.filter(user_broker_account=old).exists())

    def test_callback_relay_view_renders_no_store_html_and_callback_requires_auth(self):
        anon = APIClient()
        unauth_cb = anon.get(
            reverse("brokers:broker-callback"),
            {"request_token": "req_unauth", "state": "st_unauth"},
        )
        self.assertIn(
            unauth_cb.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

        with patch("requests.Session.request") as mock_req:
            relay_ok = anon.get(
                reverse("brokers:broker-callback-relay"),
                {
                    "status": "success",
                    "request_token": "req_relay_ok_123",
                    "state": "st_relay_456",
                },
            )
            mock_req.assert_not_called()
        self.assertEqual(relay_ok.status_code, status.HTTP_200_OK)
        self.assertIn("no-store", relay_ok["Cache-Control"])
        self.assertEqual(relay_ok["Referrer-Policy"], "no-referrer")
        self.assertEqual(relay_ok["X-Content-Type-Options"], "nosniff")
        self.assertEqual(relay_ok["X-Frame-Options"], "DENY")
        body = relay_ok.content.decode("utf-8")
        self.assertNotIn("wiseinvestor://", body)
        self.assertIn("req_relay_ok_123", body)
        self.assertIn("st_relay_456", body)
        self.assertIn("READY", body)
        self.assertEqual(body.count('data-copy-target="wi-callback-url"'), 1)
        self.assertEqual(body.count("window.close()"), 1)
        click_handler = body.split("getElementById('wi-return').addEventListener('click'", 1)[1].split(
            "document.querySelectorAll('[data-copy-target]')", 1
        )[0]
        self.assertIn("window.close()", click_handler)
        self.assertNotIn("window.open(", body)
        self.assertNotIn('target="_blank"', body)

        relay_cancel = anon.get(
            reverse("brokers:broker-callback-relay"),
            {
                "status": "cancelled",
                "action": "cancel",
                "error_description": "<script>alert(1)</script>",
            },
        )
        self.assertEqual(relay_cancel.status_code, status.HTTP_200_OK)
        cancel_body = relay_cancel.content.decode("utf-8")
        self.assertIn("CANCELLED", cancel_body)
        self.assertNotIn("<script>alert(1)</script>", cancel_body)
        self.assertEqual(UserBrokerAccount.objects.count(), 0)

    def test_callback_relay_back_button_keeps_original_tab(self):
        relay = APIClient().get(
            reverse("brokers:broker-callback-relay"),
            {"status": "cancelled", "return_to": "https://untrusted.example/"},
        )
        self.assertContains(relay, 'type="button" id="wi-return" class="btn">Back to WiseInvestor')
        self.assertContains(relay, "switch to your original WiseInvestor tab")
        self.assertNotContains(relay, "untrusted.example")
        self.assertNotContains(relay, 'href="http://localhost:65315/"')
        self.assertContains(relay, "#78dace")

    def test_readiness_and_activate_catalog_management_commands(self):
        from io import StringIO

        out = StringIO()
        call_command("check_zerodha_readiness", "--strict", stdout=out)
        report = out.getvalue()
        self.assertIn("/api/v1/brokers/callback/", report)
        self.assertIn("/api/v1/brokers/callback/relay/", report)
        self.assertNotIn("kite_test_api_key_placeholder", report)
        self.assertNotIn("kite_test_api_secret_placeholder", report)

        self.zerodha_broker.is_active = False
        self.zerodha_broker.save(update_fields=["is_active"])

        # Dry run must not mutate DB
        dry_out = StringIO()
        call_command("activate_zerodha_catalog", stdout=dry_out)
        self.zerodha_broker.refresh_from_db()
        self.assertFalse(self.zerodha_broker.is_active)
        self.assertIn("Dry-run complete", dry_out.getvalue())

        with self.assertRaises(CommandError):
            call_command("check_zerodha_readiness", "--strict", stdout=StringIO())

        # Apply activates ZERODHA safely without duplicates or affecting other brokers
        apply_out = StringIO()
        call_command("activate_zerodha_catalog", "--apply", stdout=apply_out)
        self.zerodha_broker.refresh_from_db()
        self.assertTrue(self.zerodha_broker.is_active)
        self.assertFalse(self.zerodha_broker.supports_orders)
        self.assertEqual(
            Broker.objects.filter(broker_code="ZERODHA", organization__isnull=True).count(),
            1,
        )
        self.mock_broker.refresh_from_db()
        self.assertTrue(self.mock_broker.is_active)
        for inactive_code in ("ANGELONE", "UPSTOX"):
            b = Broker.objects.get(broker_code=inactive_code, organization__isnull=True)
            self.assertFalse(b.is_active)
        call_command("check_zerodha_readiness", "--strict", stdout=StringIO())

    # ------------------------------------------------------------------
    # Per-User Credentials, Trusted Callback URL & Cross-User Isolation
    # ------------------------------------------------------------------
    def test_per_user_credentials_setup_masking_replacement_and_no_global_fallback(self):
        with override_settings(ZERODHA_API_KEY="global_env_key_should_not_be_used", ZERODHA_API_SECRET="global_env_secret_should_not_be_used"):
            setup_res = self.client.get(reverse("brokers:zerodha-setup"))
            self.assertEqual(setup_res.status_code, status.HTTP_200_OK, setup_res.data)
            setup_data = setup_res.data["data"]
            self.assertTrue(setup_data["callback_url_configured"])
            self.assertEqual(setup_data["callback_url"], ZERODHA_TEST_SETTINGS["ZERODHA_REDIRECT_URL"])
            self.assertEqual(setup_data["developer_portal_url"], "https://developers.kite.trade/")
            self.assertEqual(setup_data["accounts"], [])

            # Connecting without per-user credentials must NOT fall back to global env
            no_cred = self.client.post(
                reverse("brokers:broker-connect"),
                {"broker_code": "ZERODHA"},
                format="json",
            )
            self.assertEqual(no_cred.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(no_cred.data["error"]["code"], "BROKER_CREDENTIALS_REQUIRED")

            user_key = "kite_user_alpha_key_9876"
            user_secret = "kite_user_alpha_secret_4321"
            save_res = self.client.post(
                reverse("brokers:zerodha-credentials"),
                {
                    "api_key": user_key,
                    "api_secret": user_secret,
                    "account_alias": "My Personal Kite",
                },
                format="json",
            )
            self.assertEqual(save_res.status_code, status.HTTP_200_OK, save_res.data)
            saved_acct = save_res.data["data"]["account"]
            self.assertTrue(saved_acct["has_credentials"])
            self.assertEqual(saved_acct["credential_version"], 1)
            self.assertEqual(saved_acct["masked_api_key"], "kit****876")
            self.assertNotIn(user_key, json.dumps(save_res.data))
            self.assertNotIn(user_secret, json.dumps(save_res.data))

            acct_obj = UserBrokerAccount.objects.get(id=saved_acct["id"])
            self.assertNotIn(user_key, acct_obj.api_key_encrypted)
            self.assertNotIn(user_secret, acct_obj.api_secret_encrypted)
            self.assertEqual(acct_obj.get_api_key(), user_key)
            self.assertEqual(acct_obj.get_api_secret(), user_secret)

            connected, mock_req = self._connect_zerodha(
                user_id="ZD_OWN_1",
                request_token="req_own_1",
                account_id=acct_obj.id,
            )
            self.assertEqual(connected["status"], UserBrokerAccount.Status.CONNECTED)
            expected_checksum = hashlib.sha256(
                f"{user_key}req_own_1{user_secret}".encode("utf-8")
            ).hexdigest()
            self.assertEqual(
                mock_req.call_args.kwargs["data"],
                {
                    "api_key": user_key,
                    "request_token": "req_own_1",
                    "checksum": expected_checksum,
                },
            )

            # Replacing credentials increments credential_version, wipes old access token, resets to PENDING
            new_key = "kite_user_beta_key_5555"
            new_secret = "kite_user_beta_secret_9999"
            rep_res = self.client.put(
                reverse("brokers:account-credentials", args=[acct_obj.id]),
                {
                    "api_key": new_key,
                    "api_secret": new_secret,
                    "account_alias": "Rotated Kite",
                },
                format="json",
            )
            self.assertEqual(rep_res.status_code, status.HTTP_200_OK, rep_res.data)
            rep_acct = rep_res.data["data"]["account"]
            self.assertEqual(rep_acct["credential_version"], 2)
            self.assertEqual(rep_acct["status"], UserBrokerAccount.Status.PENDING)
            self.assertNotIn(new_key, json.dumps(rep_res.data))
            self.assertNotIn(new_secret, json.dumps(rep_res.data))

            acct_obj.refresh_from_db()
            self.assertEqual(acct_obj.access_token_encrypted, "")
            self.assertEqual(acct_obj.get_api_key(), new_key)
            self.assertEqual(acct_obj.get_api_secret(), new_secret)
            self.assertTrue(
                BrokerConnectionEvent.objects.filter(
                    user_broker_account=acct_obj,
                    event_type=BrokerConnectionEvent.EventType.CREDENTIALS_UPDATED,
                ).exists()
            )

    def test_zerodha_credential_preservation_and_partial_replacement(self):
        # 1. First-time setup still rejects blank API Key or blank API Secret
        blank_new = self.client.post(
            reverse("brokers:zerodha-credentials"),
            {"api_key": "", "api_secret": "", "account_alias": "Empty Setup"},
            format="json",
        )
        self.assertEqual(blank_new.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(blank_new.data["error"]["code"], "INVALID_BROKER_CREDENTIALS")

        blank_secret_new = self.client.post(
            reverse("brokers:zerodha-credentials"),
            {"api_key": "first_key_1234", "api_secret": ""},
            format="json",
        )
        self.assertEqual(blank_secret_new.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            blank_secret_new.data["error"]["code"], "INVALID_BROKER_CREDENTIALS"
        )

        # 2. Connect account with valid credentials so it has an active session + tokens
        initial_key = "preserve_key_1111"
        initial_secret = "preserve_secret_2222"
        connected, _ = self._connect_zerodha(
            user_id="ZD_PRESERVE",
            request_token="req_preserve",
            account_alias="Original Alias",
            api_key=initial_key,
            api_secret=initial_secret,
        )
        acct_obj = UserBrokerAccount.objects.get(id=connected["id"])
        self.assertEqual(acct_obj.credential_version, 1)
        self.assertEqual(acct_obj.status, UserBrokerAccount.Status.CONNECTED)

        # 3. Updating broker details with blank api_key and api_secret preserves both & keeps active session
        preserve_res = self.client.put(
            reverse("brokers:account-credentials", args=[acct_obj.id]),
            {"account_alias": "Renamed Desk", "api_key": "", "api_secret": ""},
            format="json",
        )
        self.assertEqual(preserve_res.status_code, status.HTTP_200_OK, preserve_res.data)
        self.assertTrue(preserve_res.data["data"]["credentials_preserved"])
        preserved_acct = preserve_res.data["data"]["account"]
        self.assertEqual(preserved_acct["account_alias"], "Renamed Desk")
        self.assertEqual(preserved_acct["credential_version"], 1)
        self.assertEqual(preserved_acct["status"], UserBrokerAccount.Status.CONNECTED)
        self.assertNotIn(initial_key, json.dumps(preserve_res.data))
        self.assertNotIn(initial_secret, json.dumps(preserve_res.data))

        acct_obj.refresh_from_db()
        self.assertEqual(acct_obj.get_api_key(), initial_key)
        self.assertEqual(acct_obj.get_api_secret(), initial_secret)
        self.assertEqual(acct_obj.get_access_token(), "kite_access_tok_secret_value")
        self.assertTrue(
            BrokerConnectionEvent.objects.filter(
                user_broker_account=acct_obj,
                event_type=BrokerConnectionEvent.EventType.SETTINGS_UPDATED,
            ).exists()
        )

        # 4. Replacing only api_key (with blank api_secret) preserves existing api_secret,
        # bumps credential_version, and invalidates active tokens/session.
        rotated_key = "preserve_key_3333"
        key_only_res = self.client.put(
            reverse("brokers:account-credentials", args=[acct_obj.id]),
            {"api_key": rotated_key, "api_secret": ""},
            format="json",
        )
        self.assertEqual(key_only_res.status_code, status.HTTP_200_OK, key_only_res.data)
        self.assertFalse(key_only_res.data["data"]["credentials_preserved"])
        self.assertEqual(key_only_res.data["data"]["account"]["credential_version"], 2)
        self.assertEqual(
            key_only_res.data["data"]["account"]["status"],
            UserBrokerAccount.Status.PENDING,
        )
        self.assertNotIn(rotated_key, json.dumps(key_only_res.data))
        self.assertNotIn(initial_secret, json.dumps(key_only_res.data))

        acct_obj.refresh_from_db()
        self.assertEqual(acct_obj.get_api_key(), rotated_key)
        self.assertEqual(acct_obj.get_api_secret(), initial_secret)
        self.assertEqual(acct_obj.access_token_encrypted, "")

        # 5. Replacing only api_secret (with omitted api_key) preserves rotated_key
        rotated_secret = "preserve_secret_4444"
        secret_only_res = self.client.patch(
            reverse("brokers:account-credentials", args=[acct_obj.id]),
            {"api_secret": rotated_secret},
            format="json",
        )
        self.assertEqual(
            secret_only_res.status_code, status.HTTP_200_OK, secret_only_res.data
        )
        self.assertFalse(secret_only_res.data["data"]["credentials_preserved"])
        self.assertEqual(
            secret_only_res.data["data"]["account"]["credential_version"], 3
        )
        self.assertNotIn(rotated_key, json.dumps(secret_only_res.data))
        self.assertNotIn(rotated_secret, json.dumps(secret_only_res.data))

        acct_obj.refresh_from_db()
        self.assertEqual(acct_obj.get_api_key(), rotated_key)
        self.assertEqual(acct_obj.get_api_secret(), rotated_secret)

    def test_mid_oauth_credential_substitution_and_cross_user_isolation(self):
        saved = self._save_zerodha_credentials(
            api_key="kite_user1_k1_abcd",
            api_secret="kite_user1_s1_efgh",
        )
        start = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": saved["id"]},
            format="json",
        )
        self.assertEqual(start.status_code, status.HTTP_200_OK)
        state = start.data["data"]["state"]

        # Another user cannot read, overwrite, initiate OAuth, or complete callback for user 1
        other = User.objects.create_user(
            email="other-zd-user@wiseinvestor.in",
            password="StrongPassword!123",
            is_verified=True,
            is_active=True,
        )
        assign_role(other, Role.RoleName.USER)
        other_client = APIClient()
        other_client.force_authenticate(user=other)

        other_setup = other_client.get(
            reverse("brokers:zerodha-setup"), {"account_id": saved["id"]}
        )
        self.assertEqual(other_setup.status_code, status.HTTP_404_NOT_FOUND)

        other_overwrite = other_client.put(
            reverse("brokers:account-credentials", args=[saved["id"]]),
            {"api_key": "hijack_key_1234", "api_secret": "hijack_sec_5678"},
            format="json",
        )
        self.assertEqual(other_overwrite.status_code, status.HTTP_404_NOT_FOUND)

        other_connect = other_client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": saved["id"]},
            format="json",
        )
        self.assertEqual(other_connect.status_code, status.HTTP_404_NOT_FOUND)

        other_cb = other_client.get(
            reverse("brokers:broker-callback"),
            {"broker_code": "ZERODHA", "state": state, "request_token": "req_hijack"},
        )
        self.assertEqual(other_cb.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(other_cb.data["error"]["code"], "BROKER_STATE_MISMATCH")

        # Substituting credentials mid-handshake invalidates the pending OAuth state cleanly
        self.client.put(
            reverse("brokers:account-credentials", args=[saved["id"]]),
            {"api_key": "kite_user1_k2_wxyz", "api_secret": "kite_user1_s2_uvwx"},
            format="json",
        )
        with patch("requests.Session.request") as mock_req:
            substituted_cb = self.client.get(
                reverse("brokers:broker-callback"),
                {"broker_code": "ZERODHA", "state": state, "request_token": "req_stale"},
            )
            mock_req.assert_not_called()
        self.assertEqual(substituted_cb.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(substituted_cb.data["error"]["code"], "BROKER_CREDENTIALS_CHANGED")

    def test_trusted_callback_url_generation_and_untrusted_override_prevention(self):
        # 1. Uses PUBLIC_BASE_URL + relay path when ZERODHA_REDIRECT_URL is unset
        with override_settings(
            DEBUG=False,
            ZERODHA_REDIRECT_URL="",
            PUBLIC_BASE_URL="https://api.wiseinvestor.example",
            ALLOWED_HOSTS=["evil.example.com", "testserver"],
        ):
            res = self.client.get(
                reverse("brokers:zerodha-setup"),
                {"callback_url": "https://evil.example.com/steal"},
                HTTP_HOST="evil.example.com",
            )
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertTrue(res.data["data"]["callback_url_configured"])
            self.assertEqual(
                res.data["data"]["callback_url"],
                "https://api.wiseinvestor.example/api/v1/brokers/callback/relay/",
            )

        # 2. Fails closed in non-debug mode when neither ZERODHA_REDIRECT_URL nor PUBLIC_BASE_URL is configured
        with override_settings(DEBUG=False, ZERODHA_REDIRECT_URL="", PUBLIC_BASE_URL=""):
            res = self.client.get(reverse("brokers:zerodha-setup"))
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertFalse(res.data["data"]["callback_url_configured"])
            self.assertEqual(res.data["data"]["callback_url"], "")
            self.assertTrue(res.data["data"]["callback_url_error"])

        # 3. Debug loopback request derives local relay callback when unset
        with override_settings(
            DEBUG=True,
            ZERODHA_REDIRECT_URL="",
            PUBLIC_BASE_URL="",
            ALLOWED_HOSTS=["127.0.0.1", "localhost", "testserver"],
        ):
            res = self.client.get(
                reverse("brokers:zerodha-setup"),
                HTTP_HOST="127.0.0.1:8000",
            )
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertTrue(res.data["data"]["callback_url_configured"])
            self.assertEqual(
                res.data["data"]["callback_url"],
                "http://127.0.0.1:8000/api/v1/brokers/callback/relay/",
            )

    def test_oauth_callback_failure_comprehensive_audit_and_security(self):
        account, connect_data = self._connect_zerodha(user_id="ZD_CB_AUDIT")

        # 1. Expired / Invalid state
        res = self.client.get(
            reverse("brokers:broker-callback"),
            {"broker_code": "ZERODHA", "state": "nonexistent_state_token", "request_token": "req_123"},
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["error"]["code"], "INVALID_BROKER_STATE")
        event = BrokerConnectionEvent.objects.filter(
            event_type=BrokerConnectionEvent.EventType.CALLBACK_FAILED
        ).order_by("-created_at").first()
        self.assertIsNotNone(event)
        self.assertEqual(event.detail.get("failure_code"), "INVALID_BROKER_STATE")

        # 2. Replayed state
        init_res = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": account["id"]},
            format="json",
        )
        fresh_state = init_res.data["data"]["state"]
        with patch("requests.Session.request") as mock_req:
            mock_req.return_value = _mock_response(
                200,
                {
                    "status": "success",
                    "data": {
                        "user_id": "ZD_CB_AUDIT",
                        "access_token": "acc_tok_valid",
                        "refresh_token": "ref_tok_valid",
                        "login_time": datetime.now(timezone.utc).isoformat(),
                    },
                },
            )
            cb1 = self.client.get(
                reverse("brokers:broker-callback"),
                {"broker_code": "ZERODHA", "state": fresh_state, "request_token": "req_valid"},
            )
        self.assertEqual(cb1.status_code, status.HTTP_200_OK)

        # Replay same state -> fails without calling provider
        with patch("requests.Session.request") as mock_req:
            cb_replay = self.client.get(
                reverse("brokers:broker-callback"),
                {"broker_code": "ZERODHA", "state": fresh_state, "request_token": "req_replay"},
            )
            mock_req.assert_not_called()
        self.assertEqual(cb_replay.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(cb_replay.data["error"]["code"], "INVALID_BROKER_STATE")

        # 3. Cross-user callback state
        other_user = User.objects.create_user(email="other_cb@example.com")
        assign_role(other_user, Role.RoleName.USER)
        other_client = APIClient()
        other_client.force_authenticate(user=other_user)

        init_res2 = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "ZERODHA", "account_id": account["id"]},
            format="json",
        )
        user_state = init_res2.data["data"]["state"]

        with patch("requests.Session.request") as mock_req:
            cross_cb = other_client.get(
                reverse("brokers:broker-callback"),
                {"broker_code": "ZERODHA", "state": user_state, "request_token": "req_cross"},
            )
            mock_req.assert_not_called()
        self.assertEqual(cross_cb.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(cross_cb.data["error"]["code"], "PERMISSION_DENIED")

    def test_portfolio_reconciliation_comprehensive(self):
        account_data, _ = self._connect_zerodha(user_id="ZD_RECON")
        account_obj = UserBrokerAccount.objects.get(id=account_data["id"])

        margins_payload = {
            "status": "success",
            "data": {
                "equity": {
                    "enabled": True,
                    "net": 100000.0,
                    "available": {"cash": 100000.0, "live_balance": 100000.0, "collateral": 0},
                    "utilised": {"debits": 0},
                }
            },
        }
        profile_payload = {
            "status": "success",
            "data": {
                "user_id": "ZD_RECON",
                "user_name": "Recon User",
                "email": "recon@example.com",
                "broker": "ZERODHA",
                "exchanges": ["NSE"],
                "products": ["CNC"],
            },
        }
        holdings_payload_1 = {
            "status": "success",
            "data": [
                {
                    "tradingsymbol": "TCS",
                    "exchange": "NSE",
                    "instrument_token": 12345,
                    "isin": "INE467B01029",
                    "product": "CNC",
                    "quantity": 10,
                    "average_price": 3000.0,
                    "last_price": 3100.0,
                    "pnl": 1000.0,
                },
                {
                    "tradingsymbol": "RELIANCE",
                    "exchange": "NSE",
                    "instrument_token": 67890,
                    "isin": "INE002A01018",
                    "product": "CNC",
                    "quantity": 5,
                    "average_price": 2500.0,
                    "last_price": 2600.0,
                    "pnl": 500.0,
                },
            ],
        }
        positions_payload_1 = {
            "status": "success",
            "data": {
                "net": [
                    {
                        "tradingsymbol": "NIFTY24JULFUT",
                        "exchange": "NFO",
                        "instrument_token": 99999,
                        "product": "NRML",
                        "quantity": 50,
                        "average_price": 19000.0,
                        "last_price": 19100.0,
                        "realised": 0,
                        "unrealised": 5000.0,
                        "m2m": 5000.0,
                        "pnl": 5000.0,
                    }
                ],
                "day": [],
            },
        }

        # 1. Initial sync with 2 holdings and 1 position
        with patch("requests.Session.request") as mock_req:
            mock_req.side_effect = [
                _mock_response(200, profile_payload),
                _mock_response(200, margins_payload),
                _mock_response(200, holdings_payload_1),
                _mock_response(200, positions_payload_1),
            ]
            res1 = self.client.post(
                reverse("brokers:account-sync", args=[account_data["id"]]),
                format="json",
            )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertEqual(Holding.objects.filter(user_broker_account=account_obj).count(), 2)
        self.assertEqual(Position.objects.filter(user_broker_account=account_obj).count(), 1)

        cache.clear()

        # 2. Complete empty snapshot -> removes stale records
        holdings_payload_empty = {"status": "success", "data": []}
        positions_payload_empty = {"status": "success", "data": {"net": [], "day": []}}

        with patch("requests.Session.request") as mock_req:
            mock_req.side_effect = [
                _mock_response(200, profile_payload),
                _mock_response(200, margins_payload),
                _mock_response(200, holdings_payload_empty),
                _mock_response(200, positions_payload_empty),
            ]
            res2 = self.client.post(
                reverse("brokers:account-sync", args=[account_data["id"]]),
                format="json",
            )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertEqual(Holding.objects.filter(user_broker_account=account_obj).count(), 0)
        self.assertEqual(Position.objects.filter(user_broker_account=account_obj).count(), 0)

        cache.clear()

        # 3. Malformed holdings response -> raises validation error
        with self.assertRaises(ValidationError):
            analytics_services.sync_broker_account_portfolio(
                account_obj,
                holdings_data="not_a_list",
                positions_breakdown={"net": [], "day": []},
            )

