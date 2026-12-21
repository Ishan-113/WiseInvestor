"""Groww personal localhost access-token and private portfolio integration."""
from datetime import datetime, time, timedelta
from decimal import Decimal
import re
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from common.exceptions import BrokerIntegrationError, ValidationError
from integrations.brokers.base import (
    BrokerAdapter, BrokerAuthResult, BrokerCapabilities, BrokerProfileData, FundsData,
    HoldingData, PositionData,
)
from integrations.brokers.exceptions import (
    BrokerConfigurationError, BrokerOperationNotSupportedError, BrokerRateLimitError, BrokerSessionExpiredError,
)
from integrations.brokers.hosted_portfolio import _invalid, _number, _quantity, _rows, _symbol


class GrowwBrokerAdapter(BrokerAdapter):
    broker_code = "GROWW"
    ist = ZoneInfo("Asia/Kolkata")

    @classmethod
    def is_configured(cls, configuration=None):
        return (settings.DEBUG and settings.SETTINGS_MODULE == "config.settings.dev"
                and (configuration or {}).get("local_token") is True)

    @classmethod
    def get_capabilities(cls, configuration=None):
        return BrokerCapabilities(profile=True, funds=True, holdings=True, positions=True)

    @sensitive_variables()
    def _get(self, path, params=None):
        if not self.is_configured(self.configuration):
            raise BrokerConfigurationError(message="Groww personal setup is restricted to local development.")
        if not self.access_token:
            raise BrokerSessionExpiredError()
        try:
            response = requests.get(
                f"https://api.groww.in/v1/{path}", params=params,
                headers={"Authorization": f"Bearer {self.access_token}", "X-API-VERSION": "1.0",
                         "Accept": "application/json"},
                timeout=10, allow_redirects=False,
            )
            if response.status_code == 401:
                raise BrokerSessionExpiredError()
            if response.status_code == 429:
                raise BrokerRateLimitError()
            if response.status_code != 200:
                raise BrokerIntegrationError(message="Groww did not accept the read request. Check token and API access.")
            data = response.json()
        except (requests.RequestException, ValueError):
            raise BrokerIntegrationError(message="Groww could not return account data.") from None
        if not isinstance(data, dict) or data.get("status") != "SUCCESS" or not isinstance(data.get("payload"), dict):
            raise _invalid()
        return data["payload"]

    @sensitive_variables()
    def authenticate(self, user, credentials):
        self.__dict__.pop("_profile_data", None)
        self.access_token = credentials["access_token"]
        profile = self.get_profile()
        expected = credentials.get("expected_client_id") or credentials.get("client_id", "")
        if not expected or profile.client_id.upper() != expected.upper():
            raise ValidationError(message="Groww returned a different account; nothing was linked.",
                                  code="BROKER_IDENTITY_MISMATCH")
        now = timezone.now().astimezone(self.ist)
        cutoff = datetime.combine(now.date(), time(6), tzinfo=self.ist)
        expiry = cutoff if now < cutoff else cutoff + timedelta(days=1)
        approved_expiry = credentials.get("groww_approval_expires_at")
        if isinstance(approved_expiry, datetime):
            expiry = min(expiry, approved_expiry)
        return BrokerAuthResult(client_id=profile.client_id, access_token=self.access_token, expires_at=expiry)

    def _profile(self):
        if not hasattr(self, "_profile_data"):
            self._profile_data = self._get("user/detail")
        return self._profile_data

    def get_profile(self):
        row = self._profile()
        client_id = _symbol(row, "ucc")
        if self.client_id and self.client_id.upper() != client_id.upper():
            raise BrokerIntegrationError(message="Groww account identity did not match the linked account.")
        exchanges = [exchange for exchange in ("NSE", "BSE") if row.get(f"{exchange.lower()}_enabled") is True]
        return BrokerProfileData(client_id=client_id, name="", broker_name="Groww", exchanges=exchanges)

    def get_funds(self):
        row = self._get("margins/detail/user")
        cash = _number(row, "clear_cash")
        return FundsData(available_cash=cash, utilized_margin=_number(row, "net_margin_used"),
                         total_balance=cash, collateral=_number(row, "collateral_available", default=0))

    def _ltp(self, segment, pairs):
        result = {}
        keys = sorted({f"{exchange}_{symbol}" for exchange, symbol in pairs})
        if any(not re.fullmatch(r"(NSE|BSE)_[A-Za-z0-9&._-]{1,100}", key) for key in keys):
            raise _invalid()
        for offset in range(0, len(keys), 50):
            batch = keys[offset:offset + 50]
            values = self._get("live-data/ltp", {"segment": segment, "exchange_symbols": ",".join(batch)})
            for key in batch:
                price = _number(values, key)
                if price <= 0:
                    raise _invalid()
                result[key] = price
        return result

    def get_holdings(self):
        # The portfolio endpoint has ISIN and symbol, not exchange or a market price.
        from apps.instruments.models import Instrument

        rows = _rows(self._get("holdings/user").get("holdings"))
        if not rows:
            return []
        isins = {_symbol(row, "isin") for row in rows}
        exchanges = self.get_profile().exchanges
        listings = {}
        for isin, symbol, exchange in Instrument.objects.filter(
            isin__in=isins, instrument_type=Instrument.InstrumentType.EQ, is_active=True,
            exchange__exchange_code__in=exchanges,
        ).values_list("isin", "trading_symbol", "exchange__exchange_code"):
            listings.setdefault((isin, symbol), set()).add(exchange)
        resolved = []
        for row in rows:
            isin, symbol = _symbol(row, "isin"), _symbol(row, "trading_symbol")
            known = listings.get((isin, symbol), set())
            exchange = next((ex for ex in ("NSE", "BSE") if ex in known), None)
            if exchange is None:
                raise BrokerIntegrationError(message="A Groww holding has no matching ISIN and symbol in the instrument master.")
            resolved.append((row, isin, exchange, symbol))
        prices = self._ltp("CASH", [(ex, symbol) for _, _, ex, symbol in resolved])
        holdings = []
        for row, isin, exchange, symbol in resolved:
            qty, avg = _quantity(row, "quantity"), _number(row, "average_price")
            last = prices[f"{exchange}_{symbol}"]
            holdings.append(HoldingData(
                exchange=exchange, trading_symbol=symbol, isin=isin, quantity=qty,
                average_price=avg, current_price=last, investment_value=avg * qty,
                current_value=last * qty, unrealized_pnl=(last - avg) * qty,
                t1_quantity=_quantity(row, "t1_quantity", default=0),
            ))
        return holdings

    def get_positions(self):
        positions = []
        segments = self._profile().get("active_segments")
        if not isinstance(segments, list):
            raise _invalid()
        for segment in ("CASH", "FNO"):
            if segment not in segments:
                continue
            rows = _rows(self._get("positions/user", {"segment": segment}).get("positions"))
            pairs = [(_symbol(row, "exchange"), _symbol(row, "trading_symbol")) for row in rows]
            prices = self._ltp(segment, pairs)
            for row, (exchange, symbol) in zip(rows, pairs, strict=True):
                qty = _quantity(row, "quantity")
                last = prices[f"{exchange}_{symbol}"]
                net = _number(row, "net_price", default=0 if qty == 0 else None)
                if qty and net <= 0:
                    raise _invalid()
                positions.append(PositionData(
                    exchange={"NSE": "NFO", "BSE": "BFO"}[exchange] if segment == "FNO" else exchange,
                    trading_symbol=symbol, product_type=_symbol(row, "product"), net_quantity=qty,
                    average_buy_price=_number(row, "credit_price", default=0),
                    average_sell_price=_number(row, "debit_price", default=0),
                    average_price=net, last_price=last,
                    realized_pnl=_number(row, "realised_pnl"),
                    unrealized_pnl=(last - net) * qty if qty else Decimal(0),
                ))
        return positions

    def _not_available(self, *args, **kwargs):
        raise BrokerOperationNotSupportedError(message="This Groww pilot supports account and portfolio reads only.")

    get_quotes = place_order = modify_order = cancel_order = get_order_book = get_trade_book = _not_available
