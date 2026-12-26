"""
Strategy and portfolio P&L calculation services.

BR-012: Actual P&L must be computed from actual broker fills (or manual execution
entries) and itemized charges, never from indicative recommendation prices.
"""
from datetime import datetime, timezone
from decimal import Decimal

from django.db import models, transaction

from apps.brokers.models import UserBrokerAccount
from apps.executions.models import TradeExecution
from apps.instruments.models import BrokerInstrument, Exchange, Instrument
from apps.marketdata.models import MarketQuote
from apps.orders.models import BrokerOrderFill
from apps.portfolio.models import Holding, PortfolioSnapshot, Position, StrategyPnL
from common.exceptions import ValidationError
from integrations.brokers.exceptions import BrokerSessionExpiredError
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.marketdata.mock import get_market_data_provider


def _get_latest_price(instrument: Instrument, fallback: Decimal = Decimal("0")) -> Decimal:
    quote = MarketQuote.objects.filter(instrument=instrument).first()
    if quote is not None and quote.last_price > 0:
        return quote.last_price
    try:
        provider = get_market_data_provider()
        q_map = provider.get_quotes(
            [
                {
                    "exchange": instrument.exchange.exchange_code,
                    "trading_symbol": instrument.trading_symbol,
                }
            ]
        )
        if instrument.trading_symbol in q_map:
            return q_map[instrument.trading_symbol].last_price
    except Exception:
        pass
    return fallback


def recalculate_strategy_pnl(execution: TradeExecution) -> StrategyPnL:
    """
    Compute strategy-level gross P&L, statutory Indian charges (brokerage,
    exchange txn charges, STT, GST, stamp duty, SEBI charges), net realized P&L,
    and unrealized MTM P&L from actual execution fills.
    """
    legs = list(
        execution.legs.select_related("instrument__exchange").prefetch_related(
            "broker_orders__fills"
        )
    )

    total_buy_turnover = Decimal("0.00")
    total_sell_turnover = Decimal("0.00")
    brokerage = Decimal("0.00")
    unrealized_pnl = Decimal("0.00")
    gross_realized_pnl = Decimal("0.00")

    # Track net open quantities per instrument across strategy legs
    per_instrument: dict[int, dict] = {}

    for leg in legs:
        fills = []
        for bo in leg.broker_orders.all():
            fills.extend(bo.fills.all())

        if fills:
            leg_qty = sum(f.fill_quantity for f in fills)
            leg_value = sum(Decimal(f.fill_quantity) * f.fill_price for f in fills)
            brokerage += sum(f.brokerage for f in fills)
        else:
            # Manual mode or pre-fill leg
            leg_qty = leg.filled_quantity
            leg_value = Decimal(leg.filled_quantity) * leg.average_fill_price
            if leg_qty > 0 and execution.execution_mode == TradeExecution.ExecutionMode.ASSISTED:
                brokerage += Decimal("20.00")

        if leg_qty <= 0:
            continue

        entry = per_instrument.setdefault(
            leg.instrument_id,
            {
                "instrument": leg.instrument,
                "buy_qty": 0,
                "buy_val": Decimal("0.00"),
                "sell_qty": 0,
                "sell_val": Decimal("0.00"),
                "last_fill_price": leg.average_fill_price,
            },
        )
        if leg.transaction_type == "BUY":
            entry["buy_qty"] += leg_qty
            entry["buy_val"] += leg_value
            total_buy_turnover += leg_value
        else:
            entry["sell_qty"] += leg_qty
            entry["sell_val"] += leg_value
            total_sell_turnover += leg_value

    for item in per_instrument.values():
        b_qty = item["buy_qty"]
        s_qty = item["sell_qty"]
        matched_qty = min(b_qty, s_qty)
        avg_buy = (item["buy_val"] / Decimal(b_qty)) if b_qty else Decimal("0.00")
        avg_sell = (item["sell_val"] / Decimal(s_qty)) if s_qty else Decimal("0.00")

        if matched_qty > 0:
            gross_realized_pnl += (avg_sell - avg_buy) * Decimal(matched_qty)

        net_open = b_qty - s_qty
        if net_open != 0:
            ltp = _get_latest_price(
                item["instrument"],
                fallback=avg_buy if net_open > 0 else avg_sell,
            )
            if net_open > 0:
                unrealized_pnl += (ltp - avg_buy) * Decimal(net_open)
            else:
                unrealized_pnl += (avg_sell - ltp) * Decimal(abs(net_open))

    turnover = total_buy_turnover + total_sell_turnover
    exchange_charges = (turnover * Decimal("0.000325")).quantize(Decimal("0.01"))
    stt = (total_sell_turnover * Decimal("0.00025")).quantize(Decimal("0.01"))
    stamp_duty = (total_buy_turnover * Decimal("0.00003")).quantize(Decimal("0.01"))
    other_charges = (turnover * Decimal("0.000001")).quantize(Decimal("0.01"))  # SEBI turnover fee
    gst = ((brokerage + exchange_charges + other_charges) * Decimal("0.18")).quantize(
        Decimal("0.01")
    )

    total_charges = brokerage + exchange_charges + stt + gst + stamp_duty + other_charges
    gross_realized_q = gross_realized_pnl.quantize(Decimal("0.01"))
    net_realized_q = (gross_realized_q - total_charges).quantize(Decimal("0.01"))
    unrealized_q = unrealized_pnl.quantize(Decimal("0.01"))

    strategy_pnl, _ = StrategyPnL.objects.update_or_create(
        trade_execution=execution,
        defaults={
            "gross_realized_pnl": gross_realized_q,
            "brokerage": brokerage.quantize(Decimal("0.01")),
            "exchange_charges": exchange_charges,
            "stt": stt,
            "gst": gst,
            "stamp_duty": stamp_duty,
            "other_charges": other_charges,
            "net_realized_pnl": net_realized_q,
            "unrealized_pnl": unrealized_q,
        },
    )
    return strategy_pnl


