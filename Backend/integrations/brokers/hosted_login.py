"""Official hosted login adapters and provider session handling."""
from datetime import datetime, time, timedelta
import json
from ipaddress import ip_address
import re
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from common.exceptions import BrokerIntegrationError
from integrations.brokers.base import BrokerAdapter, BrokerAuthResult, BrokerCapabilities, BrokerProfileData
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerOperationNotSupportedError,
    BrokerRateLimitError,
    BrokerSessionExpiredError,
)


from integrations.brokers.hosted_orders import AngelOneOrders, UpstoxOrders
from integrations.brokers.hosted_portfolio import AngelOnePortfolio, UpstoxPortfolio
from integrations.brokers.shoonya import ShoonyaFeatures


@sensitive_variables()
def _request_json(method, url, *, headers=None, data=None):
    try:
        response = requests.request(
            method, url, headers={"Accept": "application/json", **(headers or {})},
            data=data, timeout=10, allow_redirects=False,
        )
        if response.status_code == 429:
            raise BrokerRateLimitError()
        if response.status_code == 401:
            raise BrokerSessionExpiredError()
        if response.status_code != 200:
            raise BrokerIntegrationError(message="The broker rejected the login or profile request.")
        result = response.json()
    except (requests.RequestException, ValueError):
        raise BrokerIntegrationError(message="The broker login or profile service is unavailable.") from None
    if not isinstance(result, dict):
        raise BrokerIntegrationError(message="The broker returned an invalid login response.")
    return result


def _text(payload, key):
    value = payload.get(key)
    return value.strip() if isinstance(value, str) else ""

class _HostedLoginAdapter(BrokerAdapter):
    login_endpoint: str
    callback_field: str

    @classmethod
    def _setting(cls, key):
        return str(getattr(settings, f"{cls.broker_code}_{key}", "") or "").strip()

    @classmethod
    def _redirect(cls):
        url = cls._setting("REDIRECT_URL")
        try:
            parts = urlsplit(url)
            valid_scheme = parts.scheme == "https" or (
                settings.DEBUG and parts.scheme == "http"
                and parts.hostname in {"127.0.0.1", "localhost", "::1"}
            )
            if (
                valid_scheme and parts.hostname and not parts.username and not parts.password
                and not parts.query and not parts.fragment
                and parts.path == f"/api/v1/brokers/callback/{cls.broker_code.lower()}/"
                and not any(c.isspace() for c in url) and "\\" not in url
            ):
                return url
        except ValueError:
            pass
        return ""

    @classmethod
    def is_configured(cls, configuration=None):
        return bool(cls._setting("API_KEY") and cls._redirect())

    @classmethod
    def get_capabilities(cls, configuration=None):
        return BrokerCapabilities(
            profile=True, funds=True, holdings=True, positions=True,
            orders=cls.is_configured() and bool(cls._approved_accounts()),
        )

    def _unsupported(self, *args, **kwargs):
        raise BrokerOperationNotSupportedError(
            message="This broker currently does not support this operation."
        )

    get_funds = get_holdings = get_positions = get_quotes = _unsupported
    place_order = modify_order = cancel_order = get_order_book = get_trade_book = _unsupported

    @classmethod
    def _ensure_configured(cls):
        if not cls.is_configured():
            raise BrokerConfigurationError()

    @staticmethod
    def _auth_result(payload, *, client_key, token, expires_at=None):
        client_id = _text(payload, client_key)
        if not client_id or not token or payload.get("is_active") is False:
            raise BrokerIntegrationError(message="The broker did not return an active account and session.")
        return BrokerAuthResult(client_id=client_id, access_token=token, expires_at=expires_at)

    def _bearer(self):
        if not self.access_token:
            raise BrokerSessionExpiredError()
        return {"Authorization": f"Bearer {self.access_token}"}

    def validate_session(self):
        try:
            self.get_profile()
        except BrokerSessionExpiredError:
            return False
        return True


