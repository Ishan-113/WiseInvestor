"""Zerodha Kite Connect v3 adapter (authentication and read-only account data only)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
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
        api_key = str(getattr(settings, "ZERODHA_API_KEY", "") or "").strip()
        api_secret = str(getattr(settings, "ZERODHA_API_SECRET", "") or "").strip()
        redirect_url = str(getattr(settings, "ZERODHA_REDIRECT_URL", "") or "").strip()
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
        try:
            timeout_seconds = float(timeout_raw or 10.0)
        except (TypeError, ValueError):
            timeout_seconds = 10.0
        return {
            "api_key": api_key,
            "api_secret": api_secret,
            "redirect_url": redirect_url,
            "api_base_url": api_base_url,
            "login_url": login_url,
            "timeout_seconds": timeout_seconds,
        }

    @classmethod
    def is_configured(cls, configuration: dict[str, Any] | None = None) -> bool:
        resolved = cls._resolve_server_config(configuration)
        return bool(
            resolved["api_key"]
            and resolved["api_secret"]
            and resolved["api_base_url"].lower().startswith("https://")
            and resolved["login_url"].lower().startswith("https://")
        )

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
            quotes=False,
            historical_data=False,
            websocket=False,
            orders=False,
            order_modify=False,
            order_cancel=False,
            position_convert=False,
            holdings_authorize=False,
        )

    @classmethod
    def _build_client(
        cls, configuration: dict[str, Any] | None = None, *, require_secret: bool = False
    ) -> ZerodhaKiteClient:
        resolved = cls._resolve_server_config(configuration)
        if not resolved["api_key"] or (require_secret and not resolved["api_secret"]):
            raise BrokerConfigurationError(
                message="Zerodha Kite Connect API credentials are not configured on the server.",
                code="BROKER_NOT_CONFIGURED",
            )
        return ZerodhaKiteClient(
            api_key=resolved["api_key"],
            api_secret=resolved["api_secret"],
            api_base_url=resolved["api_base_url"],
            login_url=resolved["login_url"],
            timeout_seconds=resolved["timeout_seconds"],
        )

    @classmethod
    def build_authorization_url(
        cls,
        *,
        state: str,
        login_url: str = "",
        configuration: dict[str, Any] | None = None,
    ) -> str:
        merged = dict(configuration or {})
        if login_url and "login_url" not in merged:
            merged["login_url"] = login_url
        if not cls.is_configured(merged):
            raise BrokerConfigurationError(
                message="Zerodha Kite Connect API credentials are not configured on the server.",
                code="BROKER_NOT_CONFIGURED",
            )
        client = cls._build_client(merged, require_secret=True)
        return client.build_login_url(state=state)

    def _get_runtime_client(self) -> ZerodhaKiteClient:
        return self._build_client(self.configuration, require_secret=False)

    def _require_access_token(self) -> str:
        token = (self.access_token or "").strip()
        if not token:
            raise BrokerSessionExpiredError(
                message="Zerodha access token is missing. Reconnect the account.",
                code="BROKER_RECONNECT_REQUIRED",
            )
        return token

    def authenticate(self, user: Any, credentials: dict[str, Any]) -> BrokerAuthResult:
        client = self._build_client(self.configuration, require_secret=True)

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
        if not self.access_token or not self.is_configured(self.configuration):
            return False
        try:
            self.get_profile()
            return True
        except BrokerSessionExpiredError:
            return False

    def invalidate_session(self) -> bool:
        if not self.access_token or not self.is_configured(self.configuration):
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
    # Explicitly Disabled Read-Only Boundaries (Zero Trading Requests)
    # --------------------------------------------------------------------------
    def get_quotes(self, instruments: list[dict[str, str]]) -> dict[str, QuoteData]:
        raise BrokerOperationNotSupportedError(
            message="Market quotes are not enabled for Zerodha in read-only account mode.",
            code="BROKER_QUOTES_NOT_SUPPORTED",
        )

    def place_order(self, order_data: OrderRequest) -> OrderResponse:
        raise BrokerOperationNotSupportedError(
            message="Zerodha order placement is disabled in WiseInvestor read-only mode.",
            code="BROKER_TRADING_NOT_SUPPORTED",
        )

    def modify_order(self, order_id: str, order_data: dict[str, Any]) -> OrderResponse:
        raise BrokerOperationNotSupportedError(
            message="Zerodha order modification is disabled in WiseInvestor read-only mode.",
            code="BROKER_TRADING_NOT_SUPPORTED",
        )

    def cancel_order(self, order_id: str) -> OrderResponse:
        raise BrokerOperationNotSupportedError(
            message="Zerodha order cancellation is disabled in WiseInvestor read-only mode.",
            code="BROKER_TRADING_NOT_SUPPORTED",
        )

    def get_order_book(self) -> list[OrderBookEntry]:
        raise BrokerOperationNotSupportedError(
            message="Zerodha order book access is disabled in WiseInvestor read-only mode.",
            code="BROKER_TRADING_NOT_SUPPORTED",
        )

    def get_trade_book(self) -> list[TradeBookEntry]:
        raise BrokerOperationNotSupportedError(
            message="Zerodha trade book access is disabled in WiseInvestor read-only mode.",
            code="BROKER_TRADING_NOT_SUPPORTED",
        )

    def convert_position(self, payload: dict[str, Any]) -> Any:
        raise BrokerOperationNotSupportedError(
            message="Zerodha position conversion is disabled in WiseInvestor read-only mode.",
            code="BROKER_TRADING_NOT_SUPPORTED",
        )

    def authorize_holdings(self, payload: dict[str, Any]) -> Any:
        raise BrokerOperationNotSupportedError(
            message="Zerodha holdings authorization is disabled in WiseInvestor read-only mode.",
            code="BROKER_TRADING_NOT_SUPPORTED",
        )