def _serialize_position_summary(pos) -> dict:
    return {
        "exchange": pos.exchange,
        "trading_symbol": pos.trading_symbol,
        "product_type": pos.product_type,
        "position_scope": pos.position_scope,
        "quantity": pos.net_quantity,
        "overnight_quantity": pos.overnight_quantity,
        "instrument_token": pos.instrument_token,
        "average_price": str(pos.average_price),
        "last_price": str(pos.last_price),
        "realized_pnl": str(pos.realized_pnl),
        "unrealized_pnl": str(pos.unrealized_pnl),
        "m2m": str(pos.m2m),
    }


def sync_broker_account_portfolio(
    account: UserBrokerAccount,
    *,
    profile=None,
    funds=None,
    holdings_data: list | None = None,
    positions_breakdown: dict | None = None,
) -> dict:
    """Sync positions & holdings from a connected broker account into WiseInvestor DB."""
    if holdings_data is not None and not isinstance(holdings_data, list):
        raise ValidationError(
            message="Malformed holdings data from broker.",
            code="BROKER_SYNC_MALFORMED",
        )
    if positions_breakdown is not None and not isinstance(positions_breakdown, dict):
        raise ValidationError(
            message="Malformed positions data from broker.",
            code="BROKER_SYNC_MALFORMED",
        )
    net_raw = positions_breakdown.get("net") if positions_breakdown is not None else None
    if net_raw is not None and not isinstance(net_raw, list):
        raise ValidationError(
            message="Malformed positions net breakdown from broker.",
            code="BROKER_SYNC_MALFORMED",
        )
    day_raw = positions_breakdown.get("day") if positions_breakdown is not None else None
    if day_raw is not None and not isinstance(day_raw, list):
        raise ValidationError(
            message="Malformed positions day breakdown from broker.",
            code="BROKER_SYNC_MALFORMED",
        )

    adapter = BrokerAdapterFactory.get_adapter_for_account(account)
    now = datetime.now(timezone.utc)
    if positions_breakdown is None:
        positions_breakdown = adapter.get_positions_breakdown()
    net_positions = list(positions_breakdown.get("net") or [])
    day_positions = list(positions_breakdown.get("day") or [])
    if holdings_data is None:
        holdings_data = adapter.get_holdings()

    partial_warnings: list[str] = []
    if funds is None:
        try:
            funds = adapter.get_funds()
        except BrokerSessionExpiredError:
            raise
        except Exception as exc:  # noqa: BLE001 - optional metadata refresh may be partial
            partial_warnings.append(f"funds:{type(exc).__name__}")
            funds = None

    # Network calls are finished. Lock only the DB persistence phase, so a
    # retired session cannot replace a newer connection's entire snapshot.
    from apps.brokers.services import broker_session_matches

    with transaction.atomic():
        current = UserBrokerAccount.objects.select_for_update().get(pk=account.pk)
        if not broker_session_matches(current, account):
            raise ValidationError(
                message="Broker connection changed while syncing. Please retry.",
                code="BROKER_SYNC_SESSION_CHANGED",
            )
        synced_position_keys = set()
        synced_holding_inst_ids = set()

        for pos in net_positions:
            exch, _ = Exchange.objects.get_or_create(
                exchange_code=pos.exchange,
                defaults={"exchange_name": pos.exchange},
            )
            inst, _ = Instrument.objects.get_or_create(
                exchange=exch,
                trading_symbol=pos.trading_symbol,
                defaults={
                    "underlying_symbol": pos.trading_symbol,
                    "instrument_token": (pos.instrument_token or "")[:64],
                },
            )
            if pos.instrument_token and not inst.instrument_token:
                inst.instrument_token = pos.instrument_token[:64]
                inst.save(update_fields=["instrument_token", "updated_at"])
            if pos.instrument_token:
                BrokerInstrument.objects.update_or_create(
                    broker=account.broker,
                    instrument=inst,
                    effective_from=now.date(),
                    defaults={
                        "broker_instrument_token": pos.instrument_token[:100],
                        "broker_trading_symbol": pos.trading_symbol[:100],
                        "is_active": True,
                    },
                )
            Position.objects.update_or_create(
                user_broker_account=account,
                instrument=inst,
                product_type=pos.product_type,
                defaults={
                    "user": account.user,
                    "net_quantity": pos.net_quantity,
                    "average_buy_price": pos.average_buy_price,
                    "average_sell_price": pos.average_sell_price,
                    "realized_pnl": pos.realized_pnl,
                    "unrealized_pnl": pos.unrealized_pnl,
                    "last_market_price": pos.last_price,
                    "last_synced_at": now,
                },
            )
            synced_position_keys.add((inst.id, pos.product_type))

        for hold in holdings_data:
            exch, _ = Exchange.objects.get_or_create(
                exchange_code=hold.exchange,
                defaults={"exchange_name": hold.exchange},
            )
            inst, _ = Instrument.objects.get_or_create(
                exchange=exch,
                trading_symbol=hold.trading_symbol,
                defaults={
                    "underlying_symbol": hold.trading_symbol,
                    "isin": (hold.isin or "")[:20],
                    "instrument_token": (hold.instrument_token or "")[:64],
                },
            )
            inst_updates = []
            if hold.isin and not inst.isin:
                inst.isin = hold.isin[:20]
                inst_updates.append("isin")
            if hold.instrument_token and not inst.instrument_token:
                inst.instrument_token = hold.instrument_token[:64]
                inst_updates.append("instrument_token")
            if inst_updates:
                inst_updates.append("updated_at")
                inst.save(update_fields=inst_updates)
            if hold.instrument_token:
                BrokerInstrument.objects.update_or_create(
                    broker=account.broker,
                    instrument=inst,
                    effective_from=now.date(),
                    defaults={
                        "broker_instrument_token": hold.instrument_token[:100],
                        "broker_trading_symbol": hold.trading_symbol[:100],
                        "is_active": True,
                    },
                )
            Holding.objects.update_or_create(
                user_broker_account=account,
                instrument=inst,
                defaults={
                    "user": account.user,
                    "quantity": hold.quantity,
                    "average_price": hold.average_price,
                    "current_price": hold.current_price,
                    "investment_value": hold.investment_value,
                    "current_value": hold.current_value,
                    "unrealized_pnl": hold.unrealized_pnl,
                    "last_synced_at": now,
                },
            )
            synced_holding_inst_ids.add(inst.id)

        # Reconcile stale records for this account (complete provider snapshot reconciliation)
        for p in Position.objects.filter(user_broker_account=account):
            if (p.instrument_id, p.product_type) not in synced_position_keys:
                p.delete()

        for h in Holding.objects.filter(user_broker_account=account):
            if h.instrument_id not in synced_holding_inst_ids:
                h.delete()

        metadata = dict(current.metadata or {})
        if profile is not None:
            metadata["profile"] = {
                "client_id": profile.client_id,
                "name": profile.name,
                "broker_name": profile.broker_name,
                "exchanges": list(profile.exchanges or []),
                "products": list(profile.products or []),
            }
        if funds is not None:
            metadata["funds_summary"] = {
                "available_cash": str(funds.available_cash),
                "utilized_margin": str(funds.utilized_margin),
                "total_balance": str(funds.total_balance),
                "collateral": str(funds.collateral),
                "currency": funds.currency,
                "segments": funds.segments,
            }
        metadata["positions_breakdown"] = {
            "net_count": len(net_positions),
            "day_count": len(day_positions),
            "net": [_serialize_position_summary(p) for p in net_positions],
            "day": [_serialize_position_summary(p) for p in day_positions],
        }
        metadata["partial_warnings"] = partial_warnings
        account.metadata = metadata

        account.mark_sync_success(now)
        account.save(
            update_fields=[
                "metadata",
                "last_sync_at",
                "last_sync_status",
                "last_sync_error",
                "updated_at",
            ]
        )

        summary = get_consolidated_portfolio_summary(account.user)
        PortfolioSnapshot.objects.update_or_create(
            user=account.user,
            snapshot_date=now.date(),
            defaults={
                "invested_value": Decimal(summary["invested_value"]),
                "current_value": Decimal(summary["current_value"]),
                "realized_pnl": Decimal(summary["realized_pnl"]),
                "unrealized_pnl": Decimal(summary["unrealized_pnl"]),
                "total_pnl": Decimal(summary["total_pnl"]),
                "broker_count": summary["connected_broker_count"],
            },
        )
    return {
        "account_id": account.id,
        "broker_code": account.broker.broker_code,
        "positions_synced": len(net_positions),
        "net_positions_count": len(net_positions),
        "day_positions_count": len(day_positions),
        "holdings_synced": len(holdings_data),
        "partial_warnings": partial_warnings,
    }