class UpstoxBrokerAdapter(UpstoxOrders, UpstoxPortfolio, _HostedLoginAdapter):
    broker_code = "UPSTOX"
    login_endpoint = "https://api.upstox.com/v2/login/authorization/dialog"
    callback_field = "code"

    @classmethod
    def is_configured(cls, configuration=None):
        return super().is_configured(configuration) and bool(cls._setting("API_SECRET"))

    @classmethod
    def build_authorization_url(cls, *, state, **kwargs):
        cls._ensure_configured()
        query = urlencode({
            "response_type": "code", "client_id": cls._setting("API_KEY"),
            "redirect_uri": cls._redirect(), "state": state,
        })
        return f"{cls.login_endpoint}?{query}"

    def authenticate(self, user, credentials):
        self._ensure_configured()
        payload = _request_json(
            "POST", "https://api.upstox.com/v2/login/authorization/token",
            data={
                "code": credentials["request_token"], "client_id": self._setting("API_KEY"),
                "client_secret": self._setting("API_SECRET"),
                "redirect_uri": self._redirect(), "grant_type": "authorization_code",
            },
        )
        local = timezone.now().astimezone(ZoneInfo("Asia/Kolkata"))
        expiry = datetime.combine(local.date(), time(3, 30), tzinfo=local.tzinfo)
        if local >= expiry:
            expiry += timedelta(days=1)
        return self._auth_result(
            payload, client_key="user_id", token=_text(payload, "access_token"), expires_at=expiry,
        )

    def _upstox_data(self, path):
        result = _request_json("GET", f"https://api.upstox.com{path}", headers=self._bearer())
        if result.get("status") != "success" or "data" not in result:
            raise BrokerIntegrationError(message="Upstox returned an invalid response.")
        return result["data"]

    def check_registered_ip(self, expected_ip):
        expected = ip_address(expected_ip)
        result = _request_json(
            "GET", "https://api.upstox.com/v2/user/ip",
            headers={**self._bearer(), "Content-Type": "application/json"},
        )
        row = result.get("data")
        if result.get("status") != "success" or not isinstance(row, dict):
            return "unavailable"
        if "primary_ip" not in row:
            return "unavailable"
        incomplete = False
        for field in ("primary_ip", "secondary_ip"):
            value = row.get(field)
            if value in (None, ""):
                continue
            if not isinstance(value, str):
                incomplete = True
                continue
            try:
                if ip_address(value) == expected:
                    return "match"
            except ValueError:
                # Upstox can redact addresses. Never infer a match from a partial IP.
                incomplete = True
        return "unavailable" if incomplete else "mismatch"

    def get_profile(self):
        row = self._upstox_data("/v2/user/profile")
        if not isinstance(row, dict) or not _text(row, "user_id"):
            raise BrokerIntegrationError(message="Upstox did not return a valid profile.")
        return BrokerProfileData(
            client_id=_text(row, "user_id"), name=_text(row, "user_name"),
            broker_name="Upstox",
        )


