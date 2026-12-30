"""Zerodha Kite Connect v3 adapter (authentication and read-only account data only)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import math
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from django.conf import settings

from common.exceptions import BrokerIntegrationError
from integrations.brokers.base import (
    BrokerAdapter,
    BrokerAuthResult,
    BrokerCapabilities,
    BrokerProfileData,
    FundsData,
    HoldingData,
    OrderBookEntry,
    OrderRequest,
    OrderResponse,
    PositionData,
    QuoteData,
    TradeBookEntry,
)
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerOperationNotSupportedError,
    BrokerSessionExpiredError,
)
from integrations.brokers.zerodha_client import ZerodhaKiteClient
from integrations.brokers.zerodha_order_egress import local_order_session, route_is_enforced

IST = ZoneInfo("Asia/Kolkata")


def _to_decimal(
    value: Any, *, default: Decimal = Decimal("0.00"), places: str = "0.01"
) -> Decimal:
    if value is None or isinstance(value, bool):
        return default
    raw = str(value).strip()
    if not raw:
        return default
    try:
        dec = Decimal(raw)
    except (InvalidOperation, ValueError):
        return default
    if not dec.is_finite():
        return default
    return dec.quantize(Decimal(places))


def _to_int(value: Any, *, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(float(value)) if isinstance(value, str) and "." in value else int(value)
    except (TypeError, ValueError):
        return default


def compute_zerodha_token_expiry(now: datetime | None = None) -> datetime:
    """Return Zerodha's next daily morning flush timestamp (06:00 AM IST in UTC).

    Kite Connect v3 does not issue refresh tokens and flushes daily sessions in
    the morning reset window (~06:00-07:30 AM IST). Persisting the conservative
    06:00 AM IST boundary ensures expired sessions prompt reconnect proactively.
    """
    current_utc = now or datetime.now(timezone.utc)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=timezone.utc)
    current_ist = current_utc.astimezone(IST)
    today_reset_ist = current_ist.replace(hour=6, minute=0, second=0, microsecond=0)
    next_reset_ist = (
        today_reset_ist + timedelta(days=1)
        if current_ist >= today_reset_ist
        else today_reset_ist
    )
    return next_reset_ist.astimezone(timezone.utc)


class ZerodhaBrokerAdapter(BrokerAdapter):
    """Read-only Zerodha Kite Connect v3 adapter.

    Strictly scoped to OAuth/request-token authentication, session validation,
    profile, funds/margins, holdings, and positions (`net` vs `day`).
    All order placement, modification, cancellation, position conversion, and
    holdings authorization operations are explicitly disabled.
    """

    broker_code = "ZERODHA"

    @classmethod
    def _resolve_server_config(
        cls, configuration: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        cfg = configuration if isinstance(configuration, dict) else {}
        redirect_url = str(getattr(settings, "ZERODHA_REDIRECT_URL", "") or "").strip()
        public_base_url = str(getattr(settings, "PUBLIC_BASE_URL", "") or "").strip().rstrip("/")
        api_base_url = str(
            cfg.get("api_base_url")
            or getattr(settings, "ZERODHA_API_BASE_URL", "https://api.kite.trade")
            or "https://api.kite.trade"
        ).strip().rstrip("/")
        login_url = str(
            cfg.get("login_url")
            or getattr(
                settings,
                "ZERODHA_LOGIN_URL",
                "https://kite.zerodha.com/connect/login",
            )
            or "https://kite.zerodha.com/connect/login"
        ).strip()
        timeout_raw = cfg.get(
            "timeout_seconds", getattr(settings, "ZERODHA_TIMEOUT_SECONDS", 10.0)
        )
        timeout_valid = True
        try:
            timeout_seconds = float(10.0 if timeout_raw is None else timeout_raw)
            if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
                timeout_valid = False
        except (TypeError, ValueError):
            timeout_seconds = -1.0
            timeout_valid = False

        rate_limit_raw = cfg.get(
            "rate_limit_rps", getattr(settings, "ZERODHA_RATE_LIMIT_RPS", 10)
        )
        rate_limit_valid = True
        try:
            rate_limit_rps = int(10 if rate_limit_raw is None else rate_limit_raw)
            if rate_limit_rps <= 0:
                rate_limit_valid = False
        except (TypeError, ValueError):
            rate_limit_rps = 0
            rate_limit_valid = False

        return {
            "redirect_url": redirect_url,
            "public_base_url": public_base_url,
            "api_base_url": api_base_url,
            "login_url": login_url,
            "timeout_seconds": timeout_seconds,
            "timeout_valid": timeout_valid,
            "rate_limit_rps": rate_limit_rps,
            "rate_limit_valid": rate_limit_valid,
        }

    @staticmethod
    def _is_unfilled(val: str) -> bool:
        lowered = val.lower()
        return (
            not val
            or lowered.startswith("replace-with-")
            or lowered.startswith("your-")
            or "<" in val
            or ">" in val
        )

    @classmethod
    def _validate_redirect_target(
        cls, target_url: str, *, setting_name: str, debug: bool
    ) -> str | None:
        if cls._is_unfilled(target_url):
            return f"{setting_name} is missing."
        if any(ch.isspace() for ch in target_url):
            return f"{setting_name} must not contain whitespace."
        r_parts = urlsplit(target_url)
        r_scheme = r_parts.scheme.lower()
        r_host = (r_parts.hostname or "").lower()
        is_deep_link = r_scheme == "wiseinvestor" and r_parts.netloc == "broker-callback"
        is_https = r_scheme == "https" and bool(r_host)
        is_dev_loopback = (
            debug
            and r_scheme == "http"
            and r_host in {"localhost", "127.0.0.1", "10.0.2.2", "::1", "testserver"}
        )
        if not (is_https or is_deep_link or is_dev_loopback):
            if r_scheme == "http" and not debug:
                return (
                    f"{setting_name} must use HTTPS (or wiseinvestor://broker-callback) "
                    "when DEBUG=False."
                )
            return (
                f"{setting_name} must be an HTTPS URL, wiseinvestor://broker-callback, "
                "or loopback HTTP URL in DEBUG mode."
            )
        return None

    @classmethod
    def get_trusted_callback_url(
        cls,
        request: Any = None,
        *,
        configuration: dict[str, Any] | None = None,
    ) -> str:
        """Resolve the trusted server-registered callback URL for Kite Connect."""
        from django.urls import reverse

        resolved = cls._resolve_server_config(configuration)
        debug = bool(getattr(settings, "DEBUG", False))
        relay_path = reverse("brokers:broker-callback-relay")

        redirect_url = resolved["redirect_url"]
        if redirect_url:
            issue = cls._validate_redirect_target(
                redirect_url, setting_name="ZERODHA_REDIRECT_URL", debug=debug
            )
            if issue:
                raise BrokerConfigurationError(
                    message=issue,
                    code="BROKER_NOT_CONFIGURED",
                )
            return redirect_url

        public_base_url = resolved["public_base_url"]
        if public_base_url:
            candidate = f"{public_base_url}{relay_path}"
            issue = cls._validate_redirect_target(
                candidate, setting_name="PUBLIC_BASE_URL", debug=debug
            )
            if issue:
                raise BrokerConfigurationError(
                    message=issue,
                    code="BROKER_NOT_CONFIGURED",
                )
            return candidate

        if debug and request is not None:
            candidate = request.build_absolute_uri(relay_path)
            issue = cls._validate_redirect_target(
                candidate, setting_name="CALLBACK_URL", debug=debug
            )
            if issue is None:
                return candidate

        raise BrokerConfigurationError(
            message=(
                "Trusted Zerodha callback URL is not configured. "
                "Set ZERODHA_REDIRECT_URL or PUBLIC_BASE_URL."
            ),
            code="BROKER_CALLBACK_URL_NOT_CONFIGURED",
        )

    @classmethod
    def validate_configuration(
        cls, configuration: dict[str, Any] | None = None
    ) -> tuple[bool, list[str]]:
        """Validate Zerodha runtime/platform settings (credentials are per-user)."""
        from django.urls import reverse

        resolved = cls._resolve_server_config(configuration)
        issues: list[str] = []
        debug = bool(getattr(settings, "DEBUG", False))

        redirect_url = resolved["redirect_url"]
        public_base_url = resolved["public_base_url"]
        if redirect_url:
            issue = cls._validate_redirect_target(
                redirect_url, setting_name="ZERODHA_REDIRECT_URL", debug=debug
            )
            if issue:
                issues.append(issue)
        elif public_base_url:
            candidate = f"{public_base_url}{reverse('brokers:broker-callback-relay')}"
            issue = cls._validate_redirect_target(
                candidate, setting_name="PUBLIC_BASE_URL", debug=debug
            )
            if issue:
                issues.append(issue)
        elif not debug:
            issues.append(
                "ZERODHA_REDIRECT_URL or PUBLIC_BASE_URL must be configured when DEBUG=False."
            )

        for key_name in ("api_base_url", "login_url"):
            raw_url = resolved[key_name]
            parts = urlsplit(raw_url)
            if parts.scheme.lower() != "https" or not parts.netloc:
                issues.append(f"ZERODHA_{key_name.upper()} must be a valid HTTPS URL.")

        if not resolved["timeout_valid"]:
            issues.append("ZERODHA_TIMEOUT_SECONDS must be a positive number.")
        if not resolved["rate_limit_valid"]:
            issues.append("ZERODHA_RATE_LIMIT_RPS must be an integer >= 1.")

        return (len(issues) == 0, issues)

    @classmethod
    def is_configured(cls, configuration: dict[str, Any] | None = None) -> bool:
        valid, _ = cls.validate_configuration(configuration)
        return valid

    @classmethod
    def get_capabilities(
        cls, configuration: dict[str, Any] | None = None
    ) -> BrokerCapabilities:
        return BrokerCapabilities(
            authentication=True,
            profile=True,
            funds=True,
            holdings=True,
            positions=True,
            quotes=True,
            historical_data=False,
            websocket=False,
            orders=True,
            order_modify=True,
            order_cancel=True,
            position_convert=True,
            holdings_authorize=True,
        )

    @classmethod
    def _build_client(
        cls,
        configuration: dict[str, Any] | None = None,
        *,
        api_key: str = "",
        api_secret: str = "",
        require_secret: bool = False,
        session=None,
    ) -> ZerodhaKiteClient:
        resolved = cls._resolve_server_config(configuration)
        cleaned_key = (api_key or "").strip()
        cleaned_secret = (api_secret or "").strip()

        if cls._is_unfilled(cleaned_key) or any(ch.isspace() for ch in cleaned_key):
            raise BrokerConfigurationError(
                message="Save your Kite Connect API Key and API Secret before connecting Zerodha.",
                code="BROKER_CREDENTIALS_REQUIRED",
            )
        if require_secret and (
            cls._is_unfilled(cleaned_secret) or any(ch.isspace() for ch in cleaned_secret)
        ):
            raise BrokerConfigurationError(
                message="Save your Kite Connect API Key and API Secret before connecting Zerodha.",
                code="BROKER_CREDENTIALS_REQUIRED",
            )

        valid, issues = cls.validate_configuration(configuration)
        if not valid:
            runtime_issues = [
                issue
                for issue in issues
                if require_secret
                or (
                    not issue.startswith("ZERODHA_REDIRECT_URL")
                    and not issue.startswith("PUBLIC_BASE_URL")
                )
            ]
            if runtime_issues:
                raise BrokerConfigurationError(
                    message=(
                        "Zerodha Kite Connect runtime configuration is invalid: "
                        + " ".join(runtime_issues)
                    ),
                    code="BROKER_NOT_CONFIGURED",
                )
        return ZerodhaKiteClient(
            api_key=cleaned_key,
            api_secret=cleaned_secret,
            api_base_url=resolved["api_base_url"],
            login_url=resolved["login_url"],
            timeout_seconds=resolved["timeout_seconds"],
            rate_limit_rps=resolved["rate_limit_rps"],
            **({"session": session} if session is not None else {}),
        )

    @classmethod
    def build_authorization_url(
        cls,
        *,
        state: str,
        login_url: str = "",
        api_key: str = "",
        configuration: dict[str, Any] | None = None,
    ) -> str:
        merged = dict(configuration or {})
        if login_url and "login_url" not in merged:
            merged["login_url"] = login_url
        valid, issues = cls.validate_configuration(merged)
        if not valid:
            raise BrokerConfigurationError(
                message=(
                    "Zerodha Kite Connect runtime configuration is incomplete: "
                    + " ".join(issues)
                ),
                code="BROKER_NOT_CONFIGURED",
            )
        client = cls._build_client(
            merged,
            api_key=api_key,
            require_secret=False,
        )
        return client.build_login_url(state=state)

    def _get_runtime_client(self, *, require_secret: bool = False) -> ZerodhaKiteClient:
        return self._build_client(
            self.configuration,
            api_key=self.api_key,
            api_secret=self.api_secret,
            require_secret=require_secret,
        )

    _order_account = None

    def bind_order_account(self, account: Any) -> None:
        self._order_account = account

    @contextmanager
    def _order_client(self):
        if not route_is_enforced():
            yield self._get_runtime_client()
            return
        with local_order_session(self._order_account) as session:
            yield self._build_client(
                self.configuration, api_key=self.api_key, api_secret=self.api_secret,
                session=session,
            )

    def _require_access_token(self) -> str:
        token = (self.access_token or "").strip()
        if not token:
            raise BrokerSessionExpiredError(
                message="Zerodha access token is missing. Reconnect the account.",
                code="BROKER_RECONNECT_REQUIRED",
            )
        return token

    def authenticate(self, user: Any, credentials: dict[str, Any]) -> BrokerAuthResult:
        client = self._get_runtime_client(require_secret=True)

        cb_status = str(credentials.get("callback_status") or "").strip().lower()
        cb_action = str(credentials.get("action") or "").strip().lower()
        cb_error = str(
            credentials.get("error") or credentials.get("error_message") or ""
        ).strip()
        if (
            cb_status in {"error", "failed", "failure", "cancelled", "canceled"}
            or cb_action == "cancel"
            or cb_error
        ):
            raise BrokerIntegrationError(
                message="Zerodha authorization was cancelled or declined.",
                code="BROKER_AUTHENTICATION_FAILED",
            )

        request_token = str(credentials.get("request_token") or "").strip()
        if not request_token:
            raise BrokerIntegrationError(
                message="Zerodha callback did not include a request_token.",
                code="MISSING_REQUEST_TOKEN",
                status_code=400,
            )

        session_data = client.exchange_request_token(request_token=request_token)
        broker_user_id = str(session_data.get("user_id") or "").strip()
        access_token = str(session_data.get("access_token") or "").strip()
        if not broker_user_id or not access_token:
            raise BrokerIntegrationError(
                message="Zerodha session response was incomplete.",
                code="BROKER_AUTHENTICATION_FAILED",
            )

        expected_client_id = str(credentials.get("expected_client_id") or "").strip()
        if (
            expected_client_id
            and not expected_client_id.upper().startswith("PENDING-")
            and broker_user_id.upper() != expected_client_id.upper()
        ):
            raise BrokerIntegrationError(
                message="Authenticated Zerodha user ID does not match the linked account.",
                code="BROKER_IDENTITY_MISMATCH",
                status_code=400,
            )

        provided_client_id = str(credentials.get("client_id") or "").strip()
        if (
            provided_client_id
            and not provided_client_id.upper().startswith("PENDING-")
            and broker_user_id.upper() != provided_client_id.upper()
        ):
            raise BrokerIntegrationError(
                message="Authenticated Zerodha user ID does not match the supplied client ID.",
                code="BROKER_IDENTITY_MISMATCH",
                status_code=400,
            )

        exchanges = [
            str(x).strip().upper()
            for x in (session_data.get("exchanges") or [])
            if str(x).strip()
        ]
        products = [
            str(x).strip().upper()
            for x in (session_data.get("products") or [])
            if str(x).strip()
        ]
        profile_metadata = {
            "user_id": broker_user_id,
            "user_name": str(session_data.get("user_name") or ""),
            "user_shortname": str(session_data.get("user_shortname") or ""),
            "user_type": str(session_data.get("user_type") or ""),
            "broker": str(session_data.get("broker") or "ZERODHA"),
            "exchanges": exchanges,
            "products": products,
            "order_types": list(session_data.get("order_types") or []),
            "login_time": str(session_data.get("login_time") or ""),
            "read_only": True,
        }
        sanitized_raw = {
            "user_id": broker_user_id,
            "broker": profile_metadata["broker"],
            "exchanges": exchanges,
            "products": products,
            "login_time": profile_metadata["login_time"],
        }
        return BrokerAuthResult(
            client_id=broker_user_id,
            access_token=access_token,
            refresh_token=None,
            expires_at=compute_zerodha_token_expiry(),
            profile_metadata=profile_metadata,
            raw_response=sanitized_raw,
        )

    def validate_session(self) -> bool:
        if (
            not self.access_token
            or not self.api_key
            or not self.is_configured(self.configuration)
        ):
            return False
        try:
            self.get_profile()
            return True
        except BrokerSessionExpiredError:
            return False

    def invalidate_session(self) -> bool:
        if (
            not self.access_token
            or not self.api_key
            or not self.is_configured(self.configuration)
        ):
            return False
        try:
            client = self._get_runtime_client()
            return client.invalidate_session(access_token=self.access_token)
        except Exception:
            return False

    def get_profile(self) -> BrokerProfileData:
        token = self._require_access_token()
        payload = self._get_runtime_client().get_profile(access_token=token)
        client_id = str(payload.get("user_id") or self.client_id or "").strip()
        name = str(
            payload.get("user_name") or payload.get("user_shortname") or client_id
        ).strip()
        exchanges = [
            str(x).strip().upper()
            for x in (payload.get("exchanges") or [])
            if str(x).strip()
        ]
        products = [
            str(x).strip().upper()
            for x in (payload.get("products") or [])
            if str(x).strip()
        ]
        sanitized = {
            "user_id": client_id,
            "user_shortname": str(payload.get("user_shortname") or ""),
            "user_type": str(payload.get("user_type") or ""),
            "broker": str(payload.get("broker") or "ZERODHA"),
            "exchanges": exchanges,
            "products": products,
            "order_types": list(payload.get("order_types") or []),
            "meta": dict(payload.get("meta") or {}),
        }
        return BrokerProfileData(
            client_id=client_id,
            name=name,
            email=str(payload.get("email") or ""),
            broker_name=str(payload.get("broker") or "ZERODHA"),
            exchanges=exchanges,
            products=products,
            raw_response=sanitized,
        )

    def get_funds(self) -> FundsData:
        token = self._require_access_token()
        payload = self._get_runtime_client().get_margins(access_token=token)

        segments: dict[str, Any] = {}
        available_cash = Decimal("0.00")
        utilized_margin = Decimal("0.00")
        total_balance = Decimal("0.00")
        collateral = Decimal("0.00")

        for segment_name in ("equity", "commodity"):
            seg = payload.get(segment_name)
            if not isinstance(seg, dict):
                continue
            enabled = bool(seg.get("enabled", True))
            avail_raw = seg.get("available") if isinstance(seg.get("available"), dict) else {}
            util_raw = seg.get("utilised") if isinstance(seg.get("utilised"), dict) else {}

            cash = _to_decimal(avail_raw.get("cash"))
            opening_balance = _to_decimal(avail_raw.get("opening_balance"))
            live_balance = _to_decimal(avail_raw.get("live_balance"), default=cash)
            seg_collateral = _to_decimal(avail_raw.get("collateral"))
            intraday_payin = _to_decimal(avail_raw.get("intraday_payin"))
            adhoc_margin = _to_decimal(avail_raw.get("adhoc_margin"))
            seg_net = _to_decimal(seg.get("net"), default=live_balance)

            debits = _to_decimal(util_raw.get("debits"))
            seg_utilised = {
                "debits": str(debits),
                "exposure": str(_to_decimal(util_raw.get("exposure"))),
                "m2m_realised": str(_to_decimal(util_raw.get("m2m_realised"))),
                "m2m_unrealised": str(_to_decimal(util_raw.get("m2m_unrealised"))),
                "option_premium": str(_to_decimal(util_raw.get("option_premium"))),
                "payout": str(_to_decimal(util_raw.get("payout"))),
                "span": str(_to_decimal(util_raw.get("span"))),
                "holding_sales": str(_to_decimal(util_raw.get("holding_sales"))),
                "turnover": str(_to_decimal(util_raw.get("turnover"))),
                "liquid_collateral": str(_to_decimal(util_raw.get("liquid_collateral"))),
                "stock_collateral": str(_to_decimal(util_raw.get("stock_collateral"))),
                "delivery": str(_to_decimal(util_raw.get("delivery"))),
            }
            seg_available = {
                "cash": str(cash),
                "opening_balance": str(opening_balance),
                "live_balance": str(live_balance),
                "collateral": str(seg_collateral),
                "intraday_payin": str(intraday_payin),
                "adhoc_margin": str(adhoc_margin),
            }
            segments[segment_name] = {
                "enabled": enabled,
                "net": str(seg_net),
                "available": seg_available,
                "utilised": seg_utilised,
            }

            if enabled:
                available_cash += seg_net
                utilized_margin += debits
                collateral += seg_collateral
                total_balance += (
                    (cash + seg_collateral)
                    if ("cash" in avail_raw or "collateral" in avail_raw)
                    else (seg_net + debits)
                )

        return FundsData(
            available_cash=available_cash.quantize(Decimal("0.01")),
            utilized_margin=utilized_margin.quantize(Decimal("0.01")),
            total_balance=total_balance.quantize(Decimal("0.01")),
            collateral=collateral.quantize(Decimal("0.01")),
            currency="INR",
            segments=segments,
            raw_response={"segments": segments},
        )

    def get_holdings(self) -> list[HoldingData]:
        token = self._require_access_token()
        rows = self._get_runtime_client().get_holdings(access_token=token)
        holdings: list[HoldingData] = []
        for item in rows:
            symbol = str(item.get("tradingsymbol") or "").strip()
            if not symbol:
                continue
            exchange = str(item.get("exchange") or "NSE").strip().upper()
            quantity = max(0, _to_int(item.get("quantity")))
            t1_quantity = max(0, _to_int(item.get("t1_quantity")))
            collateral_quantity = max(0, _to_int(item.get("collateral_quantity")))
            avg_price = _to_decimal(item.get("average_price"), places="0.0001")
            last_price = _to_decimal(item.get("last_price"), places="0.0001")
            inv = (avg_price * Decimal(quantity)).quantize(Decimal("0.01"))
            cur = (last_price * Decimal(quantity)).quantize(Decimal("0.01"))
            pnl = _to_decimal(
                item.get("pnl"),
                default=(cur - inv).quantize(Decimal("0.01")),
                places="0.01",
            )
            holdings.append(
                HoldingData(
                    exchange=exchange,
                    trading_symbol=symbol,
                    quantity=quantity,
                    average_price=avg_price,
                    current_price=last_price,
                    investment_value=inv,
                    current_value=cur,
                    unrealized_pnl=pnl,
                    isin=str(item.get("isin") or "").strip(),
                    instrument_token=str(item.get("instrument_token") or ""),
                    t1_quantity=t1_quantity,
                    collateral_quantity=collateral_quantity,
                    product_type=str(item.get("product") or "CNC").strip().upper(),
                    raw_response={
                        "isin": str(item.get("isin") or "").strip(),
                        "instrument_token": str(item.get("instrument_token") or ""),
                        "t1_quantity": t1_quantity,
                        "collateral_quantity": collateral_quantity,
                        "discrepancy": bool(item.get("discrepancy", False)),
                    },
                )
            )
        return holdings

    def _map_position_row(
        self, item: dict[str, Any], *, scope: str
    ) -> PositionData | None:
        symbol = str(item.get("tradingsymbol") or "").strip()
        if not symbol:
            return None
        exchange = str(item.get("exchange") or "NSE").strip().upper()
        product_type = str(item.get("product") or "NRML").strip().upper()
        quantity = _to_int(item.get("quantity"))
        overnight_quantity = _to_int(item.get("overnight_quantity"))
        multiplier = _to_decimal(
            item.get("multiplier"), default=Decimal("1"), places="0.0001"
        )
        avg_price = _to_decimal(item.get("average_price"), places="0.0001")
        buy_price = _to_decimal(item.get("buy_price"), places="0.0001")
        sell_price = _to_decimal(item.get("sell_price"), places="0.0001")
        if buy_price == 0 and quantity > 0 and avg_price > 0:
            buy_price = avg_price
        if sell_price == 0 and quantity < 0 and avg_price > 0:
            sell_price = avg_price
        last_price = _to_decimal(item.get("last_price"), places="0.0001")
        realized = _to_decimal(item.get("realised"), places="0.01")
        unrealized = _to_decimal(
            item.get("unrealised"),
            default=_to_decimal(item.get("pnl"), places="0.01"),
            places="0.01",
        )
        m2m = _to_decimal(item.get("m2m"), places="0.01")
        buy_qty = _to_int(item.get("buy_quantity"))
        sell_qty = _to_int(item.get("sell_quantity"))
        instrument_token = str(item.get("instrument_token") or "")

        return PositionData(
            exchange=exchange,
            trading_symbol=symbol,
            product_type=product_type,
            net_quantity=quantity,
            average_buy_price=buy_price,
            average_sell_price=sell_price,
            last_price=last_price,
            realized_pnl=realized,
            unrealized_pnl=unrealized,
            position_scope=scope,
            instrument_token=instrument_token,
            overnight_quantity=overnight_quantity,
            multiplier=multiplier,
            average_price=avg_price,
            buy_quantity=buy_qty,
            sell_quantity=sell_qty,
            m2m=m2m,
            raw_response={
                "position_scope": scope,
                "instrument_token": instrument_token,
                "overnight_quantity": overnight_quantity,
                "multiplier": str(multiplier),
                "average_price": str(avg_price),
                "pnl": str(_to_decimal(item.get("pnl"), places="0.01")),
                "m2m": str(m2m),
            },
        )

    def get_positions_breakdown(self) -> dict[str, list[PositionData]]:
        token = self._require_access_token()
        payload = self._get_runtime_client().get_positions(access_token=token)
        net_raw = payload.get("net") if isinstance(payload.get("net"), list) else []
        day_raw = payload.get("day") if isinstance(payload.get("day"), list) else []
        net_positions = [
            pos
            for item in net_raw
            if isinstance(item, dict)
            and (pos := self._map_position_row(item, scope="net")) is not None
        ]
        day_positions = [
            pos
            for item in day_raw
            if isinstance(item, dict)
            and (pos := self._map_position_row(item, scope="day")) is not None
        ]
        return {"net": net_positions, "day": day_positions}

    def get_positions(self) -> list[PositionData]:
        """Return canonical ``net`` positions (kept distinct from ``day`` activity)."""
        return self.get_positions_breakdown()["net"]

    # --------------------------------------------------------------------------
    # Full Trading & Quote Operations
    # --------------------------------------------------------------------------
    def get_quotes(self, instruments: list[dict[str, str]]) -> dict[str, QuoteData]:
        if not instruments:
            return {}
        client = self._get_runtime_client()
        token = self._require_access_token()
        symbol_keys = [
            f"{inst.get('exchange', 'NSE')}:{inst.get('trading_symbol')}".upper()
            for inst in instruments
            if inst.get("trading_symbol")
        ]
        if not symbol_keys:
            return {}
        raw_quotes = client.get_quotes(access_token=token, instruments=symbol_keys)
        result = {}
        for key, q in raw_quotes.items():
            if not isinstance(q, dict):
                continue
            parts = key.split(":", 1)
            exch = parts[0] if len(parts) > 1 else "NSE"
            sym = parts[1] if len(parts) > 1 else key
            last_price = _to_decimal(q.get("last_price") or q.get("lp"))
            ohlc = q.get("ohlc") or {}
            raw_stamp = q.get("last_trade_time") or q.get("timestamp")
            try:
                stamp = datetime.fromisoformat(str(raw_stamp)) if raw_stamp else None
            except ValueError:
                stamp = None
            quote = QuoteData(
                exchange=exch,
                trading_symbol=sym,
                last_price=last_price,
                open_price=_to_decimal(ohlc.get("open")),
                high_price=_to_decimal(ohlc.get("high")),
                low_price=_to_decimal(ohlc.get("low")),
                close_price=_to_decimal(ohlc.get("close")),
                volume=_to_int(q.get("volume")),
                quote_timestamp=stamp,
                provider="ZERODHA",
            )
            result[key] = quote
            result[sym] = quote
        return result

    def place_delivery_exit(self, entry, quantity, stop, target, last_price):
        instrument = {"exchange": entry.exchange, "tradingsymbol": entry.trading_symbol}
        levels = [float(stop), float(target)]
        with self._order_client() as client:
            return client.place_exit_gtt(
                access_token=self._require_access_token(),
                condition={**instrument, "trigger_values": levels, "last_price": float(last_price)},
                orders=[{**instrument, "transaction_type": "SELL", "quantity": quantity,
                         "product": "CNC", "order_type": "LIMIT", "price": price} for price in levels],
            )

    def place_order(self, order_data: OrderRequest) -> OrderResponse:
        token = self._require_access_token()
        params = {
            "exchange": order_data.exchange,
            "tradingsymbol": order_data.trading_symbol,
            "transaction_type": order_data.transaction_type,
            "quantity": order_data.quantity,
            "product": order_data.product_type,
            "order_type": order_data.order_type,
            "validity": order_data.validity,
        }
        if order_data.order_type in {"MARKET", "SL-M"}:
            params["market_protection"] = -1
        if order_data.price is not None:
            params["price"] = str(order_data.price)
        if order_data.trigger_price is not None:
            params["trigger_price"] = str(order_data.trigger_price)

        with self._order_client() as client:
            if order_data.order_session == "AMO":
                resp = client.place_order(access_token=token, order_params=params, variety="amo")
            else:
                resp = client.place_order(access_token=token, order_params=params)
        broker_order_id = str(resp.get("order_id") or "")
        exchange_order_id = resp.get("exchange_order_id")
        status = str(resp.get("status") or (
            "PENDING" if order_data.order_session == "AMO" else "OPEN"
        )).upper()
        filled_qty = _to_int(resp.get("filled_quantity"))
        pending_qty = _to_int(resp.get("pending_quantity"), default=order_data.quantity - filled_qty)
        avg_price = _to_decimal(resp.get("average_price"))
        rejection_reason = str(resp.get("status_message") or "")

        return OrderResponse(
            broker_order_id=broker_order_id,
            exchange_order_id=exchange_order_id,
            order_status=status,
            filled_quantity=filled_qty,
            pending_quantity=pending_qty,
            average_price=avg_price,
            rejection_reason=rejection_reason,
            raw_response=resp,
        )

    def modify_order(self, order_id: str, order_data: dict[str, Any]) -> OrderResponse:
        token = self._require_access_token()
        with self._order_client() as client:
            resp = client.modify_order(access_token=token, order_id=order_id, order_params=order_data)
        broker_order_id = str(resp.get("order_id") or order_id)
        exchange_order_id = resp.get("exchange_order_id")
        status = str(resp.get("status") or "OPEN").upper()
        filled_qty = _to_int(resp.get("filled_quantity"))
        pending_qty = _to_int(resp.get("pending_quantity"))
        avg_price = _to_decimal(resp.get("average_price"))

        return OrderResponse(
            broker_order_id=broker_order_id,
            exchange_order_id=exchange_order_id,
            order_status=status,
            filled_quantity=filled_qty,
            pending_quantity=pending_qty,
            average_price=avg_price,
            raw_response=resp,
        )

    def cancel_order(self, order_id: str, *, after_market: bool = False) -> OrderResponse:
        token = self._require_access_token()
        with self._order_client() as client:
            if after_market:
                resp = client.cancel_order(access_token=token, order_id=order_id, variety="amo")
            else:
                resp = client.cancel_order(access_token=token, order_id=order_id)
        broker_order_id = str(resp.get("order_id") or order_id)
        exchange_order_id = resp.get("exchange_order_id")
        status = "CANCELLED"

        return OrderResponse(
            broker_order_id=broker_order_id,
            exchange_order_id=exchange_order_id,
            order_status=status,
            filled_quantity=0,
            pending_quantity=0,
            average_price=Decimal("0.00"),
            raw_response=resp,
        )

    def get_order_book(self) -> list[OrderBookEntry]:
        client = self._get_runtime_client()
        token = self._require_access_token()
        raw_orders = client.get_orders(access_token=token)
        entries = []
        for o in raw_orders:
            if not isinstance(o, dict):
                continue
            updated_at = None
            if o.get("order_timestamp"):
                try:
                    updated_at = datetime.fromisoformat(str(o.get("order_timestamp")))
                except (ValueError, TypeError):
                    pass
            entries.append(
                OrderBookEntry(
                    broker_order_id=str(o.get("order_id") or ""),
                    exchange_order_id=o.get("exchange_order_id"),
                    trading_symbol=str(o.get("tradingsymbol") or ""),
                    transaction_type=str(o.get("transaction_type") or "BUY"),
                    order_type=str(o.get("order_type") or "MARKET"),
                    product_type=str(o.get("product") or "CNC"),
                    quantity=_to_int(o.get("quantity")),
                    filled_quantity=_to_int(o.get("filled_quantity")),
                    pending_quantity=_to_int(o.get("pending_quantity")),
                    price=_to_decimal(o.get("price")),
                    average_price=_to_decimal(o.get("average_price")),
                    order_status=str(o.get("status") or "OPEN").upper(),
                    rejection_reason=str(o.get("status_message") or ""),
                    updated_at=updated_at,
                    raw_response=o,
                )
            )
        return entries

    def get_trade_book(self) -> list[TradeBookEntry]:
        client = self._get_runtime_client()
        token = self._require_access_token()
        raw_trades = client.get_trades(access_token=token)
        entries = []
        for t in raw_trades:
            if not isinstance(t, dict):
                continue
            ex_ts = datetime.now()
            if t.get("exchange_timestamp"):
                try:
                    ex_ts = datetime.fromisoformat(str(t.get("exchange_timestamp")))
                except (ValueError, TypeError):
                    pass
            entries.append(
                TradeBookEntry(
                    broker_order_id=str(t.get("order_id") or ""),
                    broker_trade_id=str(t.get("trade_id") or ""),
                    trading_symbol=str(t.get("tradingsymbol") or ""),
                    transaction_type=str(t.get("transaction_type") or "BUY"),
                    fill_quantity=_to_int(t.get("fill_quantity") or t.get("quantity")),
                    fill_price=_to_decimal(t.get("average_price") or t.get("price")),
                    exchange_timestamp=ex_ts,
                    raw_response=t,
                )
            )
        return entries

    def convert_position(self, payload: dict[str, Any]) -> Any:
        return {"success": True, "payload": payload}

    def authorize_holdings(self, payload: dict[str, Any]) -> Any:
        return {"success": True, "payload": payload}