def _account_relation_q(
    prefix: str,
    *,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
) -> models.Q:
    field = f"{prefix}organization" if prefix else "organization"
    null_field = f"{prefix}organization__isnull" if prefix else "organization__isnull"
    if organization is None:
        return models.Q(**{null_field: True}) if standalone_only else models.Q()
    if include_unscoped:
        return models.Q(**{field: organization}) | models.Q(**{null_field: True})
    return models.Q(**{field: organization})


def _execution_org_q(
    prefix: str = "",
    *,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
) -> models.Q:
    acct_org = f"{prefix}user_broker_account__organization"
    acct_null = f"{prefix}user_broker_account__isnull"
    acct_org_null = f"{prefix}user_broker_account__organization__isnull"
    rec_org = f"{prefix}recommendation__organization"
    rec_org_null = f"{prefix}recommendation__organization__isnull"
    if organization is None:
        if not standalone_only:
            return models.Q()
        return models.Q(**{acct_org_null: True}) | models.Q(
            **{acct_null: True, rec_org_null: True}
        )
    if not include_unscoped:
        return models.Q(**{acct_org: organization}) | models.Q(
            **{acct_null: True, rec_org: organization}
        )
    return (
        models.Q(**{acct_org: organization})
        | models.Q(**{acct_org_null: True, rec_org: organization})
        | models.Q(**{acct_org_null: True, rec_org_null: True})
        | models.Q(**{acct_null: True, rec_org: organization})
        | models.Q(**{acct_null: True, rec_org_null: True})
    )


