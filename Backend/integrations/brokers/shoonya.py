"""Shoonya’s vendor OAuth, portfolio, and Noren limit-order contract."""
import hashlib
import json
import re
from dataclasses import replace
from datetime import timedelta
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from common.exceptions import BrokerIntegrationError, ValidationError
from integrations.brokers.base import BrokerProfileData, FundsData, HoldingData, OrderBookEntry, PositionData, TradeBookEntry
from integrations.brokers.exceptions import BrokerConfigurationError, BrokerOperationNotSupportedError, BrokerRateLimitError, BrokerSessionExpiredError
from integrations.brokers.hosted_orders import (
    BrokerOrderSubmissionUnknown, HostedOrders, _ack, _date, _status, _tag,
)
from integrations.brokers.hosted_portfolio import _invalid, _number, _quantity, _rows, _symbol


from integrations.brokers.zerodha_order_egress import (
    shoonya_order_session, shoonya_member_session, shoonya_personal_order_policy,
)


class ShoonyaFeatures(HostedOrders):
    broker_code = "SHOONYA"
    login_endpoint = "https://api.shoonya.com/OAuthlogin/authorize/oauth"
    callback_field = "code"

    @staticmethod
    def _personal_mode(configuration):
        return isinstance(configuration, dict) and configuration.get("personal_oauth") is True

    @classmethod
    def is_configured(cls, configuration=None):
        if cls._personal_mode(configuration):
            return settings.DEBUG and settings.SETTINGS_MODULE == "config.settings.dev"
        return super().is_configured(configuration) and bool(cls._setting("API_SECRET"))

    @classmethod
    def get_capabilities(cls, configuration=None):
        caps = super().get_capabilities(configuration)
        if cls._personal_mode(configuration):
            return replace(caps, orders=bool(
                cls.is_configured(configuration)
                and getattr(settings, "ZERODHA_LOCAL_DATABASE_EGRESS", False)
                and configuration.get("personal_connection_orders_enabled") is True
            ))
        return caps

    @classmethod
    def orders_enabled_for(cls, account):
        configuration = account.broker.configuration
        if not cls._personal_mode(configuration):
            return super().orders_enabled_for(account)
        if not shoonya_personal_order_policy(account):
            return False
        try:
            with shoonya_order_session(account):
                return True
        except BrokerConfigurationError:
            return False

    @classmethod
    def build_authorization_url(cls, *, state, **kwargs):
        cls._ensure_configured()
        query = urlencode({"client_id": cls._setting("API_KEY"), "state": state})
        return f"{cls.login_endpoint}?{query}"

    def bind_member_egress(self, user_id, organization_id):
        self._member_egress = (user_id, organization_id)

    def bind_order_account(self, account):
        self.bind_member_egress(account.user_id, account.organization_id)
        self._order_account = account
        super().bind_order_account(account)
        self._noren_actid = str(((account.metadata or {}).get("profile") or {}).get("account_id") or "")

    def _identity(self):
        if not self.client_id:
            raise BrokerSessionExpiredError()
        return {"uid": self.client_id, "actid": getattr(self, "_noren_actid", "") or self.client_id}

    @sensitive_variables()
    def _noren(self, operation, payload, *, authenticated=True, placing=False):
        body = json.dumps(payload, separators=(",", ":"))
        request = {"timeout": 10, "allow_redirects": False}
        if authenticated:
            if not self.access_token:
                raise BrokerSessionExpiredError()
            if self._personal_mode(self.configuration):
                if not self.is_configured(self.configuration):
                    raise BrokerOperationNotSupportedError(message="Personal Shoonya is not enabled in this environment.")
                request["data"] = f"jData={body}"
                request["headers"] = {
                    "Content-Type": "text/plain", "Accept": "application/json", **self._bearer(),
                }
            else:
                request["data"] = {"jData": body, "jKey": self.access_token}
        else:
            # Vendor OAuth's GenAcsTok documents a literal jData text body.
            request["data"] = f"jData={body}"
            request["headers"] = {"Content-Type": "text/plain", "Accept": "application/json"}
        try:
            url = f"https://api.shoonya.com/NorenWClientAPI/{operation}"
            routed = self._personal_mode(self.configuration) and (
                placing or (self._approved_to_submit and operation in {"OrderBook", "TradeBook"})
            )
            if routed:
                with shoonya_order_session(self._order_account) as session:
                    response = session.post(url, **request)
            elif self._personal_mode(self.configuration):
                scope = getattr(self, "_member_egress", (None, None))
                with shoonya_member_session(*scope, verify_ip=operation == "GenAcsTok") as session:
                    response = session.post(url, **request)
            else:
                response = requests.post(url, **request)
            if response.status_code == 429:
                raise BrokerRateLimitError()
            if response.status_code in (401, 403):
                if operation == "GenAcsTok" and self._personal_mode(self.configuration):
                    raise BrokerIntegrationError(message=f"Shoonya token exchange returned HTTP {response.status_code}. Check API authorization and registered IP.", code="SHOONYA_AUTH_HTTP_REJECTED")
                raise BrokerSessionExpiredError()
            if placing and (response.status_code >= 500 or 300 <= response.status_code < 400 or response.status_code == 408):
                raise BrokerOrderSubmissionUnknown()
            if response.status_code != 200:
                if operation == "GenAcsTok" and self._personal_mode(self.configuration):
                    raise BrokerIntegrationError(message=f"Shoonya token exchange returned HTTP {response.status_code}.", code="SHOONYA_AUTH_HTTP_REJECTED")
                raise BrokerIntegrationError(message="Shoonya rejected the request.")
            result = response.json()
        except (requests.RequestException, ValueError):
            if placing:
                raise BrokerOrderSubmissionUnknown() from None
            raise BrokerIntegrationError(message="The Shoonya service is unavailable.") from None
        if isinstance(result, dict):
            if result.get("stat") == "Ok":
                return result
            if result.get("stat") == "Not_Ok":
                error = str(result.get("emsg") or "").lower()
                if operation == "GenAcsTok" and self._personal_mode(self.configuration):
                    # Only report recognized categories; never relay raw emsg, code or checksum.
                    if "ip" in error and any(word in error for word in ("whitelist", "not allowed", "not registered", "invalid ip", "restriction", "mismatch")):
                        raise ValidationError(message="Shoonya reported an IP authorization rejection. Verify both registered IPs.", code="SHOONYA_AUTH_IP_REJECTED")
                    if "checksum" in error:
                        raise ValidationError(message="Shoonya rejected the checksum. Confirm the API client ID and secret from the same app.", code="SHOONYA_AUTH_CHECKSUM_REJECTED")
                    if "code" in error and any(word in error for word in ("invalid", "expired", "used")):
                        raise ValidationError(message="Shoonya rejected the one-time code. Start a fresh sign-in.", code="SHOONYA_AUTH_CODE_REJECTED")
                    raise BrokerIntegrationError(message="Shoonya rejected the token exchange without a recognized error category.", code="SHOONYA_AUTH_REJECTED")
                if "session expired" in error or "invalid session" in error:
                    raise BrokerSessionExpiredError()
                if operation in {"Holdings", "PositionBook", "TradeBook", "OrderBook"} and error in {"no data", "no data found"}:
                    return []
                raise BrokerIntegrationError(message="Shoonya rejected the request. Check the broker application.")
        elif isinstance(result, list) and not placing and authenticated:
            if all(isinstance(row, dict) and row.get("stat", "Ok") == "Ok" for row in result):
                return result
        if placing:
            raise BrokerOrderSubmissionUnknown()
        raise BrokerIntegrationError(message="Shoonya returned an invalid response.")

    @sensitive_variables()
    def authenticate(self, user, credentials):
        personal = self._personal_mode(self.configuration)
        if personal:
            if not self.is_configured(self.configuration):
                raise BrokerOperationNotSupportedError(message="Personal Shoonya is not enabled in this environment.")
            key, secret = credentials["api_key"], credentials["api_secret"]
        else:
            self._ensure_configured()
            key, secret = self._setting("API_KEY"), self._setting("API_SECRET")
        code = credentials["request_token"]
        checksum = hashlib.sha256((key + secret + code).encode()).hexdigest()
        result = self._noren("GenAcsTok", {"code": code, "checksum": checksum}, authenticated=False)
        if not isinstance(result, dict):
            raise BrokerIntegrationError(message="Shoonya did not return an account.")
        auth = self._auth_result(
            result, client_key="uid", token=str(result.get("susertoken") or ""),
            expires_at=timezone.now() + timedelta(hours=24),
        )
        if personal:
            expected = credentials.get("expected_client_id") or credentials.get("client_id")
            if not expected or auth.client_id.upper() != expected.upper():
                raise ValidationError(
                    message="Shoonya signed in to a different account. No account was linked.",
                    code="BROKER_IDENTITY_MISMATCH",
                )
        actid = result.get("actid") or auth.client_id
        if not isinstance(actid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", actid):
            raise BrokerIntegrationError(message="Shoonya returned an invalid account ID.")
        return replace(auth, profile_metadata={"account_id": actid})

    def _limits(self):
        if not hasattr(self, "_limits_result"):
            self._limits_result = self._noren("Limits", self._identity())
        if not isinstance(self._limits_result, dict):
            raise _invalid()
        return self._limits_result

    def get_profile(self):
        row = self._limits()
        if row.get("actid") and str(row["actid"]).upper() != self._identity()["actid"].upper():
            raise BrokerIntegrationError(message="The Shoonya profile does not match the linked account.")
        return BrokerProfileData(client_id=self.client_id, name=self.client_id, broker_name="Shoonya")

    def get_funds(self):
        row = self._limits()
        cash = _number(row, "cash")
        used = _number(row, "marginused", default=0)
        return FundsData(available_cash=cash, utilized_margin=used, total_balance=cash + used,
                         collateral=_number(row, "collateral", default=0))

    def get_holdings(self):
        holdings = []
        for row in _rows(self._noren("Holdings", self._identity())):
            listings = _rows(row.get("exch_tsym"))
            if not listings:
                raise _invalid()
            listing = next((item for item in listings if item.get("exch") == "NSE"), listings[0])
            exchange = _symbol(listing, "exch")
            token = _symbol(listing, "token")
            quote = self._noren("GetQuotes", {"uid": self.client_id, "exch": exchange, "token": token})
            if not isinstance(quote, dict):
                raise _invalid()
            last, avg = _number(quote, "lp"), _number(row, "upldprc")
            qty = sum(
                _quantity(row, key, default=0)
                for key in ("btstqty", "holdqty", "brkcolqty", "unplgdqty", "benqty")
            ) + max(_quantity(row, "npoadqty", default=0), _quantity(row, "dpqty", default=0)) - _quantity(row, "usedqty", default=0)
            if qty < 0:
                raise _invalid()
            holdings.append(HoldingData(
                exchange=exchange, trading_symbol=_symbol(listing, "tsym"), instrument_token=token,
                isin=str(row.get("isin") or listing.get("isin") or ""),
                quantity=qty, average_price=avg, current_price=last,
                investment_value=avg * qty, current_value=last * qty,
                unrealized_pnl=(last - avg) * qty, t1_quantity=_quantity(row, "btstqty", default=0),
            ))
        return holdings

    @staticmethod
    def _product(value):
        return {"C": "CNC", "I": "MIS", "M": "NRML"}.get(value, value)

    def get_positions(self):
        return [PositionData(
            exchange=_symbol(row, "exch"), trading_symbol=_symbol(row, "tsym"),
            product_type=self._product(_symbol(row, "prd")), net_quantity=_quantity(row, "netqty"),
            average_buy_price=_number(row, "totbuyavgprc", default=0),
            average_sell_price=_number(row, "totsellavgprc", default=0), last_price=_number(row, "lp"),
            realized_pnl=_number(row, "rpnl", default=0), unrealized_pnl=_number(row, "urmtom", default=0),
            instrument_token=str(row.get("token") or ""), average_price=_number(row, "netavgprc", default=0),
            multiplier=_number(row, "prcftr", default=1),
        ) for row in _rows(self._noren("PositionBook", self._identity()))]

    def place_order(self, order):
        self._validate_order(order)
        if not re.fullmatch(r"[0-9]+", order.broker_instrument_token) or order.exchange not in {
            "NSE", "BSE", "NFO", "BFO", "CDS", "MCX",
        }:
            raise BrokerOperationNotSupportedError(message="A valid Shoonya instrument mapping is required.")
        body = {
            **self._identity(), "exch": order.exchange, "tsym": order.trading_symbol,
            "qty": str(order.quantity), "dscqty": "0", "prc": format(order.price, "f"),
            "prd": {"CNC": "C", "MIS": "I", "NRML": "M"}[order.product_type],
            "trantype": "B" if order.transaction_type == "BUY" else "S",
            "prctyp": "LMT", "ret": "DAY", "ordersource": "API", "remarks": _tag(order.order_tag),
        }
        result = self._noren("PlaceOrder", body, placing=True)
        return _ack(result.get("norenordno"), order)

    def get_order_book(self):
        orders = []
        for row in _rows(self._noren("OrderBook", self._identity())):
            quantity, filled = _quantity(row, "qty"), _quantity(row, "fillshares", default=0)
            state = _status(row.get("status"), filled, quantity)
            orders.append(OrderBookEntry(
                broker_order_id=_symbol(row, "norenordno"), exchange_order_id=row.get("exchordid"),
                trading_symbol=_symbol(row, "tsym"), transaction_type="BUY" if row.get("trantype") == "B" else "SELL",
                order_type=_symbol(row, "prctyp"), product_type=self._product(_symbol(row, "prd")),
                quantity=quantity, filled_quantity=filled, pending_quantity=max(0, quantity - filled),
                price=_number(row, "prc", default=0), average_price=_number(row, "avgprc", default=0),
                order_status=state,
            ))
        return orders

    def get_trade_book(self):
        return [TradeBookEntry(
            broker_order_id=_symbol(row, "norenordno"), broker_trade_id=_symbol(row, "flid"),
            trading_symbol=_symbol(row, "tsym"), transaction_type="BUY" if row.get("trantype") == "B" else "SELL",
            fill_quantity=_quantity(row, "flqty"), fill_price=_number(row, "flprc"),
            exchange_timestamp=_date(row.get("fltm") or row.get("exch_tm")),
        ) for row in _rows(self._noren("TradeBook", self._identity()))]
