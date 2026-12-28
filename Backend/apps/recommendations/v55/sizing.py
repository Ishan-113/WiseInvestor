"""Server-priced checks for an individually reviewed V55 entry."""
from decimal import Decimal, ROUND_DOWN

from django.core import signing
from django.db.models import Q
from apps.instruments.models import BrokerInstrument

from apps.brokers.account_capabilities import account_capabilities
from apps.brokers.models import UserBrokerAccount
from common.exceptions import ValidationError
from integrations.brokers.factory import BrokerAdapterFactory
from . import paper, review
from .rules import PAPER_COST, PAPER_RISK_FRACTION

_RISK = Decimal(str(PAPER_RISK_FRACTION))
_BUFFER = Decimal(str(PAPER_COST))
_SALT = "wiseinvestor.v55.entry-size"


def fail(message):
    raise ValidationError(message=message, code="V55_SIZE_REVIEW_REQUIRED")


def equity_cash(funds):
    """Use the lesser of available equity cash and net equity funds less collateral."""
    try:
        equity = funds.segments["equity"]
        available = equity["available"]
        cash = Decimal(str(available["cash"]))
        net = Decimal(str(equity["net"]))
        collateral = Decimal(str(available["collateral"]))
        if not equity["enabled"] or not all(n.is_finite() for n in (cash, net, collateral)) or collateral < 0:
            fail("Kite equity cash is unavailable.")
        cash = min(cash, net - collateral).quantize(Decimal(".01"), rounding=ROUND_DOWN)
    except (KeyError, TypeError, ArithmeticError, ValueError):
        fail("Kite equity cash is unavailable.")
    if cash <= 0:
        fail("No available Kite equity cash for this entry.")
    return cash


