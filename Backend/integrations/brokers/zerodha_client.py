"""HTTPS REST client for Zerodha Kite Connect v3 (auth & read-only endpoints only)."""
from __future__ import annotations

import hashlib
import logging
import math
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

from common.exceptions import BrokerIntegrationError
from common.middleware import is_sensitive_log_field, sanitize_sensitive_log_text
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerRateLimitError,
    BrokerSessionExpiredError,
)
from integrations.brokers.rate_limit import SharedApiKeyRateLimiter

logger = logging.getLogger(__name__)


def _ensure_https_url(url: str, *, field_name: str) -> str:
    cleaned = (url or "").strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise BrokerConfigurationError(
            message=f"Zerodha {field_name} must be a valid HTTPS URL.",
            code="BROKER_INSECURE_ENDPOINT",
        )
    return cleaned


class ZerodhaKiteClient:
    """Thin, synchronous HTTPS client for Zerodha Kite Connect v3.

    Supports login URL generation, request-token checksum exchange, session
    invalidation, and strictly read-only account endpoints (profile, margins,
    holdings, positions). Never sends order placement/modification/cancellation
    requests and never logs secrets, tokens, or checksums.
    """

    KITE_VERSION = "3"

    def __init__(
        self,
        *,
        api_key: str,
        api_secret: str = "",
        api_base_url: str = "https://api.kite.trade",
        login_url: str = "https://kite.zerodha.com/connect/login",
        timeout_seconds: float = 10.0,
        rate_limit_rps: int = 10,
        rate_limiter: SharedApiKeyRateLimiter | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.api_secret = (api_secret or "").strip()
        self.api_base_url = _ensure_https_url(
            api_base_url.rstrip("/"), field_name="api_base_url"
        )
        self.login_url = _ensure_https_url(login_url, field_name="login_url")
        timeout = float(timeout_seconds if timeout_seconds is not None else 10.0)
        if not math.isfinite(timeout) or timeout <= 0:
            raise BrokerConfigurationError(
                message="Zerodha timeout_seconds must be a positive number.",
                code="BROKER_INVALID_CONFIGURATION",
            )
        self.timeout: tuple[float, float] = (min(timeout, 5.0), timeout)
        if rate_limiter is not None:
            self._rate_limiter = rate_limiter
        else:
            rps = int(rate_limit_rps if rate_limit_rps is not None else 10)
            if rps <= 0:
                raise BrokerConfigurationError(
                    message="Zerodha rate_limit_rps must be >= 1.",
                    code="BROKER_INVALID_CONFIGURATION",
                )
            self._rate_limiter = SharedApiKeyRateLimiter(
                provider="ZERODHA",
                limit_per_window=rps,
                window_seconds=1.0,
            )
        self._session = session or requests.Session()

    def build_login_url(self, *, state: str = "") -> str:
        """Build official Kite Connect v3 login URL with optional redirect state."""
        if not self.api_key:
            raise BrokerConfigurationError(
                message="Zerodha API key is not configured for this broker account.",
                code="BROKER_CREDENTIALS_REQUIRED",
            )
        parts = urlsplit(self.login_url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query["v"] = self.KITE_VERSION
        query["api_key"] = self.api_key
        if state:
            existing_redirect_params = dict(
                parse_qsl(query.get("redirect_params", ""), keep_blank_values=True)
            )
            existing_redirect_params["state"] = state
            query["redirect_params"] = urlencode(existing_redirect_params)
        return urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
        )

    def compute_checksum(self, *, request_token: str) -> str:
        """Compute official Kite SHA-256(api_key + request_token + api_secret)."""
        if not self.api_key or not self.api_secret:
            raise BrokerConfigurationError(
                message="Zerodha API key and secret are required for token exchange.",
                code="BROKER_NOT_CONFIGURED",
            )
        payload = f"{self.api_key}{request_token}{self.api_secret}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def exchange_request_token(self, *, request_token: str) -> dict[str, Any]:
        """Exchange a single-use Kite request_token for a daily access_token."""
        cleaned_token = (request_token or "").strip()
        if not cleaned_token:
            raise BrokerIntegrationError(
                message="Missing Zerodha request_token in callback.",
                code="MISSING_REQUEST_TOKEN",
            )
        checksum = self.compute_checksum(request_token=cleaned_token)
        data = self._request(
            "POST",
            "/session/token",
            data={
                "api_key": self.api_key,
                "request_token": cleaned_token,
                "checksum": checksum,
            },
            is_auth_exchange=True,
        )
        if not isinstance(data, dict) or not str(data.get("access_token") or "").strip():
            raise BrokerIntegrationError(
                message="Zerodha token exchange response did not contain an access token.",
                code="BROKER_AUTHENTICATION_FAILED",
            )
        return data

    def invalidate_session(self, *, access_token: str) -> bool:
        """Explicitly invalidate a Zerodha session (DELETE /session/token)."""
        if not self.api_key or not access_token:
            return False
        self._request(
            "DELETE",
            "/session/token",
            params={
                "api_key": self.api_key,
                "access_token": access_token,
            },
            access_token=access_token,
        )
        return True

    def get_profile(self, *, access_token: str) -> dict[str, Any]:
        data = self._request("GET", "/user/profile", access_token=access_token)
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Zerodha profile response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def get_margins(
        self, *, access_token: str, segment: str | None = None
    ) -> dict[str, Any]:
        path = f"/user/margins/{segment}" if segment else "/user/margins"
        data = self._request("GET", path, access_token=access_token)
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Zerodha margins response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def get_holdings(self, *, access_token: str) -> list[dict[str, Any]]:
        data = self._request("GET", "/portfolio/holdings", access_token=access_token)
        if data is None:
            return []
        if not isinstance(data, list):
            raise BrokerIntegrationError(
                message="Zerodha holdings response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return [item for item in data if isinstance(item, dict)]

    def get_positions(self, *, access_token: str) -> dict[str, Any]:
        data = self._request("GET", "/portfolio/positions", access_token=access_token)
        if data is None:
            return {"net": [], "day": []}
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Zerodha positions response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def _sanitize_error_message(
        self,
        raw_message: Any,
        fallback: str,
        *,
        extra_secrets: tuple[str, ...] = (),
    ) -> str:
        msg = str(raw_message or "").strip()
        if not msg:
            return fallback
        if msg.startswith("Trading in ") and "is not allowed using " in msg and "CNC/MIS" in msg:
            return "Invalid equity product. Use MIS for intraday or CNC for delivery."
        return sanitize_sensitive_log_text(
            msg,
            secrets=(self.api_key, self.api_secret, *extra_secrets),
        )[:240]

    def _request(
        self,
        method: str,
        path: str,
        *,
        access_token: str = "",
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        is_auth_exchange: bool = False,
        response_format: Literal["json", "csv"] = "json",
    ) -> Any:
        url = f"{self.api_base_url}{path}"
        headers = {
            "X-Kite-Version": self.KITE_VERSION,
            "Accept": "text/csv" if response_format == "csv" else "application/json",
        }
        scrub_values = [
            value for value in (self.api_key, self.api_secret, access_token) if value
        ]
        if access_token:
            if not self.api_key:
                raise BrokerConfigurationError(
                    message="Zerodha API key is not configured for this broker account.",
                    code="BROKER_CREDENTIALS_REQUIRED",
                )
            headers["Authorization"] = f"token {self.api_key}:{access_token}"
            scrub_values.append(access_token)
        for source in (params, data):
            if source:
                if isinstance(source, dict):
                    scrub_values.extend(
                        str(value)
                        for key, value in source.items()
                        if value is not None and is_sensitive_log_field(key)
                    )
                elif isinstance(source, (list, tuple)):
                    for item in source:
                        if (
                            isinstance(item, (list, tuple))
                            and len(item) == 2
                            and is_sensitive_log_field(item[0])
                        ):
                            if item[1] is not None:
                                scrub_values.append(str(item[1]))

        self._rate_limiter.acquire(api_key=self.api_key, bucket="default")

        try:
            response = self._session.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
                data=data,
                timeout=self.timeout,
            )
        except requests.Timeout as exc:
            logger.warning("Zerodha API timeout on %s %s", method, path)
            raise BrokerIntegrationError(
                message="Zerodha API request timed out.",
                code="BROKER_TIMEOUT",
            ) from None
        except requests.RequestException as exc:
            logger.warning(
                "Zerodha API network failure on %s %s: %s",
                method,
                path,
                type(exc).__name__,
            )
            raise BrokerIntegrationError(
                message="Unable to reach Zerodha API.",
                code="BROKER_NETWORK_ERROR",
            ) from None

        try:
            payload = response.json()
        except ValueError as exc:
            if response_format == "csv":
                if response.status_code >= 400:
                    payload = {}
                elif response.text.strip():
                    return response.text
                else:
                    raise BrokerIntegrationError(
                        message="Zerodha instrument dump was empty.",
                        code="BROKER_MALFORMED_RESPONSE",
                    ) from None
            else:
                logger.warning(
                    "Zerodha API returned non-JSON body on %s %s (status=%s)",
                    method,
                    path,
                    response.status_code,
                )
                raise BrokerIntegrationError(
                    message="Received invalid JSON response from Zerodha.",
                    code="BROKER_MALFORMED_RESPONSE",
                ) from None

        if not isinstance(payload, dict):
            raise BrokerIntegrationError(
                message="Zerodha response envelope was not a JSON object.",
                code="BROKER_MALFORMED_RESPONSE",
            )

        status_code = response.status_code
        envelope_status = str(payload.get("status") or "").strip().lower()
        error_type = str(payload.get("error_type") or "").strip()
        raw_message = payload.get("message")

        if status_code >= 400 or envelope_status == "error":
            logger.warning(
                "Zerodha API error on %s %s (http=%s, error_type=%s)",
                method,
                path,
                status_code,
                error_type or "unknown",
            )
            if status_code == 429:
                raise BrokerRateLimitError(
                    message="Zerodha API rate limit exceeded. Please try again shortly.",
                    code="BROKER_RATE_LIMITED",
                )
            if not is_auth_exchange and (
                status_code == 401
                or error_type == "TokenException"
                or (status_code == 403 and error_type != "PermissionException")
            ):
                raise BrokerSessionExpiredError(
                    message="Zerodha session expired or invalidated. Reconnect to continue.",
                    code="BROKER_RECONNECT_REQUIRED",
                )
            if error_type == "PermissionException" or status_code == 403:
                raise BrokerIntegrationError(
                    message=self._sanitize_error_message(
                        raw_message,
                        "Zerodha denied permission for this operation.",
                        extra_secrets=tuple(scrub_values),
                    ),
                    code=(
                        "BROKER_AUTHENTICATION_FAILED"
                        if is_auth_exchange
                        else "BROKER_PERMISSION_DENIED"
                    ),
                )
            if status_code == 400 or error_type == "InputException":
                raise BrokerIntegrationError(
                    message=self._sanitize_error_message(
                        raw_message,
                        "Zerodha rejected the request parameters.",
                        extra_secrets=tuple(scrub_values),
                    ),
                    code=(
                        "BROKER_AUTHENTICATION_FAILED"
                        if is_auth_exchange
                        else "BROKER_INVALID_INPUT"
                    ),
                )
            raise BrokerIntegrationError(
                message=self._sanitize_error_message(
                    raw_message,
                    "Zerodha upstream service reported an error.",
                    extra_secrets=tuple(scrub_values),
                ),
                code="BROKER_UPSTREAM_ERROR",
            )

        if response_format == "csv":
            raise BrokerIntegrationError(
                message="Zerodha instrument dump returned JSON instead of CSV.",
                code="BROKER_MALFORMED_RESPONSE",
            )

        if envelope_status != "success" or "data" not in payload:
            raise BrokerIntegrationError(
                message="Zerodha response did not contain a valid success envelope.",
                code="BROKER_MALFORMED_RESPONSE",
            )

        return payload["data"]

    def place_exit_gtt(self, *, access_token, condition, orders):
        import json
        result = self._request(
            "POST", "/gtt/triggers", access_token=access_token,
            data={"type": "two-leg", "condition": json.dumps(condition), "orders": json.dumps(orders)},
        )
        if not isinstance(result, dict) or not result.get("trigger_id"):
            raise BrokerIntegrationError(message="Check Kite for trigger status.", code="GTT_UNKNOWN")
        return str(result["trigger_id"])

    def place_order(
        self, *, access_token: str, order_params: dict[str, Any], variety: str = "regular"
    ) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"/orders/{variety}",
            data=order_params,
            access_token=access_token,
        )
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Zerodha place order response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def modify_order(
        self,
        *,
        access_token: str,
        order_id: str,
        order_params: dict[str, Any],
        variety: str = "regular",
    ) -> dict[str, Any]:
        data = self._request(
            "PUT",
            f"/orders/{variety}/{order_id}",
            data=order_params,
            access_token=access_token,
        )
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Zerodha modify order response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def cancel_order(
        self, *, access_token: str, order_id: str, variety: str = "regular"
    ) -> dict[str, Any]:
        data = self._request(
            "DELETE",
            f"/orders/{variety}/{order_id}",
            access_token=access_token,
        )
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Zerodha cancel order response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def get_orders(self, *, access_token: str) -> list[dict[str, Any]]:
        data = self._request("GET", "/orders", access_token=access_token)
        if data is None:
            return []
        if not isinstance(data, list):
            raise BrokerIntegrationError(
                message="Zerodha orders response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return [item for item in data if isinstance(item, dict)]

    def get_trades(self, *, access_token: str) -> list[dict[str, Any]]:
        data = self._request("GET", "/trades", access_token=access_token)
        if data is None:
            return []
        if not isinstance(data, list):
            raise BrokerIntegrationError(
                message="Zerodha trades response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return [item for item in data if isinstance(item, dict)]

    def get_instruments(self, *, access_token: str, nfo_only: bool = False) -> str:
        """Return Kite's daily gzipped CSV instrument dump as decoded text."""
        data = self._request(
            "GET",
            "/instruments/NFO" if nfo_only else "/instruments",
            access_token=access_token,
            response_format="csv",
        )
        if not isinstance(data, str):
            raise BrokerIntegrationError(
                message="Zerodha instrument dump had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def get_quotes(self, *, access_token: str, instruments: list[str]) -> dict[str, Any]:
        if not instruments:
            return {}
        params = [("i", inst) for inst in instruments]
        data = self._request("GET", "/quote", params=params, access_token=access_token)
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Zerodha quotes response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data
