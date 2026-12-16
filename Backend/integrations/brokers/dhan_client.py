"""HTTPS REST client for DhanHQ v2 (authentication verification & read-only account endpoints)."""
from __future__ import annotations

import logging
import math
from typing import Any
from urllib.parse import urlsplit

import requests

from common.exceptions import BrokerIntegrationError
from common.middleware import sanitize_sensitive_log_text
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
            message=f"Dhan {field_name} must be a valid HTTPS URL.",
            code="BROKER_INSECURE_ENDPOINT",
        )
    return cleaned


class DhanApiClient:
    """Thin synchronous HTTPS client for DhanHQ v2 read-only portfolio & profile APIs.

    Never sends order placement/modification/cancellation requests and never
    logs access tokens or client secrets.
    """

    def __init__(
        self,
        *,
        api_base_url: str = "https://api.dhan.co",
        login_url: str = "https://auth.dhan.co",
        timeout_seconds: float = 10.0,
        rate_limit_rps: int = 10,
        rate_limiter: SharedApiKeyRateLimiter | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.api_base_url = _ensure_https_url(
            api_base_url.rstrip("/"), field_name="api_base_url"
        )
        self.login_url = _ensure_https_url(login_url, field_name="login_url")
        timeout = float(timeout_seconds if timeout_seconds is not None else 10.0)
        if not math.isfinite(timeout) or timeout <= 0:
            raise BrokerConfigurationError(
                message="Dhan timeout_seconds must be a positive number.",
                code="BROKER_INVALID_CONFIGURATION",
            )
        self.timeout: tuple[float, float] = (min(timeout, 5.0), timeout)
        if rate_limiter is not None:
            self._rate_limiter = rate_limiter
        else:
            rps = int(rate_limit_rps if rate_limit_rps is not None else 10)
            if rps <= 0:
                raise BrokerConfigurationError(
                    message="Dhan rate_limit_rps must be >= 1.",
                    code="BROKER_INVALID_CONFIGURATION",
                )
            self._rate_limiter = SharedApiKeyRateLimiter(
                provider="DHAN",
                limit_per_window=rps,
                window_seconds=1.0,
            )
        self._session = session or requests.Session()

    def _endpoint_url(self, resource_path: str) -> str:
        clean_path = "/" + resource_path.lstrip("/")
        if self.api_base_url.endswith("/v2"):
            return f"{self.api_base_url}{clean_path}"
        return f"{self.api_base_url}/v2{clean_path}"

    def get_profile(
        self,
        *,
        access_token: str,
        client_id: str = "",
        is_auth_validation: bool = False,
    ) -> dict[str, Any]:
        data = self._request(
            "GET",
            "/profile",
            access_token=access_token,
            client_id=client_id,
            is_auth_validation=is_auth_validation,
        )
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Dhan profile response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def get_fund_limit(self, *, access_token: str, client_id: str) -> dict[str, Any]:
        data = self._request(
            "GET",
            "/fundlimit",
            access_token=access_token,
            client_id=client_id,
        )
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Dhan fund limit response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def get_holdings(
        self, *, access_token: str, client_id: str
    ) -> list[dict[str, Any]]:
        data = self._request(
            "GET",
            "/holdings",
            access_token=access_token,
            client_id=client_id,
        )
        if data is None:
            return []
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            data = data["data"]
        if not isinstance(data, list):
            raise BrokerIntegrationError(
                message="Dhan holdings response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return [item for item in data if isinstance(item, dict)]

    def get_positions(
        self, *, access_token: str, client_id: str
    ) -> list[dict[str, Any]]:
        data = self._request(
            "GET",
            "/positions",
            access_token=access_token,
            client_id=client_id,
        )
        if data is None:
            return []
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            data = data["data"]
        if not isinstance(data, list):
            raise BrokerIntegrationError(
                message="Dhan positions response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return [item for item in data if isinstance(item, dict)]

    @staticmethod
    def _sanitize_error_message(
        raw_message: Any,
        fallback: str,
        *,
        secrets: tuple[str, ...] = (),
    ) -> str:
        msg = str(raw_message or "").strip()
        if not msg:
            return fallback
        return sanitize_sensitive_log_text(msg, secrets=secrets)[:240]

    def _request(
        self,
        method: str,
        resource_path: str,
        *,
        access_token: str,
        client_id: str = "",
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
        is_auth_validation: bool = False,
    ) -> Any:
        cleaned_token = (access_token or "").strip()
        cleaned_client_id = (client_id or "").strip()
        if not cleaned_token:
            raise BrokerSessionExpiredError(
                message="Dhan access token is missing. Reconnect the account.",
                code="BROKER_RECONNECT_REQUIRED",
            )

        url = self._endpoint_url(resource_path)
        headers: dict[str, str] = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "access-token": cleaned_token,
        }
        if cleaned_client_id:
            headers["client-id"] = cleaned_client_id

        rate_key = cleaned_client_id or cleaned_token
        self._rate_limiter.acquire(api_key=rate_key, bucket="default")

        try:
            response = self._session.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
                json=json_data,
                timeout=self.timeout,
            )
        except requests.Timeout:
            logger.warning("Dhan API timeout on %s %s", method, resource_path)
            raise BrokerIntegrationError(
                message="Dhan API request timed out.",
                code="BROKER_TIMEOUT",
            ) from None
        except requests.RequestException as exc:
            logger.warning(
                "Dhan API network failure on %s %s: %s",
                method,
                resource_path,
                type(exc).__name__,
            )
            raise BrokerIntegrationError(
                message="Unable to reach Dhan API.",
                code="BROKER_NETWORK_ERROR",
            ) from None

        if response.status_code == 204 or not (response.text or "").strip():
            if response.status_code >= 400:
                if response.status_code == 401 and not is_auth_validation:
                    raise BrokerSessionExpiredError(
                        message="Dhan session expired or invalidated. Reconnect to continue.",
                        code="BROKER_RECONNECT_REQUIRED",
                    )
                raise BrokerIntegrationError(
                    message="Dhan upstream service reported an empty error response.",
                    code=(
                        "BROKER_AUTHENTICATION_FAILED"
                        if is_auth_validation
                        else "BROKER_UPSTREAM_ERROR"
                    ),
                )
            return None

        try:
            payload = response.json()
        except ValueError:
            logger.warning(
                "Dhan API returned non-JSON body on %s %s (status=%s)",
                method,
                resource_path,
                response.status_code,
            )
            raise BrokerIntegrationError(
                message="Received invalid JSON response from Dhan.",
                code="BROKER_MALFORMED_RESPONSE",
            ) from None

        status_code = response.status_code
        if isinstance(payload, dict):
            err_code = str(
                payload.get("errorCode") or payload.get("internalErrorCode") or ""
            ).strip()
            err_type = str(payload.get("errorType") or "").strip()
            err_msg = (
                payload.get("errorMessage")
                or payload.get("internalErrorMessage")
                or payload.get("message")
            )
            envelope_status = str(payload.get("status") or "").strip().lower()
            is_error_payload = (
                status_code >= 400
                or envelope_status in {"error", "failed", "failure"}
                or bool(err_code)
                or bool(err_type)
            )
        else:
            err_code = ""
            err_type = ""
            err_msg = ""
            is_error_payload = status_code >= 400

        if is_error_payload:
            logger.warning(
                "Dhan API error on %s %s (http=%s, error_code=%s, error_type=%s)",
                method,
                resource_path,
                status_code,
                err_code or "unknown",
                err_type or "unknown",
            )
            if status_code == 429 or err_code == "DH-904":
                raise BrokerRateLimitError(
                    message="Dhan API rate limit exceeded. Please try again shortly.",
                    code="BROKER_RATE_LIMITED",
                )

            lower_msg = str(err_msg or "").lower()
            is_auth_failure = (
                status_code == 401
                or err_code in {"DH-901", "DH-906", "806", "807", "808", "809"}
                or "invalid authentication" in lower_msg
                or "token" in lower_msg
                or "expired" in lower_msg
                or "unauthorized" in lower_msg
            )
            if is_auth_failure:
                if is_auth_validation:
                    raise BrokerIntegrationError(
                        message=self._sanitize_error_message(
                            err_msg,
                            "Dhan rejected the supplied Client ID or Access Token.",
                            secrets=(cleaned_token,),
                        ),
                        code="BROKER_AUTHENTICATION_FAILED",
                        status_code=400,
                    )
                raise BrokerSessionExpiredError(
                    message="Dhan session expired or invalidated. Reconnect to continue.",
                    code="BROKER_RECONNECT_REQUIRED",
                )

            if status_code == 403:
                raise BrokerIntegrationError(
                    message=self._sanitize_error_message(
                        err_msg,
                        "Dhan denied permission for this operation.",
                        secrets=(cleaned_token,),
                    ),
                    code=(
                        "BROKER_AUTHENTICATION_FAILED"
                        if is_auth_validation
                        else "BROKER_PERMISSION_DENIED"
                    ),
                )

            if status_code == 400 or err_code == "DH-905":
                raise BrokerIntegrationError(
                    message=self._sanitize_error_message(
                        err_msg,
                        "Dhan rejected the request parameters.",
                        secrets=(cleaned_token,),
                    ),
                    code=(
                        "BROKER_AUTHENTICATION_FAILED"
                        if is_auth_validation
                        else "BROKER_INVALID_INPUT"
                    ),
                )

            raise BrokerIntegrationError(
                message=self._sanitize_error_message(
                    err_msg,
                    "Dhan upstream service reported an error.",
                    secrets=(cleaned_token,),
                ),
                code="BROKER_UPSTREAM_ERROR",
            )

        return payload

    def place_order(
        self, *, access_token: str, client_id: str, order_params: dict[str, Any]
    ) -> dict[str, Any]:
        data = self._request(
            "POST",
            "/orders",
            access_token=access_token,
            client_id=client_id,
            json_data=order_params,
        )
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Dhan place order response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def modify_order(
        self,
        *,
        access_token: str,
        client_id: str,
        order_id: str,
        order_params: dict[str, Any],
    ) -> dict[str, Any]:
        data = self._request(
            "PUT",
            f"/orders/{order_id}",
            access_token=access_token,
            client_id=client_id,
            json_data=order_params,
        )
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Dhan modify order response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def cancel_order(
        self, *, access_token: str, client_id: str, order_id: str
    ) -> dict[str, Any]:
        data = self._request(
            "DELETE",
            f"/orders/{order_id}",
            access_token=access_token,
            client_id=client_id,
            json_data={"dhanClientId": client_id},
        )
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Dhan cancel order response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data

    def get_orders(self, *, access_token: str, client_id: str) -> list[dict[str, Any]]:
        data = self._request("GET", "/orders", access_token=access_token, client_id=client_id)
        if data is None:
            return []
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            data = data["data"]
        if not isinstance(data, list):
            raise BrokerIntegrationError(
                message="Dhan orders response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return [item for item in data if isinstance(item, dict)]

    def get_trades(self, *, access_token: str, client_id: str) -> list[dict[str, Any]]:
        data = self._request("GET", "/trades", access_token=access_token, client_id=client_id)
        if data is None:
            return []
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            data = data["data"]
        if not isinstance(data, list):
            raise BrokerIntegrationError(
                message="Dhan trades response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return [item for item in data if isinstance(item, dict)]

    def get_quotes(
        self, *, access_token: str, client_id: str, instruments: list[str]
    ) -> dict[str, Any]:
        if not instruments:
            return {}
        data = self._request(
            "POST",
            "/marketfeed/ltp",
            access_token=access_token,
            client_id=client_id,
            json_data={"instruments": instruments},
        )
        if not isinstance(data, dict):
            raise BrokerIntegrationError(
                message="Dhan quotes response had an unexpected format.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        return data
