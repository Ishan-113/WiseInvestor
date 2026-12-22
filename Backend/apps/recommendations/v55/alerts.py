"""Read-only V55 alerts derived from Kite fills, positions and market data."""
import logging
from decimal import Decimal
from statistics import mean

from apps.orders.models import BrokerOrder
from integrations.brokers.factory import BrokerAdapterFactory
from . import paper, review

logger = logging.getLogger(__name__)


def as_ist(stamp):
    if not stamp or not stamp.tzinfo:
        return stamp.replace(tzinfo=paper.IST) if stamp else None
    return stamp.astimezone(paper.IST)


def levels_hit(price, stop, target):
    if not price.is_finite() or not stop.is_finite() or not target.is_finite() or not 0 < stop < target or price <= 0:
        return []
    if price <= stop:
        return ["Stop reached"]
    if price >= target:
        return ["Target reached"]
    return []


def sma_close(reader, token, now, last_fill):
    minutes = paper.offset(now)
    if minutes < 15 or not last_fill or not str(token).isdecimal():
        return None
    start = now.replace(hour=9, minute=15, second=0, microsecond=0)
    boundary = start + paper.dt.timedelta(minutes=(minutes // 15) * 15)
    if boundary <= last_fill:
        return None
    history = reader(
        f"instruments/historical/{int(token)}/15minute",
        **{"from": (start - paper.dt.timedelta(days=12)).strftime("%Y-%m-%d %H:%M:%S"),
           "to": (boundary - paper.dt.timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S")},
    )
    closes = {}
    for raw in history["candles"]:
        stamp = as_ist(paper.dt.datetime.fromisoformat(raw[0]))
        offset = paper.offset(stamp)
        value = Decimal(str(raw[4]))
        if 0 <= offset < 375 and offset % 15 == 0 and stamp < boundary and value.is_finite() and value > 0:
            closes[stamp] = value
    keys = sorted(closes)[-9:]
    if len(keys) != 9 or keys[-1] != boundary - paper.dt.timedelta(minutes=15):
        return None
    if any(b.date() == a.date() and (b-a).total_seconds() != 900 for a,b in zip(keys, keys[1:])):
        return None
    average = mean(closes[k] for k in keys)
    return (closes[keys[-1]], average, boundary)


def scan(user, organization, now):
    from apps.organizations.models import OrganizationMembership

    if not organization or not OrganizationMembership.objects.filter(
            user=user, organization=organization, is_active=True, organization__is_active=True).exists():
        return {"positions": [], "unavailable": False}
    if now.weekday() >= 5 or not 0 <= paper.offset(now) < 375:
        return {"positions": [], "unavailable": False}
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    db = BrokerOrder.objects.filter(
        user_broker_account__user=user, user_broker_account__broker__broker_code="ZERODHA",
        trade_execution_leg__trade_execution__user=user,
        trade_execution_leg__trade_execution__recommendation__organization=organization,
        trade_execution_leg__trade_execution__recommendation__recommendation_code__startswith=review.PREFIX,
        trade_execution_leg__trade_execution__execution_mode="ASSISTED",
        trade_execution_leg__instrument__exchange__exchange_code="NSE",
        submitted_at__gte=start, transaction_type="BUY", product_type="MIS",
    ).exclude(broker_order_id="").select_related("user_broker_account__broker", "trade_execution_leg")
    by_account = {}
    for row in db:
        by_account.setdefault(row.user_broker_account_id, []).append(row)
    out = []
    unavailable = False
    try:
        reader = paper.connect(organization.pk, require_scoped=True) if by_account else None
    except ValueError:
        reader = None
    for orders in by_account.values():
        account = orders[0].user_broker_account
        if account.organization_id not in (None, organization.pk) or not account.is_usable:
            unavailable = True
            continue
        try:
            adapter = BrokerAdapterFactory.get_adapter_for_account(account)
            positions = {p.trading_symbol:p for p in adapter.get_positions()
                         if p.exchange == "NSE" and p.product_type == "MIS" and p.net_quantity > 0}
            if not positions:
                continue
            trades = adapter.get_trade_book()
            matching = [o for o in orders if o.trading_symbol in positions]
            quotes = adapter.get_quotes([dict(exchange="NSE", trading_symbol=s)
                                         for s in sorted({o.trading_symbol for o in matching})])
            for order in matching:
                leg = order.trade_execution_leg
                unique = {f.broker_trade_id: f for f in trades if f.broker_trade_id
                          and f.broker_order_id == order.broker_order_id and f.transaction_type == "BUY"
                          and f.trading_symbol == order.trading_symbol and f.fill_quantity > 0}
                if not unique:
                    continue
                position = positions[order.trading_symbol]
                filled = sum(f.fill_quantity for f in unique.values())
                if position.overnight_quantity or position.buy_quantity != filled:
                    unavailable = True  # Cannot attribute mixed exposure to this execution.
                    continue
                qty = min(filled, position.net_quantity)
                if qty <= 0:
                    continue
                q = quotes.get("NSE:" + order.trading_symbol)
                stamp = as_ist(q.quote_timestamp) if q else None
                fresh = bool(stamp and 0 <= (now - stamp).total_seconds() <= 75 and q.last_price > 0)
                stop = Decimal(str(leg.leg_snapshot["stop_loss_price"]))
                target = Decimal(str(leg.leg_snapshot["target_price"]))
                triggers = levels_hit(q.last_price, stop, target) if fresh else []
                last_fill = max(as_ist(f.exchange_timestamp) for f in unique.values())
                ma = None
                if reader and fresh:
                    try:
                        ma = sma_close(reader, position.instrument_token, now, last_fill)
                    except (ValueError, KeyError, TypeError, ArithmeticError, RuntimeError, OSError):
                        pass
                if ma and ma[0] < ma[1]:
                    triggers.append("15-minute close below SMA9")
                out.append(dict(id=leg.pk, account=account.account_alias or account.broker.broker_name,
                    symbol=order.trading_symbol, quantity=qty, stop=str(stop), target=str(target),
                    last_price=str(q.last_price) if fresh else None, quote_fresh=fresh,
                    sma_checked=ma is not None, triggers=triggers))
        except Exception:
            logger.warning("V55 exit monitoring unavailable for a Kite account")
            unavailable = True
    return {"positions": out, "unavailable": unavailable}