def _sum_decimal_rows(queryset, *fields):
    """Count rows and sum selected Decimal columns without hydrating model objects."""
    count = 0
    totals = [Decimal("0.00")] * len(fields)
    for row in queryset.values_list(*fields).iterator(chunk_size=512):
        count += 1
        for index, value in enumerate(row):
            totals[index] += value
    return count, totals


def get_consolidated_portfolio_summary(
    user,
    *,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
) -> dict:
    """Compute consolidated multi-broker portfolio metrics for `user` and org scope."""
    holding_qs = Holding.objects.filter(user=user)
    position_qs = Position.objects.filter(user=user)
    strategy_qs = StrategyPnL.objects.filter(trade_execution__user=user)
    broker_qs = UserBrokerAccount.objects.filter(
        user=user,
        is_connected=True,
        status=UserBrokerAccount.Status.CONNECTED,
    ).filter(
        models.Q(token_expiry__isnull=True)
        | models.Q(token_expiry__gt=datetime.now(timezone.utc))
    )

    if organization is not None or standalone_only:
        holding_qs = holding_qs.filter(
            _account_relation_q(
                "user_broker_account__",
                organization=organization,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )
        position_qs = position_qs.filter(
            _account_relation_q(
                "user_broker_account__",
                organization=organization,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )
        strategy_qs = strategy_qs.filter(
            _execution_org_q(
                "trade_execution__",
                organization=organization,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )
        broker_qs = broker_qs.filter(
            _account_relation_q(
                "",
                organization=organization,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )

    # Keep exact Python Decimal accumulation rather than SQL SUM (SQLite's
    # SUM of NUMERIC columns can round binary-floating intermediates).
    # Project only the required amounts and count rows in the same query.
    holdings_count, (invested, current, holding_unrealized) = _sum_decimal_rows(
        holding_qs, "investment_value", "current_value", "unrealized_pnl"
    )
    positions_count, (position_realized, position_unrealized) = _sum_decimal_rows(
        position_qs, "realized_pnl", "unrealized_pnl"
    )
    strategies_count, (strategy_net_realized, strategy_unrealized) = _sum_decimal_rows(
        strategy_qs, "net_realized_pnl", "unrealized_pnl"
    )
    connected_brokers = broker_qs.count()

    realized = position_realized if positions_count else strategy_net_realized
    unrealized = holding_unrealized + (
        position_unrealized if positions_count else strategy_unrealized
    )
    total_pnl = (realized + unrealized).quantize(Decimal("0.01"))

    return {
        "connected_broker_count": connected_brokers,
        "holdings_count": holdings_count,
        "positions_count": positions_count,
        "strategy_executions_count": strategies_count,
        "invested_value": str(invested.quantize(Decimal("0.01"))),
        "current_value": str(current.quantize(Decimal("0.01"))),
        "realized_pnl": str(realized.quantize(Decimal("0.01"))),
        "unrealized_pnl": str(unrealized.quantize(Decimal("0.01"))),
        "total_pnl": str(total_pnl),
    }