class AngelOneBrokerAdapter(AngelOneOrders, AngelOnePortfolio, _HostedLoginAdapter):
    broker_code = "ANGELONE"
    login_endpoint = "https://smartapi.angelone.in/publisher-login"
    callback_field = "auth_token"

    @staticmethod
    def _personal_mode(configuration):
        return (configuration or {}).get("personal_2fa") is True

    @classmethod
    def orders_enabled_for(cls, account):
        if cls._personal_mode(account.broker.configuration):
            return False  # Personal pilot proves connect and portfolio before orders.
        return super().orders_enabled_for(account)

    @classmethod
    def is_configured(cls, configuration=None):
        if cls._personal_mode(configuration):
            return settings.DEBUG and settings.SETTINGS_MODULE == "config.settings.dev"
        return super().is_configured(configuration) and cls._network_headers_configured()

    @classmethod
    def _network_headers_configured(cls):
        try:
            ip_address(cls._setting("CLIENT_LOCAL_IP"))
            ip_address(cls._setting("CLIENT_PUBLIC_IP"))
        except ValueError:
            return False
        return bool(re.fullmatch(r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", cls._setting("MAC_ADDRESS")))

    @classmethod
    def build_authorization_url(cls, *, state, **kwargs):
        cls._ensure_configured()
        query = urlencode({
            "api_key": cls._setting("API_KEY"), "redirect_url": cls._redirect(), "state": state,
        })
        return f"{cls.login_endpoint}?{query}"

    def _angel_headers(self, *, authenticated=True):
        personal = self._personal_mode(self.configuration)
        if personal:
            if not self.is_configured(self.configuration) or not self.api_key or not self._network_headers_configured():
                raise BrokerConfigurationError(message="Angel One local network settings are not configured.")
        else:
            self._ensure_configured()
        return {
            **(self._bearer() if authenticated else {}),
            "X-PrivateKey": self.api_key if personal else self._setting("API_KEY"),
            "X-UserType": "USER",
            "X-SourceID": "WEB",
            "X-ClientLocalIP": self._setting("CLIENT_LOCAL_IP"),
            "X-ClientPublicIP": self._setting("CLIENT_PUBLIC_IP"),
            "X-MACAddress": self._setting("MAC_ADDRESS"),
        }
    def _angel_data(self, path):
        result = _request_json(
            "GET", f"https://apiconnect.angelone.in/rest/secure/angelbroking{path}",
            headers=self._angel_headers(),
        )
        if result.get("errorcode") in {"AG8001", "AG8002", "AG8003", "AB1010"}:
            raise BrokerSessionExpiredError()
        if result.get("status") not in (True, "true") or "data" not in result:
            raise BrokerIntegrationError(message="Angel One returned an invalid response.")
        return result["data"]

    def _profile(self):
        row = self._angel_data("/user/v1/getProfile")
        if not isinstance(row, dict) or not _text(row, "clientcode"):
            raise BrokerIntegrationError(message="Angel One did not return a valid profile.")
        return row

    @sensitive_variables()
    def authenticate(self, user, credentials):
        if self._personal_mode(self.configuration):
            if not self.is_configured(self.configuration):
                raise BrokerConfigurationError(message="Personal Angel One is restricted to local development.")
            self.api_key = credentials["api_key"]
            result = _request_json(
                "POST", "https://apiconnect.angelone.in/rest/auth/angelbroking/user/v1/loginByPassword",
                headers={**self._angel_headers(authenticated=False), "Content-Type": "application/json"},
                data=json.dumps({"clientcode": credentials["client_id"], "password": credentials["broker_pin"],
                                 "totp": credentials["otp_code"]}),
            )
            payload = result.get("data")
            if result.get("status") is not True or not isinstance(payload, dict) or not _text(payload, "jwtToken"):
                raise BrokerIntegrationError(message="Angel One rejected the sign-in. Check your PIN and current authenticator code.")
            self.access_token = _text(payload, "jwtToken")
            profile = self._profile()
            expected = credentials.get("expected_client_id") or credentials["client_id"]
            if _text(profile, "clientcode").upper() != expected.upper():
                raise BrokerIntegrationError(message="Angel One returned a different account; nothing was linked.",
                                             code="BROKER_IDENTITY_MISMATCH")
            ist = ZoneInfo("Asia/Kolkata")
            tomorrow = timezone.now().astimezone(ist).date() + timedelta(days=1)
            return self._auth_result(profile, client_key="clientcode", token=self.access_token,
                                     expires_at=datetime.combine(tomorrow, time.min, tzinfo=ist))
        token = credentials["request_token"]
        self.access_token = token[7:].strip() if token.lower().startswith("bearer ") else token
        return self._auth_result(self._profile(), client_key="clientcode", token=self.access_token)

    def get_profile(self):
        row = self._profile()
        return BrokerProfileData(
            client_id=_text(row, "clientcode"), name=_text(row, "name"),
            broker_name="Angel One",
        )


class ShoonyaBrokerAdapter(ShoonyaFeatures, _HostedLoginAdapter):
    pass


HOSTED_ADAPTERS = {
    adapter.broker_code: adapter
    for adapter in (UpstoxBrokerAdapter, AngelOneBrokerAdapter, ShoonyaBrokerAdapter)
}
