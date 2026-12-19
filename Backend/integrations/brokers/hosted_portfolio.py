"""Normalize read-only portfolio snapshots without replacing errors with empty data."""
from decimal import Decimal, InvalidOperation

from common.exceptions import BrokerIntegrationError
from integrations.brokers.base import FundsData, HoldingData, PositionData


def _invalid():
    return BrokerIntegrationError(message="The broker returned incomplete or invalid portfolio data.")


def _number(row, key, *, default=None):
    value = row.get(key)
    if value in (None, "") and default is not None:
        return Decimal(default)
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise _invalid() from None
    if not number.is_finite():
        raise _invalid()
    return number


def _quantity(row, key, *, default=None):
    value = _number(row, key, default=default)
    if value != value.to_integral_value():
        raise _invalid()
    return int(value)


def _symbol(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _invalid()
    return value.strip()


def _rows(data):
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise _invalid()
    return data


def _holding(row, *, symbol, token, price, average, t1, collateral, pnl):
    quantity = _quantity(row, "quantity")
    avg = _number(row, average)
    last = _number(row, price)
    return HoldingData(
        exchange=_symbol(row, "exchange"), trading_symbol=_symbol(row, symbol),
        quantity=quantity, average_price=avg, current_price=last,
        investment_value=avg * quantity, current_value=last * quantity,
        unrealized_pnl=_number(row, pnl, default=(last - avg) * quantity),
        instrument_token=str(row.get(token) or ""), isin=str(row.get("isin") or ""),
        t1_quantity=_quantity(row, t1, default=0), collateral_quantity=_quantity(row, collateral, default=0),
    )


def _position(row, *, symbol, token, quantity, product, product_map, buy, sell, price):
    group = _symbol(row, product)
    buy_price = _number(row, buy, default=0)
    sell_price = _number(row, sell, default=0)
    net = _quantity(row, quantity)
    return PositionData(
        exchange=_symbol(row, "exchange"), trading_symbol=_symbol(row, symbol),
        product_type=product_map.get(group, group), net_quantity=net,
        average_buy_price=buy_price, average_sell_price=sell_price,
        last_price=_number(row, price, default=0 if not net else None),
        realized_pnl=_number(row, "realised", default=0),
        unrealized_pnl=_number(row, "unrealised", default=0),
        average_price=buy_price if net > 0 else sell_price if net < 0 else Decimal(0),
        multiplier=_number(row, "multiplier", default=1),
        instrument_token=str(row.get(token) or ""),
    )


class UpstoxPortfolio:
    def get_holdings(self):
        return [
            _holding(row, symbol="trading_symbol", token="instrument_token", price="last_price",
                     average="average_price", t1="t1_quantity", collateral="collateral_quantity", pnl="pnl")
            for row in _rows(self._upstox_data("/v2/portfolio/long-term-holdings"))
        ]

    def get_positions(self):
        return [
            _position(row, symbol="trading_symbol", token="instrument_token", quantity="quantity",
                      product="product", product_map={"I": "MIS", "D": "CNC"}, buy="buy_price",
                      sell="sell_price", price="last_price")
            for row in _rows(self._upstox_data("/v2/portfolio/short-term-positions"))
        ]

    def get_funds(self):
        data = self._upstox_data("/v2/user/get-funds-and-margin")
        if not isinstance(data, dict):
            raise _invalid()
        row = data.get("equity")
        if not isinstance(row, dict):
            raise _invalid()
        available = _number(row, "available_margin")
        used = _number(row, "used_margin")
        return FundsData(available_cash=available, utilized_margin=used, total_balance=available + used)


class AngelOnePortfolio:
    def get_holdings(self):
        data = self._angel_data("/portfolio/v1/getAllHolding")
        if not isinstance(data, dict):
            raise _invalid()
        return [
            _holding(row, symbol="tradingsymbol", token="symboltoken", price="ltp",
                     average="averageprice", t1="t1quantity", collateral="collateralquantity",
                     pnl="profitandloss")
            for row in _rows(data.get("holdings"))
        ]

    def get_positions(self):
        data = self._angel_data("/order/v1/getPosition")
        return [
            _position(row, symbol="tradingsymbol", token="symboltoken", quantity="netqty",
                      product="producttype", product_map={"INTRADAY": "MIS", "DELIVERY": "CNC", "CARRYFORWARD": "NRML"},
                      buy="buyavgprice", sell="sellavgprice", price="ltp")
            for row in _rows(data if data is not None else [])
        ]

    def get_funds(self):
        row = self._angel_data("/user/v1/getRMS")
        if not isinstance(row, dict):
            raise _invalid()
        available = _number(row, "availablecash")
        used = _number(row, "utiliseddebits")
        return FundsData(
            available_cash=available, utilized_margin=used,
            total_balance=_number(row, "net", default=available + used),
            collateral=_number(row, "collateral", default=0),
        )
