"""Local individual AliceBlue ANT OAuth and read-only portfolio pilot."""
import hashlib
from decimal import Decimal
import re

import requests
from django.conf import settings
from django.views.decorators.debug import sensitive_variables

from common.exceptions import BrokerIntegrationError, ValidationError
from integrations.brokers.base import (
    BrokerAdapter, BrokerAuthResult, BrokerCapabilities, BrokerProfileData,
    FundsData, HoldingData, PositionData,
)
from integrations.brokers.exceptions import (
    BrokerConfigurationError, BrokerOperationNotSupportedError, BrokerRateLimitError,
    BrokerSessionExpiredError,
)
from integrations.brokers.hosted_portfolio import _invalid, _number, _quantity, _rows, _symbol


class AliceBlueBrokerAdapter(BrokerAdapter):
    broker_code = "ALICEBLUE"
    base_url = "https://a3.aliceblueonline.com"

    @classmethod
    def is_configured(cls, configuration=None):
        return bool(settings.DEBUG and settings.SETTINGS_MODULE == "config.settings.dev"
                    and (configuration or {}).get("personal_oauth") is True)

    @classmethod
    def get_capabilities(cls, configuration=None):
        enabled = cls.is_configured(configuration)
        return BrokerCapabilities(authentication=enabled, profile=enabled, funds=enabled,
                                  holdings=enabled, positions=enabled)

    @sensitive_variables()
    def _request(self, method, path, *, payload=None, authenticated=True):
        if not self.is_configured(self.configuration):
            raise BrokerConfigurationError(message="AliceBlue personal setup is local-development only.")
        headers = {"Accept": "application/json"}
        if authenticated:
            if not self.access_token:
                raise BrokerSessionExpiredError()
            headers["Authorization"] = f"Bearer {self.access_token}"
        kwargs = {"headers": headers, "timeout": 10, "allow_redirects": False}
        if payload is not None:
            kwargs["json"] = payload
        try:
            response = requests.request(method, f"{self.base_url}{path}", **kwargs)
            if response.status_code == 429:
                raise BrokerRateLimitError()
            if authenticated and response.status_code in (401, 403):
                raise BrokerSessionExpiredError()
            if response.status_code != 200:
                raise BrokerIntegrationError(message="AliceBlue rejected the request.", code="ALICEBLUE_HTTP_REJECTED")
            body = response.json()
        except (requests.RequestException, ValueError):
            raise BrokerIntegrationError(message="AliceBlue service is unavailable.", code="ALICEBLUE_UNAVAILABLE") from None
        if not isinstance(body, dict):
            raise _invalid()
        if authenticated:
            if body.get("status") != "Ok":
                raise BrokerIntegrationError(message="AliceBlue refused the read-only request.", code="ALICEBLUE_READ_REJECTED")
        elif body.get("stat") != "Ok":
            # Never persist or relay the provider's raw error; it may contain submitted values.
            msg = str(body.get("emsg", "")).casefold()
            if "invalid auth code" in msg:
                raise ValidationError(message="AliceBlue rejected the authorization code. Sign in again for a fresh code.", code="ALICEBLUE_AUTH_CODE_REJECTED")
            if "api key expired" in msg or "api key not available" in msg:
                raise ValidationError(message="AliceBlue API app key is expired or unavailable.", code="ALICEBLUE_APP_KEY_UNAVAILABLE")
            raise BrokerIntegrationError(message="AliceBlue rejected the code exchange. Check the app and registered IP.", code="ALICEBLUE_AUTH_REJECTED")
        return body

    @sensitive_variables()
    def authenticate(self, user, credentials):
        # ANT Individual Trader documentation: userId + authCode + apiSecret, not appCode.
        expected = credentials.get("expected_client_id") or credentials.get("client_id")
        submitted = credentials.get("client_id")
        if not expected or expected != submitted:
            raise ValidationError(message="Use the AliceBlue user ID belonging to the selected account.", code="BROKER_IDENTITY_MISMATCH")
        checksum = hashlib.sha256((submitted + credentials["request_token"] + credentials["api_secret"]).encode("utf-8")).hexdigest()
        row = self._request("POST", "/open-api/od/v1/vendor/getUserDetails",
                            payload={"checkSum": checksum}, authenticated=False)
        client = row.get("clientId")
        token = row.get("userSession")
        if not isinstance(client, str) or client != expected:
            raise ValidationError(message="AliceBlue returned a different user ID; account not linked.", code="BROKER_IDENTITY_MISMATCH")
        if not isinstance(token, str) or not token or any(c.isspace() for c in token):
            raise BrokerIntegrationError(message="AliceBlue did not return a valid session.")
        return BrokerAuthResult(client_id=client, access_token=token)

    def _result(self, path):
        return _rows(self._request("GET", "/open-api/od/v1/" + path).get("result"))

    def _one(self, path):
        result = self._result(path)
        if len(result) != 1:
            raise _invalid()
        return result[0]

    def get_profile(self):
        row = self._one("profile")
        if _symbol(row, "clientId") != self.client_id:
            raise BrokerIntegrationError(message="AliceBlue profile does not match the linked account.")
        return BrokerProfileData(client_id=self.client_id, name=_symbol(row, "clientName"), broker_name="AliceBlue",
                                 exchanges=row.get("exchanges") or [], products=row.get("products") or [])

    def validate_session(self):
        try:
            return self.get_profile().client_id == self.client_id
        except BrokerSessionExpiredError:
            return False

    def get_funds(self):
        row = self._one("limits")
        # tradingLimit is available trading margin, not an independently verified cash ledger.
        available = _number(row, "tradingLimit")
        used = _number(row, "utilizedMargin")
        return FundsData(available_cash=available, utilized_margin=used,
                         total_balance=available + used, collateral=_number(row, "collateralMargin"))

    def get_holdings(self):
        result = []
        for row in self._result("holdings/CNC"):
            if row.get("nseInstrumentId") and row.get("nseTradingSymbol"):
                exchange, token, symbol = "NSE", _symbol(row, "nseInstrumentId"), _symbol(row, "nseTradingSymbol")
            else:
                exchange, token, symbol = "BSE", _symbol(row, "bseInstrumentId"), _symbol(row, "bseTradingSymbol")
            quantity = _quantity(row, "totalQuantity")
            if quantity < 0 or (quantity == 0 and (_quantity(row, "dpQuantity", default=0) or _quantity(row, "t1Quantity", default=0))):
                raise _invalid()
            avg, last = _number(row, "averageTradedPrice"), _number(row, "ltp")
            if quantity and (last <= 0 or avg < 0):
                raise _invalid()
            result.append(HoldingData(exchange=exchange, trading_symbol=symbol, quantity=quantity,
                average_price=avg, current_price=last, investment_value=avg*quantity,
                current_value=last*quantity, unrealized_pnl=(last-avg)*quantity,
                isin=str(row.get("isin") or ""), instrument_token=token,
                t1_quantity=_quantity(row,"t1Quantity",default=0), collateral_quantity=_quantity(row,"collateralQuantity",default=0)))
        return result

    def get_positions(self):
        rows = self._result("positions")
        keys = {(_symbol(row,"exchange"), _symbol(row,"instrumentId")) for row in rows if _quantity(row,"netQuantity")}
        if any(e not in {"NSE","NFO","CDS","MCX"} or not re.fullmatch(r"[0-9]+",t) for e,t in keys):
            raise BrokerIntegrationError(message="AliceBlue did not document quotes for an open position's exchange.")
        prices = {}
        if keys:
            quote_rows = _rows(self._request("POST","/open-api/od/ChartAPIService/chart/get/multi/ohlc",
                payload=[{"exchange":e,"token":t} for e,t in sorted(keys)]).get("result"))
            for row in quote_rows:
                key = (_symbol(row,"e"), _symbol(row,"tk"))
                last = _number(row,"ltp")
                if key not in keys or key in prices or last <= 0:
                    raise _invalid()
                prices[key] = last
            if set(prices) != keys:
                raise _invalid()
        result = []
        for row in rows:
            exchange, token = _symbol(row,"exchange"), _symbol(row,"instrumentId")
            net = _quantity(row,"netQuantity")
            avg = _number(row,"netAveragePrice")
            multiplier = _number(row,"multiplier")
            if multiplier <= 0:
                raise _invalid()
            last = prices[(exchange,token)] if net else Decimal(0)
            product = _symbol(row,"product")
            result.append(PositionData(exchange=exchange, trading_symbol=_symbol(row,"tradingSymbol"),
                product_type={"LONGTERM":"CNC","DELIVERY":"CNC","INTRADAY":"MIS"}.get(product,product),
                net_quantity=net, average_buy_price=_number(row,"dayBuyPrice"), average_sell_price=_number(row,"daySellPrice"),
                last_price=last, realized_pnl=_number(row,"realizedPnl"), unrealized_pnl=(last-avg)*net*multiplier,
                instrument_token=token, average_price=avg, multiplier=multiplier,
                buy_quantity=_quantity(row,"buyQuantity"), sell_quantity=_quantity(row,"sellQuantity"),
                overnight_quantity=_quantity(row,"overnightQuantity")))
        return result

    def _unsupported(self, *args, **kwargs):
        raise BrokerOperationNotSupportedError(message="AliceBlue order actions are disabled in the read-only pilot.")

    get_quotes = place_order = modify_order = cancel_order = get_order_book = get_trade_book = _unsupported