def sized_terms(cash, entry, stop, ceiling):
    if not (cash.is_finite() and entry.is_finite() and stop.is_finite()
            and cash > 0 and 0 < stop < entry and ceiling >= 1):
        fail("Published price or quantity limit is invalid.")
    risk_budget = cash * _RISK
    risk_per_share = entry - stop + entry * _BUFFER
    quantity = min(ceiling, int(risk_budget // risk_per_share), int(cash // (entry * (1 + _BUFFER))))
    if quantity < 1:
        fail("Even one share is outside this account's risk or cash limit.")
    return dict(quantity=quantity, cash=str(cash), risk_budget=str(risk_budget.quantize(Decimal(".01"), rounding=ROUND_DOWN)),
                planned_risk=str((risk_per_share * quantity).quantize(Decimal(".0001"))),
                value=str((entry * quantity).quantize(Decimal(".0001"))))


def uncommitted_cash(account, cash, *, exclude_execution_id=None):
    """Kite may not yet reflect orders queued in another investor tab."""
    from apps.executions.models import TradeExecutionLeg
    holds = TradeExecutionLeg.objects.filter(
        trade_execution__user_id=account.user_id,
        trade_execution__user_broker_account__broker__broker_code="ZERODHA",
        trade_execution__user_broker_account__broker_client_id=account.broker_client_id,
        trade_execution__execution_mode__in=("ASSISTED", "AUTOMATED"),
        transaction_type="BUY", execution_status__in=("PENDING", "PARTIAL"))
    if exclude_execution_id:
        holds = holds.exclude(trade_execution_id=exclude_execution_id)
    for price, quantity in holds.values_list("limit_price", "requested_quantity"):
        if not price or price <= 0:
            fail("Reconcile the pending Kite entry before another review.")
        cash -= price * quantity * (1 + _BUFFER)
    return cash


def verified_mapping(account, instrument):
    day = paper.now().date()
    rows = list(BrokerInstrument.objects.filter(
        broker=account.broker, instrument=instrument, is_active=True, effective_from__lte=day,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=day))[:2])
    if (account.broker.broker_code != "ZERODHA" or not account.organization_id
            or account.broker.organization_id not in (None, account.organization_id)
            or instrument.organization_id not in (None, account.organization_id)
            or instrument.exchange.organization_id not in (None, account.organization_id)
            or not instrument.is_active or not instrument.exchange.is_active
            or len(rows) != 1 or rows[0].broker_trading_symbol != instrument.trading_symbol):
        fail("A unique current Kite mapping for this workspace and symbol is required.")
    token = rows[0].broker_instrument_token
    if not token.isascii() or not token.isdecimal() or int(token) <= 0:
        fail("A valid Kite instrument token is required.")
    return rows[0]


def prepare(rec, user, account_id, scope, include_unscoped):
    if not review.guarded_code(rec.recommendation_code) or not review.review_is_current(rec, user, paper.now(), for_order=True):
        fail("This V55 signal is no longer available.")
    if not account_id or not scope or rec.organization_id != scope.pk:
        fail("Select Kite in the workspace that published this signal.")
    account = UserBrokerAccount.objects.filter(
        organization=scope, pk=account_id, user=user, is_connected=True, broker__broker_code="ZERODHA",
    ).select_related("broker").first()
    if not account or not account.is_usable or not account_capabilities(account)["orders"]:
        fail("A working Kite trading account is required.")
    legs = list(rec.legs.select_related("instrument__exchange")[:2])
    leg = legs[0] if len(legs) == 1 else None
    if (not leg or leg.product_type != "MIS" or leg.transaction_type != "BUY"
            or leg.instrument.instrument_type != "EQ" or leg.instrument.exchange.exchange_code != "NSE"
            or leg.instrument.trading_symbol != rec.underlying_symbol
            or leg.entry_price_max is None or leg.stop_loss_price is None):
        fail("Only one NSE intraday buy can be size-reviewed.")
    mapping = verified_mapping(account, leg.instrument)
    funds = BrokerAdapterFactory.get_adapter_for_account(account).get_funds()
    from apps.executions.entry_limits import allowance, quantity_ceiling
    daily=allowance(user.pk)
    remaining=Decimal(daily["remaining"])
    cash = equity_cash(funds)
    available = uncommitted_cash(account, cash)
    ceiling=min(quantity_ceiling(rec,leg,scope.pk), int(remaining // leg.entry_price_max),
                int(available // (leg.entry_price_max * (1 + _BUFFER))))
    if ceiling<1:
        fail("Available cash, daily turnover or strategy quantity allowance is exhausted.")
    result = sized_terms(cash, leg.entry_price_max, leg.stop_loss_price, ceiling)
    result["daily_turnover_remaining"]=daily["remaining"]
    result["daily_turnover_cap"]=daily["cap"]
    identity = dict(user=user.pk, rec=rec.pk, version=rec.version, org=scope.pk, account=account.pk, leg=leg.pk,
                    entry=str(leg.entry_price_max), stop=str(leg.stop_loss_price),
                    mapping=[mapping.pk, mapping.broker_instrument_token, mapping.broker_trading_symbol],
                    credential_version=account.credential_version)
    return identity, result


def quote(rec, user, account_id, scope, include_unscoped):
    identity, result = prepare(rec, user, account_id, scope, include_unscoped)
    return {**result, "ticket": signing.dumps({**identity, "quantity": result["quantity"]}, salt=_SALT)}


def confirm(ticket, rec, user, account_id, scope, include_unscoped, *, snapshot=None):
    if not ticket:
        fail("Review the account-based share quantity before confirming.")
    try:
        shown = signing.loads(ticket, salt=_SALT, max_age=35)
    except signing.BadSignature:
        fail("The sizing review expired. Open a fresh review.")
    current, result = prepare(rec, user, account_id, scope, include_unscoped)
    reviewed_quantity = shown.pop("quantity")
    if shown != current or not 1 <= reviewed_quantity <= result["quantity"]:
        fail("The account funds or terms changed. Review the updated quantity.")
    if snapshot is not None:
        snapshot["v55_mapping"] = current["mapping"]
        snapshot["cash"] = Decimal(result["cash"])
    return reviewed_quantity
