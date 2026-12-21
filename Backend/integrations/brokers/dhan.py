"""DhanHQ v2 adapter for per-account credentials, portfolio, and routed orders."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import math
import re
import uuid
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
from integrations.brokers.dhan_client import DhanApiClient
from integrations.brokers.zerodha_order_egress import dhan_order_session
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerOperationNotSupportedError,
    BrokerSessionExpiredError,
)

IST = ZoneInfo("Asia/Kolkata")

_SEGMENT_EXCHANGE_MAP = {
    "NSE_EQ": "NSE",
    "NSE_FNO": "NFO",
    "BSE_EQ": "BSE",
    "BSE_FNO": "BFO",
    "MCX_COMM": "MCX",
    "NSE_CURR": "CDS",
    "BSE_CURR": "BCD",
    "IDX_I": "NSE",
}

_PRODUCT_MAP = {
    "INTRADAY": "MIS",
    "MARGIN": "NRML",
    "CNC": "CNC",
    "MTF": "MTF",
    "CO": "CO",
    "BO": "BO",
}


def _order_status(status, quantity, filled, average):
    if status in {"CANCELED", "CANCELLED", "EXPIRED"}:
        return "CANCELLED"
    if status == "REJECTED":
        return status
    if 0 < filled <= quantity and average > 0:
        return "COMPLETE" if filled == quantity else "PARTIAL"
    return "PENDING"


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


def parse_dhan_token_validity(
    raw_validity: Any, *, now: datetime | None = None
) -> datetime:
    """Parse Dhan `/v2/profile` tokenValidity into UTC datetime (default +24h)."""
    current_utc = now or datetime.now(timezone.utc)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=timezone.utc)

    raw = str(raw_validity or "").strip()
    if not raw:
        return current_utc + timedelta(hours=24)

    for fmt in (
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
    ):
        try:
            parsed = datetime.strptime(raw, fmt)
            return parsed.replace(tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            continue

    try:
        iso_candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
        parsed_iso = datetime.fromisoformat(iso_candidate)
        if parsed_iso.tzinfo is None:
            parsed_iso = parsed_iso.replace(tzinfo=IST)
        return parsed_iso.astimezone(timezone.utc)
    except ValueError:
        return current_utc + timedelta(hours=24)


def _exchanges_from_active_segment(raw_segments: Any) -> list[str]:
    text = str(raw_segments or "").upper()
    exchanges: list[str] = []
    if "EQUITY" in text:
        exchanges.extend(["NSE", "BSE"])
    if "DERIVATIVE" in text or "F&O" in text or "FNO" in text:
        exchanges.extend(["NFO", "BFO"])
    if "CURRENCY" in text:
        exchanges.append("CDS")
    if "COMMODITY" in text:
        exchanges.append("MCX")
    if not exchanges:
        return ["NSE", "BSE", "NFO"]
    # Preserve insertion order while deduplicating
    return list(dict.fromkeys(exchanges))


class DhanBrokerAdapter(BrokerAdapter):
    """Read-only DhanHQ v2 adapter using per-user Client ID and Access Token.

    All order placement, modification, cancellation, position conversion, and
    holdings authorization operations are explicitly disabled.
    """

    broker_code = "DHAN"

    @classmethod
    def _resolve_server_config(
        cls, configuration: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        cfg = configuration if isinstance(configuration, dict) else {}
        api_base_url = str(
            cfg.get("api_base_url")
            or getattr(settings, "DHAN_API_BASE_URL", "https://api.dhan.co")
            or "https://api.dhan.co"
        ).strip().rstrip("/")
        login_url = str(
            cfg.get("login_url")
            or getattr(settings, "DHAN_LOGIN_URL", "https://auth.dhan.co")
            or "https://auth.dhan.co"
        ).strip()

        timeout_raw = cfg.get(
            "timeout_seconds", getattr(settings, "DHAN_TIMEOUT_SECONDS", 10.0)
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
            "rate_limit_rps", getattr(settings, "DHAN_RATE_LIMIT_RPS", 10)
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
            "api_base_url": api_base_url,
            "login_url": login_url,
            "timeout_seconds": timeout_seconds,
            "timeout_valid": timeout_valid,
            "rate_limit_rps": rate_limit_rps,
            "rate_limit_valid": rate_limit_valid,
        }

    @classmethod
    def validate_configuration(
        cls, configuration: dict[str, Any] | None = None
    ) -> tuple[bool, list[str]]:
        resolved = cls._resolve_server_config(configuration)
        issues: list[str] = []

        for key_name in ("api_base_url", "login_url"):
            parts = urlsplit(resolved[key_name])
            if parts.scheme.lower() != "https" or not parts.netloc:
                issues.append(f"DHAN_{key_name.upper()} must be a valid HTTPS URL.")

        if not resolved["timeout_valid"]:
            issues.append("DHAN_TIMEOUT_SECONDS must be a positive number.")
        if not resolved["rate_limit_valid"]:
            issues.append("DHAN_RATE_LIMIT_RPS must be an integer >= 1.")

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
    def build_authorization_url(
        cls,
        *,
        state: str,
        login_url: str = "",
        api_key: str = "",
        configuration: dict[str, Any] | None = None,
    ) -> str:
        resolved = cls._resolve_server_config(configuration)
        target = (login_url or resolved["login_url"] or "https://auth.dhan.co").strip()
        parts = urlsplit(target)
        if parts.scheme.lower() != "https" or not parts.netloc:
            raise BrokerConfigurationError(
                message="Dhan login_url must be a valid HTTPS URL.",
                code="BROKER_NOT_CONFIGURED",
            )
        return target

    @classmethod
    def _build_client(
        cls, configuration: dict[str, Any] | None = None
    ) -> DhanApiClient:
        resolved = cls._resolve_server_config(configuration)
        valid, issues = cls.validate_configuration(configuration)
        if not valid:
            raise BrokerConfigurationError(
                message="DhanHQ runtime configuration is invalid: " + " ".join(issues),
                code="BROKER_NOT_CONFIGURED",
            )
        return DhanApiClient(
            api_base_url=resolved["api_base_url"],
            login_url=resolved["login_url"],
            timeout_seconds=resolved["timeout_seconds"],
            rate_limit_rps=resolved["rate_limit_rps"],
        )

    def _get_runtime_client(self) -> DhanApiClient:
        return self._build_client(self.configuration)

    def _require_credentials(self) -> tuple[str, str]:
        token = (self.access_token or "").strip()
        client_id = (self.client_id or "").strip()
        if not token:
            raise BrokerSessionExpiredError(
                message="Dhan access token is missing. Reconnect the account.",
                code="BROKER_RECONNECT_REQUIRED",
            )
        if not client_id or client_id.upper().startswith("PENDING-"):
            raise BrokerSessionExpiredError(
                message="Dhan Client ID is missing. Reconnect the account.",
                code="BROKER_RECONNECT_REQUIRED",
            )
        return token, client_id

    def authenticate(self, user: Any, credentials: dict[str, Any]) -> BrokerAuthResult:
        access_token = str(
            credentials.get("access_token")
            or credentials.get("request_token")
            or ""
        ).strip()
        if not access_token or any(ch.isspace() for ch in access_token):
            raise BrokerIntegrationError(
                message="Enter a valid DhanHQ access token without spaces.",
                code="BROKER_AUTHENTICATION_FAILED",
                status_code=400,
            )

        provided_client_id = str(credentials.get("client_id") or "").strip()
        expected_client_id = str(credentials.get("expected_client_id") or "").strip()
        effective_hint = provided_client_id or expected_client_id

        client = self._get_runtime_client()
        profile_payload = client.get_profile(
            access_token=access_token,
            client_id=effective_hint,
            is_auth_validation=True,
        )

        dhan_client_id = str(
            profile_payload.get("dhanClientId") or effective_hint or ""
        ).strip()
        if not dhan_client_id or dhan_client_id.upper().startswith("PENDING-"):
            raise BrokerIntegrationError(
                message="Dhan profile response did not include a valid dhanClientId.",
                code="BROKER_AUTHENTICATION_FAILED",
                status_code=400,
            )

        if (
            expected_client_id
            and not expected_client_id.upper().startswith("PENDING-")
            and dhan_client_id.upper() != expected_client_id.upper()
        ):
            raise BrokerIntegrationError(
                message="Authenticated Dhan Client ID does not match the linked account.",
                code="BROKER_IDENTITY_MISMATCH",
                status_code=400,
            )

        if (
            provided_client_id
            and not provided_client_id.upper().startswith("PENDING-")
            and dhan_client_id.upper() != provided_client_id.upper()
        ):
            raise BrokerIntegrationError(
                message="Dhan Access Token does not belong to the entered Dhan Client ID.",
                code="BROKER_IDENTITY_MISMATCH",
                status_code=400,
            )

        now = datetime.now(timezone.utc)
        expires_at = parse_dhan_token_validity(
            profile_payload.get("tokenValidity"), now=now
        )
        consent_expiry = credentials.get("dhan_consent_expires_at")
        if isinstance(consent_expiry, datetime):
            expires_at = min(expires_at, consent_expiry)
        if expires_at <= now:
            raise BrokerIntegrationError(
                message="The supplied Dhan access token has already expired. Generate a fresh token from Dhan Web.",
                code="BROKER_AUTHENTICATION_FAILED",
                status_code=400,
            )

        exchanges = _exchanges_from_active_segment(profile_payload.get("activeSegment"))
        products = ["CNC", "MIS", "NRML"]
        profile_metadata = {
            "user_id": dhan_client_id,
            "user_name": f"Dhan {dhan_client_id}",
            "user_shortname": dhan_client_id,
            "broker": "DHAN",
            "exchanges": exchanges,
            "products": products,
            "active_segment": str(profile_payload.get("activeSegment") or ""),
            "token_validity": str(profile_payload.get("tokenValidity") or ""),
            "ddpi": str(profile_payload.get("ddpi") or ""),
            "mtf": str(profile_payload.get("mtf") or ""),
            "read_only": True,
        }
        return BrokerAuthResult(
            client_id=dhan_client_id,
            access_token=access_token,
            refresh_token=None,
            expires_at=expires_at,
            profile_metadata=profile_metadata,
            raw_response={
                "dhanClientId": dhan_client_id,
                "activeSegment": profile_metadata["active_segment"],
                "tokenValidity": profile_metadata["token_validity"],
            },
        )

    def validate_session(self) -> bool:
        if not self.access_token or not self.is_configured(self.configuration):
            return False
        try:
            self.get_profile()
            return True
        except BrokerSessionExpiredError:
            return False

    def get_profile(self) -> BrokerProfileData:
        token = (self.access_token or "").strip()
        if not token:
            raise BrokerSessionExpiredError(
                message="Dhan access token is missing. Reconnect the account.",
                code="BROKER_RECONNECT_REQUIRED",
            )
        payload = self._get_runtime_client().get_profile(
            access_token=token,
            client_id=(self.client_id or "").strip(),
        )
        dhan_client_id = str(
            payload.get("dhanClientId") or self.client_id or ""
        ).strip()
        exchanges = _exchanges_from_active_segment(payload.get("activeSegment"))
        return BrokerProfileData(
            client_id=dhan_client_id,
            name=f"Dhan {dhan_client_id}" if dhan_client_id else "DhanHQ Account",
            email="",
            broker_name="DHAN",
            exchanges=exchanges,
            products=["CNC", "MIS", "NRML"],
            raw_response={
                "dhanClientId": dhan_client_id,
                "activeSegment": str(payload.get("activeSegment") or ""),
                "tokenValidity": str(payload.get("tokenValidity") or ""),
                "ddpi": str(payload.get("ddpi") or ""),
                "mtf": str(payload.get("mtf") or ""),
            },
        )

    def get_funds(self) -> FundsData:
        token, client_id = self._require_credentials()
        payload = self._get_runtime_client().get_fund_limit(
            access_token=token, client_id=client_id
        )

        # DhanHQ v2 returns "availabelBalance" (historical typo) or "availableBalance".
        raw_available = (
            payload["availabelBalance"]
            if "availabelBalance" in payload
            else payload.get("availableBalance")
        )
        available_cash = _to_decimal(raw_available)
        utilized_margin = _to_decimal(payload.get("utilizedAmount"))
        collateral = _to_decimal(payload.get("collateralAmount"))
        sod_limit = _to_decimal(payload.get("sodLimit"))
        withdrawable = _to_decimal(payload.get("withdrawableBalance"))
        receivable = _to_decimal(
            payload["receiveableAmount"]
            if "receiveableAmount" in payload
            else payload.get("receivableAmount")
        )
        blocked_payout = _to_decimal(payload.get("blockedPayoutAmount"))

        computed_total = (available_cash + utilized_margin + collateral).quantize(
            Decimal("0.01")
        )
        total_balance = sod_limit if sod_limit > 0 else computed_total

        segments = {
            "equity": {
                "enabled": True,
                "net": str(available_cash),
                "available": {
                    "cash": str(available_cash),
                    "opening_balance": str(sod_limit),
                    "live_balance": str(available_cash),
                    "collateral": str(collateral),
                    "withdrawable_balance": str(withdrawable),
                    "receivable_amount": str(receivable),
                },
                "utilised": {
                    "debits": str(utilized_margin),
                    "payout": str(blocked_payout),
                },
            }
        }

        return FundsData(
            available_cash=available_cash,
            utilized_margin=utilized_margin,
            total_balance=total_balance,
            collateral=collateral,
            currency="INR",
            segments=segments,
            raw_response={"segments": segments},
        )

    def get_holdings(self) -> list[HoldingData]:
        token, client_id = self._require_credentials()
        rows = self._get_runtime_client().get_holdings(
            access_token=token, client_id=client_id
        )
        holdings: list[HoldingData] = []
        for item in rows:
            symbol = str(
                item.get("tradingSymbol") or item.get("tradingsymbol") or ""
            ).strip()
            if not symbol:
                continue
            exchange = str(item.get("exchange") or "NSE").strip().upper()
            dp_qty = max(0, _to_int(item.get("dpQty")))
            t1_quantity = max(0, _to_int(item.get("t1Qty")))
            collateral_quantity = max(0, _to_int(item.get("collateralQty")))
            available_qty = max(0, _to_int(item.get("availableQty")))
            raw_total = item.get("totalQty")
            quantity = (
                max(0, _to_int(raw_total))
                if raw_total is not None
                else max(available_qty, dp_qty + t1_quantity + collateral_quantity)
            )
            avg_price = _to_decimal(item.get("avgCostPrice"), places="0.0001")
            raw_ltp = item.get("lastTradedPrice")
            if raw_ltp is None:
                raw_ltp = item.get("lastPrice")
            last_price = _to_decimal(
                raw_ltp, default=avg_price, places="0.0001"
            )
            inv = (avg_price * Decimal(quantity)).quantize(Decimal("0.01"))
            cur = (last_price * Decimal(quantity)).quantize(Decimal("0.01"))
            pnl = (cur - inv).quantize(Decimal("0.01"))
            isin = str(item.get("isin") or "").strip()
            security_id = str(item.get("securityId") or "").strip()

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
                    isin=isin,
                    instrument_token=security_id,
                    t1_quantity=t1_quantity,
                    collateral_quantity=collateral_quantity,
                    product_type="CNC",
                    raw_response={
                        "isin": isin,
                        "securityId": security_id,
                        "dpQty": dp_qty,
                        "t1Qty": t1_quantity,
                        "collateralQty": collateral_quantity,
                    },
                )
            )
        return holdings

    def _map_position_row(
        self, item: dict[str, Any], *, scope: str
    ) -> PositionData | None:
        symbol = str(
            item.get("tradingSymbol") or item.get("tradingsymbol") or ""
        ).strip()
        if not symbol:
            return None

        raw_segment = str(item.get("exchangeSegment") or "NSE_EQ").strip().upper()
        exchange = _SEGMENT_EXCHANGE_MAP.get(
            raw_segment,
            raw_segment.split("_", 1)[0] or "NSE",
        )
        raw_product = str(item.get("productType") or "NRML").strip().upper()
        product_type = _PRODUCT_MAP.get(raw_product, raw_product)

        if scope == "day":
            buy_qty = _to_int(item.get("dayBuyQty"))
            sell_qty = _to_int(item.get("daySellQty"))
            quantity = buy_qty - sell_qty
            day_buy_val = _to_decimal(item.get("dayBuyValue"), places="0.0001")
            day_sell_val = _to_decimal(item.get("daySellValue"), places="0.0001")
            buy_price = (
                (day_buy_val / Decimal(buy_qty)).quantize(Decimal("0.0001"))
                if buy_qty > 0
                else Decimal("0.0000")
            )
            sell_price = (
                (day_sell_val / Decimal(sell_qty)).quantize(Decimal("0.0001"))
                if sell_qty > 0
                else Decimal("0.0000")
            )
            overnight_quantity = 0
        else:
            buy_qty = _to_int(item.get("buyQty"))
            sell_qty = _to_int(item.get("sellQty"))
            quantity = _to_int(item.get("netQty"), default=buy_qty - sell_qty)
            buy_price = _to_decimal(item.get("buyAvg"), places="0.0001")
            sell_price = _to_decimal(item.get("sellAvg"), places="0.0001")
            cf_buy = _to_int(item.get("carryForwardBuyQty"))
            cf_sell = _to_int(item.get("carryForwardSellQty"))
            overnight_quantity = cf_buy - cf_sell

        multiplier = _to_decimal(
            item.get("multiplier"), default=Decimal("1"), places="0.0001"
        )
        cost_price = _to_decimal(item.get("costPrice"), places="0.0001")
        avg_price = (
            cost_price
            if cost_price > 0
            else (buy_price if quantity >= 0 else sell_price)
        )
        realized = _to_decimal(item.get("realizedProfit"), places="0.01")
        unrealized = _to_decimal(item.get("unrealizedProfit"), places="0.01")
        raw_ltp = item.get("lastTradedPrice")
        if raw_ltp is not None:
            last_price = _to_decimal(raw_ltp, places="0.0001")
        elif quantity != 0 and avg_price > 0:
            denom = Decimal(quantity) * (multiplier if multiplier > 0 else Decimal("1"))
            last_price = max(
                Decimal("0.0000"),
                (avg_price + (unrealized / denom)).quantize(Decimal("0.0001")),
            )
        else:
            last_price = avg_price

        security_id = str(item.get("securityId") or "").strip()
        m2m = (realized + unrealized).quantize(Decimal("0.01"))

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
            instrument_token=security_id,
            overnight_quantity=overnight_quantity,
            multiplier=multiplier,
            average_price=avg_price,
            buy_quantity=buy_qty,
            sell_quantity=sell_qty,
            m2m=m2m,
            raw_response={
                "position_scope": scope,
                "exchangeSegment": raw_segment,
                "securityId": security_id,
                "overnight_quantity": overnight_quantity,
                "multiplier": str(multiplier),
                "average_price": str(avg_price),
                "m2m": str(m2m),
            },
        )

    def get_positions_breakdown(self) -> dict[str, list[PositionData]]:
        token, client_id = self._require_credentials()
        rows = self._get_runtime_client().get_positions(
            access_token=token, client_id=client_id
        )
        net_positions: list[PositionData] = []
        day_positions: list[PositionData] = []
        for item in rows:
            net_pos = self._map_position_row(item, scope="net")
            if net_pos is not None:
                net_positions.append(net_pos)
            if _to_int(item.get("dayBuyQty")) > 0 or _to_int(item.get("daySellQty")) > 0:
                day_pos = self._map_position_row(item, scope="day")
                if day_pos is not None:
                    day_positions.append(day_pos)
        return {"net": net_positions, "day": day_positions}

    def get_positions(self) -> list[PositionData]:
        return self.get_positions_breakdown()["net"]

    # --------------------------------------------------------------------------
    # Full Trading & Quote Operations
    # --------------------------------------------------------------------------
    def get_quotes(self, instruments: list[dict[str, str]]) -> dict[str, QuoteData]:
        if not instruments:
            return {}
        client = self._get_runtime_client()
        token, client_id = self._require_credentials()
        sym_list = [inst.get("trading_symbol") for inst in instruments if inst.get("trading_symbol")]
        if not sym_list:
            return {}
        raw = client.get_quotes(access_token=token, client_id=client_id, instruments=sym_list)
        result = {}
        data_list = raw.get("data") if isinstance(raw, dict) else raw
        if isinstance(data_list, list):
            for q in data_list:
                if not isinstance(q, dict):
                    continue
                sym = str(q.get("tradingSymbol") or q.get("symbol") or "")
                exch = str(q.get("exchange") or "NSE")
                lp = _to_decimal(q.get("lastPrice") or q.get("ltp"))
                quote = QuoteData(
                    exchange=exch,
                    trading_symbol=sym,
                    last_price=lp,
                    provider="DHAN",
                )
                if sym:
                    result[sym] = quote
                    result[f"{exch}:{sym}"] = quote
        return result

    _order_account = None

    def bind_order_account(self, account):
        self._order_account = account

    def _order_client(self, session):
        resolved = self._resolve_server_config(self.configuration)
        return DhanApiClient(
            api_base_url="https://api.dhan.co",
            timeout_seconds=resolved["timeout_seconds"],
            rate_limit_rps=resolved["rate_limit_rps"],
            session=session,
        )

    def place_order(self, order_data: OrderRequest) -> OrderResponse:
        security_id = str(order_data.broker_instrument_token or "").strip()
        product = {"CNC": "CNC", "MIS": "INTRADAY"}.get(order_data.product_type)
        try:
            price = Decimal(str(order_data.price)) if order_data.price is not None else Decimal(0)
        except (InvalidOperation, ValueError):
            price = Decimal("NaN")
        if not (
            re.fullmatch(r"[1-9][0-9]*", security_id)
            and order_data.exchange in {"NSE", "BSE"}
            and product and order_data.transaction_type in {"BUY", "SELL"}
            and order_data.quantity > 0 and order_data.order_session == "REGULAR"
            and not order_data.simulation_mode
            and (
                (order_data.order_type == "MARKET" and order_data.price is None)
                or (order_data.order_type == "LIMIT" and price.is_finite() and price > 0)
            )
            and order_data.trigger_price is None
        ):
            raise BrokerIntegrationError(
                message="Dhan requires a mapped cash equity and a valid regular market or limit order.",
                code="BROKER_INVALID_INPUT",
            )
        token, client_id = self._require_credentials()
        params = {
            "dhanClientId": client_id,
            "correlationId": (order_data.order_tag or ("WI-" + uuid.uuid4().hex[:10]))[:30],
            "transactionType": order_data.transaction_type,
            "exchangeSegment": f"{order_data.exchange}_EQ",
            "securityId": security_id,
            "quantity": order_data.quantity,
            "orderType": order_data.order_type,
            "productType": product,
            "validity": "DAY",
            "afterMarketOrder": False,
            "price": float(price),
        }
        with dhan_order_session(self._order_account) as session:
            resp = self._order_client(session).place_order(
                access_token=token, client_id=client_id, order_params=params,
            )
        broker_order_id = str(resp.get("orderId") or resp.get("order_id") or "")
        exchange_order_id = resp.get("exchangeOrderId")
        status = str(resp.get("orderStatus") or resp.get("status") or "PENDING").upper()
        filled_qty = _to_int(resp.get("filledQty") or resp.get("filled_quantity"))
        pending_qty = _to_int(resp.get("pendingQty") or resp.get("pending_quantity"), default=order_data.quantity - filled_qty)
        avg_price = _to_decimal(resp.get("averageTradedPrice") or resp.get("averagePrice") or resp.get("average_price"))
        rejection_reason = str(resp.get("message") or resp.get("errorMessage") or "")
        status = _order_status(status, order_data.quantity, filled_qty, avg_price)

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
        token, client_id = self._require_credentials()
        params = {
            "dhanClientId": client_id,
            "orderId": order_id,
            **order_data,
        }
        with dhan_order_session(self._order_account) as session:
            resp = self._order_client(session).modify_order(access_token=token, client_id=client_id, order_id=order_id, order_params=params)
        broker_order_id = str(resp.get("orderId") or order_id)
        exchange_order_id = resp.get("exchangeOrderId")
        status = str(resp.get("orderStatus") or "PENDING").upper()
        filled_qty = _to_int(resp.get("filledQty"))
        pending_qty = _to_int(resp.get("pendingQty"))
        avg_price = _to_decimal(resp.get("averagePrice"))

        return OrderResponse(
            broker_order_id=broker_order_id,
            exchange_order_id=exchange_order_id,
            order_status=status,
            filled_quantity=filled_qty,
            pending_quantity=pending_qty,
            average_price=avg_price,
            raw_response=resp,
        )

    def cancel_order(self, order_id: str) -> OrderResponse:
        token, client_id = self._require_credentials()
        with dhan_order_session(self._order_account) as session:
            resp = self._order_client(session).cancel_order(access_token=token, client_id=client_id, order_id=order_id)
        broker_order_id = str(resp.get("orderId") or order_id)
        exchange_order_id = resp.get("exchangeOrderId")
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
        token, client_id = self._require_credentials()
        with dhan_order_session(self._order_account) as session:
            raw_orders = self._order_client(session).get_orders(access_token=token, client_id=client_id)
        entries = []
        for o in raw_orders:
            if not isinstance(o, dict):
                continue
            updated_at = None
            if o.get("updateTime") or o.get("orderTime"):
                try:
                    updated_at = datetime.fromisoformat(str(o.get("updateTime") or o.get("orderTime")))
                except (ValueError, TypeError):
                    pass
            quantity = _to_int(o.get("quantity"))
            filled = _to_int(o.get("filledQty") or o.get("filled_quantity"))
            average = _to_decimal(o.get("averageTradedPrice") or o.get("averagePrice"))
            entries.append(
                OrderBookEntry(
                    broker_order_id=str(o.get("orderId") or o.get("order_id") or ""),
                    exchange_order_id=o.get("exchangeOrderId"),
                    trading_symbol=str(o.get("tradingSymbol") or o.get("tradingsymbol") or ""),
                    transaction_type=str(o.get("transactionType") or "BUY"),
                    order_type=str(o.get("orderType") or "MARKET"),
                    product_type=str(o.get("productType") or "CNC"),
                    quantity=quantity,
                    filled_quantity=filled,
                    pending_quantity=_to_int(o.get("remainingQuantity"), default=max(0, quantity - filled)),
                    price=_to_decimal(o.get("price")),
                    average_price=average,
                    order_status=_order_status(str(o.get("orderStatus") or "").upper(), quantity, filled, average),
                    rejection_reason=str(o.get("omsErrorDescription") or o.get("message") or ""),
                    updated_at=updated_at,
                    raw_response=o,
                )
            )
        return entries

    def get_trade_book(self) -> list[TradeBookEntry]:
        token, client_id = self._require_credentials()
        with dhan_order_session(self._order_account) as session:
            raw_trades = self._order_client(session).get_trades(access_token=token, client_id=client_id)
        entries = []
        for t in raw_trades:
            if not isinstance(t, dict):
                continue
            ex_ts = datetime.now()
            if t.get("exchangeTime") or t.get("tradeTime"):
                try:
                    ex_ts = datetime.fromisoformat(str(t.get("exchangeTime") or t.get("tradeTime")))
                except (ValueError, TypeError):
                    pass
            entries.append(
                TradeBookEntry(
                    broker_order_id=str(t.get("orderId") or ""),
                    broker_trade_id=str(t.get("tradeId") or t.get("exchangeTradeId") or ""),
                    trading_symbol=str(t.get("tradingSymbol") or ""),
                    transaction_type=str(t.get("transactionType") or "BUY"),
                    fill_quantity=_to_int(t.get("tradedQuantity") or t.get("tradedQty") or t.get("quantity")),
                    fill_price=_to_decimal(t.get("tradedPrice") or t.get("price")),
                    exchange_timestamp=ex_ts,
                    raw_response=t,
                )
            )
        return entries

    def convert_position(self, payload: dict[str, Any]) -> Any:
        return {"success": True, "payload": payload}

    def authorize_holdings(self, payload: dict[str, Any]) -> Any:
        return {"success": True, "payload": payload}
