"""
Multi-leg Trade Execution Engine.

Implements:
- Idempotency key validation (BR-016)
- Blocking execution of HISTORICAL recommendations (BR-009)
- Subscription entitlement verification for PREMIUM/PLAN recommendations (BR-011)
- Lot size & tick size validation (BR-005)
- Execution-time immutable snapshots (BR-006)
- Reject AUTOMATED mode before reservation
- Independent per-leg order submission supporting partial fills & isolated failures (BR-008)
- Broker order-book & trade-book reconciliation
"""
from datetime import date, datetime, timezone
from decimal import Decimal
import logging
import re

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import models, transaction
from django.utils import timezone as django_timezone

from apps.brokers.account_capabilities import account_capabilities
from apps.brokers.models import UserBrokerAccount
from apps.executions.models import TradeExecution, TradeExecutionLeg
from apps.instruments.models import BrokerInstrument, Instrument
from apps.orders.models import BrokerOrder, BrokerOrderEvent, BrokerOrderFill
from apps.recommendations.models import Recommendation, equity_product, product_error
from apps.recommendations.services import serialize_recommendation_snapshot
from apps.subscriptions.services import ensure_user_entitlement
from common.exceptions import (
    BrokerIntegrationError,
    FeatureDisabledError,
    IdempotencyConflictError,
    NotFoundError,
    ValidationError,
)
from common.utilities import generate_idempotency_key, generate_reference_code
from integrations.brokers.base import OrderRequest
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.brokers.hosted_login import HOSTED_ADAPTERS
from integrations.brokers.hosted_orders import BrokerOrderSubmissionUnknown
from integrations.brokers.zerodha_order_egress import route_is_enforced

logger = logging.getLogger(__name__)
_HOSTED_SUBMISSION_STARTED = (
    "Broker submission started. If status remains pending, check the broker order book before trying again."
)


def _broadcast_order_event(user_id: int, payload: dict) -> None:
    """Push real-time execution/order updates over Django Channels if available."""
    try:
        channel_layer = get_channel_layer()
        if channel_layer is not None:
            async_to_sync(channel_layer.group_send)(
                f"user_orders_{user_id}",
                {"type": "order.update", "payload": payload},
            )
    except Exception as exc:
        logger.debug("WebSocket broadcast skipped: %s", exc)


def _kite_entry_limit(snapshot, side, leg_number):
    low, high = snapshot.get("entry_price_min"), snapshot.get("entry_price_max")
    # Use the band edge that permits a fill without exceeding the recommendation's price cap/floor.
    value = (high if high is not None else low) if side == "BUY" else (low if low is not None else high)
    if value is None:
        raise ValidationError(message=f"Leg {leg_number}: an entry price is required for Zerodha equity orders.",
                              code="ENTRY_PRICE_REQUIRED")
    return Decimal(str(value))


def _validate_tick_size(price: Decimal | None, tick_size: Decimal, leg_number: int) -> None:
    if price is None:
        return
    if price <= 0:
        raise ValidationError(
            message=f"Leg {leg_number}: price must be positive.",
            code="INVALID_PRICE",
        )
    if tick_size > 0 and (price % tick_size) != Decimal("0"):
        raise ValidationError(
            message=(
                f"Leg {leg_number}: price {price} is not a multiple of tick_size {tick_size} (BR-005)."
            ),
            code="INVALID_TICK_SIZE",
        )


def _recompute_execution_status(execution: TradeExecution) -> str:
    # Always query fresh rows from DB rather than potentially stale prefetch cache.
    legs = list(TradeExecutionLeg.objects.filter(trade_execution=execution))
    if not legs:
        return execution.execution_status

    statuses = {leg.execution_status for leg in legs}
    if statuses == {TradeExecutionLeg.LegExecutionStatus.FILLED}:
        new_status = TradeExecution.ExecutionStatus.COMPLETED
        execution.completed_at = execution.completed_at or datetime.now(timezone.utc)
    elif statuses == {TradeExecutionLeg.LegExecutionStatus.FAILED}:
        new_status = TradeExecution.ExecutionStatus.FAILED
    elif statuses == {TradeExecutionLeg.LegExecutionStatus.CANCELLED}:
        new_status = TradeExecution.ExecutionStatus.CANCELLED
    elif (
        TradeExecutionLeg.LegExecutionStatus.FILLED in statuses
        or TradeExecutionLeg.LegExecutionStatus.PARTIAL in statuses
    ):
        new_status = TradeExecution.ExecutionStatus.PARTIAL
    elif (statuses == {TradeExecutionLeg.LegExecutionStatus.PENDING}
          and TradeExecution.objects.filter(pk=execution.pk,
              recommendation_snapshot__entry_budget__dispatch_state="UNCLAIMED").exists()
          and not BrokerOrder.objects.filter(trade_execution_leg__trade_execution=execution).exists()):
        # Reading an empty order book does not constitute submission.
        new_status = TradeExecution.ExecutionStatus.PENDING
    elif TradeExecutionLeg.LegExecutionStatus.PENDING in statuses:
        new_status = TradeExecution.ExecutionStatus.SUBMITTED
    else:
        new_status = TradeExecution.ExecutionStatus.FAILED

    execution.execution_status = new_status
    execution.save(update_fields=["execution_status", "completed_at"])
    return new_status


def initiate_execution(
    *,
    user,
    recommendation: Recommendation,
    idempotency_key: str = "",
    execution_mode: str = TradeExecution.ExecutionMode.ASSISTED,
    user_broker_account_id: int | None = None,
    order_session: str = "REGULAR",
    lots: int = 1,
    investor_quantity_confirmed: bool = False,
    leg_overrides: list[dict] | None = None,
    manual_fills: list[dict] | None = None,
    organization=None,
    include_unscoped: bool = True,
    standalone_only: bool = False,
    v55_size_ticket: str = "",
) -> tuple[TradeExecution, bool]:
    """
    Validate business rules, create an execution batch + leg records inside an
    atomic transaction, and dispatch assisted broker orders asynchronously.
    Returns `(execution, created)`.
    """
    investor_defined = recommendation.investor_defined_quantity
    if investor_defined and (
        not investor_quantity_confirmed or not idempotency_key.strip()
        or execution_mode != TradeExecution.ExecutionMode.ASSISTED or order_session != "REGULAR"
        or any(item.get("quantity") is not None for item in (leg_overrides or []))
        or manual_fills
    ):
        raise ValidationError(message="Review and explicitly confirm investor quantity for the complete basket.", code="INVESTOR_QUANTITY_REQUIRED")
    after_market = order_session == "AMO"
    if order_session not in {"REGULAR", "AMO"} or (
        after_market and execution_mode != TradeExecution.ExecutionMode.ASSISTED
    ):
        raise ValidationError(message="After Market Orders require assisted execution.", code="INVALID_ORDER_SESSION")
    idem_key = (idempotency_key or "").strip() or generate_idempotency_key()

    def find_existing():
        existing = (
            TradeExecution.objects.filter(user=user, idempotency_key=idem_key)
            .select_related("user_broker_account", "recommendation")
            .prefetch_related("legs__instrument__exchange", "legs__broker_orders")
            .first()
        )
        if existing is None:
            return None
        if existing.recommendation_snapshot.get("order_session", "REGULAR") != order_session:
            raise IdempotencyConflictError(message="This request key already belongs to a different order session.")
        if organization is not None:
            existing_org_id = (
                existing.user_broker_account.organization_id
                if existing.user_broker_account_id is not None
                else existing.recommendation.organization_id
            )
            if (
                existing_org_id is not None and existing_org_id != organization.id
            ) or (existing_org_id is None and not include_unscoped):
                raise IdempotencyConflictError(
                    message="Idempotency key already used in another organization.",
                    code="IDEMPOTENCY_PARAMETER_MISMATCH",
                )
        if (existing.recommendation_id != recommendation.id or existing.total_lots != lots
                or existing.execution_mode != execution_mode
                or existing.user_broker_account_id != user_broker_account_id):
            raise IdempotencyConflictError(
                message="Idempotency key already used for a different execution request.",
                code="IDEMPOTENCY_PARAMETER_MISMATCH",
            )
        return existing

    existing = find_existing()
    if existing is not None:
        return existing, False

    from apps.recommendations.hybrid_v55 import review as hybrid_review
    from apps.recommendations.v55 import review as v55_review
    hybrid_entry = recommendation.recommendation_code.upper().startswith(hybrid_review.HYBRID_PREFIX)
    v55_entry = recommendation.recommendation_code.startswith(v55_review.PREFIX)
    reviewed_entry = v55_entry or hybrid_entry
    review = hybrid_review if hybrid_entry else v55_review
    review_error = "HYBRID_REVIEW_UNAVAILABLE" if hybrid_entry else "V55_REVIEW_UNAVAILABLE"
    from apps.organizations.risk_controls import require_entries_enabled
    if execution_mode != TradeExecution.ExecutionMode.MANUAL:
        require_entries_enabled(user.pk, (getattr(organization, "pk", None),
            recommendation.organization_id), v55=reviewed_entry)

    # BR-009: Block execution of HISTORICAL recommendations
    if recommendation.recommendation_type == Recommendation.RecommendationType.HISTORICAL:
        raise ValidationError(
            message="Historical recommendations cannot be executed as live trades (BR-009).",
            code="HISTORICAL_EXECUTION_FORBIDDEN",
        )

    if recommendation.status not in {
        Recommendation.Status.PUBLISHED,
        Recommendation.Status.ACTIVE,
    }:
        raise ValidationError(
            message=f"Recommendation in status '{recommendation.status}' is not open for execution.",
            code="RECOMMENDATION_NOT_EXECUTABLE",
        )

    if reviewed_entry and (
        execution_mode != TradeExecution.ExecutionMode.ASSISTED or after_market
        or lots != 1 or leg_overrides or manual_fills
        or not review.review_is_current(recommendation, user, review.paper.now())
        or (hybrid_entry and getattr(organization, "pk", None) != recommendation.organization_id)
    ):
        raise ValidationError(message="V55 signal expired or is unavailable for this review.",
                              code=review_error)

    # BR-011: Subscription entitlement check
    if recommendation.visibility in {
        Recommendation.Visibility.PREMIUM,
        Recommendation.Visibility.PLAN,
    }:
        required_plan = (
            recommendation.required_plan_code
            if recommendation.visibility == Recommendation.Visibility.PLAN
            else None
        )
        ensure_user_entitlement(user, required_plan_code=required_plan,
                                organization_id=recommendation.organization_id)

    if execution_mode == TradeExecution.ExecutionMode.AUTOMATED:
        raise FeatureDisabledError(
            message="Automated execution is disabled. Investor confirmation is required.",
            code="AUTOMATED_EXECUTION_DISABLED",
        )

    broker_account = None
    if execution_mode == TradeExecution.ExecutionMode.ASSISTED:
        if not user_broker_account_id:
            raise ValidationError(
                message="`user_broker_account_id` is required for broker-assisted execution.",
                code="BROKER_ACCOUNT_REQUIRED",
            )
        acct_qs = UserBrokerAccount.objects.filter(
            id=user_broker_account_id, user=user, is_connected=True
        ).select_related("broker")
        if organization is not None:
            if include_unscoped:
                acct_qs = acct_qs.filter(
                    models.Q(organization=organization)
                    | models.Q(organization__isnull=True)
                )
            else:
                acct_qs = acct_qs.filter(organization=organization)
        elif standalone_only:
            acct_qs = acct_qs.filter(organization__isnull=True)
        broker_account = acct_qs.first()
        if broker_account is None:
            raise NotFoundError(
                message="Connected broker account not found for user (BR-003).",
                code="BROKER_ACCOUNT_NOT_CONNECTED",
            )
        if not broker_account.is_usable:
            from apps.brokers.services import refresh_account_session_status
            refresh_account_session_status(broker_account)
            raise ValidationError(
                message="Broker session has expired. Reconnect the account before executing.",
                code="BROKER_RECONNECT_REQUIRED",
            )
        if not account_capabilities(broker_account)["orders"]:
            raise BrokerOperationNotSupportedError(
                message=(
                    f"{broker_account.broker.broker_name} is configured in read-only mode "
                    "and does not support order placement."
                ),
                code="BROKER_TRADING_NOT_SUPPORTED",
            )
    elif user_broker_account_id:
        acct_qs = UserBrokerAccount.objects.filter(
            id=user_broker_account_id, user=user
        )
        if organization is not None:
            if include_unscoped:
                acct_qs = acct_qs.filter(
                    models.Q(organization=organization)
                    | models.Q(organization__isnull=True)
                )
            else:
                acct_qs = acct_qs.filter(organization=organization)
        elif standalone_only:
            acct_qs = acct_qs.filter(organization__isnull=True)
        broker_account = acct_qs.first()
        if broker_account is None:
            raise NotFoundError(
                message="Broker account not found for the active organization.",
                code="BROKER_ACCOUNT_NOT_FOUND",
            )

    if (
        broker_account is not None
        and recommendation.organization_id is not None
        and broker_account.organization_id is not None
        and broker_account.organization_id != recommendation.organization_id
    ):
        raise ValidationError(
            message="Broker account organization does not match recommendation organization.",
            code="BROKER_ORGANIZATION_MISMATCH",
        )

    if execution_mode != TradeExecution.ExecutionMode.MANUAL:
        require_entries_enabled(user.pk, (getattr(organization, "pk", None),
            recommendation.organization_id, getattr(broker_account, "organization_id", None)),
            v55=reviewed_entry)

    rec_legs = list(
        recommendation.legs.select_related("instrument__exchange").order_by("leg_number")
    )
    if not rec_legs:
        raise ValidationError(
            message="Recommendation has no legs to execute (BR-001).",
            code="EMPTY_RECOMMENDATION_LEGS",
        )

    if reviewed_entry and (
        broker_account is None or broker_account.broker.broker_code != "ZERODHA"
        or len(rec_legs) != 1 or rec_legs[0].transaction_type != "BUY"
        or rec_legs[0].product_type != "MIS"
        or rec_legs[0].instrument.exchange.exchange_code != "NSE"
        or rec_legs[0].instrument.instrument_type != Instrument.InstrumentType.EQ
        or rec_legs[0].instrument.trading_symbol != recommendation.underlying_symbol
        or (hybrid_entry and (
            broker_account.organization_id != recommendation.organization_id
            or broker_account.broker.connection_mode == "DEMO"
        ))
    ):
        raise ValidationError(message="V55 review supports one NSE intraday buy through Kite.",
                              code=review_error)

    v55_quantity = None
    if reviewed_entry:
        from apps.recommendations.v55 import sizing
        v55_quantity = sizing.confirm(v55_size_ticket, recommendation, user, broker_account.pk,
                                      organization, include_unscoped)

    overrides_by_leg = {
        int(item["leg_number"]): item for item in (leg_overrides or []) if "leg_number" in item
    }
    manual_by_leg = {
        int(item["leg_number"]): item for item in (manual_fills or []) if "leg_number" in item
    }

    if lots < 1:
        raise ValidationError(message="`lots` must be >= 1.", code="INVALID_LOTS")

    if after_market and (
        len(rec_legs) != 1 or broker_account is None or broker_account.broker.broker_code != "ZERODHA"
        or not getattr(settings, "ZERODHA_AMO_ENABLED", False) or not route_is_enforced()
    ):
        raise ValidationError(message="After Market Orders are not enabled for this broker or strategy.",
                              code="BROKER_AMO_NOT_AVAILABLE")
    dhan = (
        broker_account is not None and broker_account.broker.broker_code == "DHAN"
        and execution_mode != TradeExecution.ExecutionMode.MANUAL
    )
    if dhan and len(rec_legs) != 1:
        raise ValidationError(message="Dhan currently supports single-leg equity orders only.",
                              code="DHAN_SINGLE_LEG_REQUIRED")
    snapshot = serialize_recommendation_snapshot(recommendation)
    if hybrid_entry:
        snapshot["hybrid_confirmed_quantity"] = v55_quantity
    if broker_account is not None:
        snapshot["broker_credential_version"] = broker_account.credential_version
        snapshot["broker_account_id"] = broker_account.pk
        snapshot["broker_id"] = broker_account.broker_id
        snapshot["broker_org_id"] = broker_account.organization_id
        snapshot["recommendation_org_id"] = recommendation.organization_id
    if organization is not None:
        snapshot["risk_scope_organization_id"] = organization.pk
    if after_market:
        snapshot["order_session"] = order_session
    snapshot_legs_by_num = {l["leg_number"]: l for l in snapshot.get("legs", [])}
    simulation_modes: dict[str, str] = {}

    prepared_legs: list[dict] = []
    for leg in rec_legs:
        inst = leg.instrument
        override = overrides_by_leg.get(leg.leg_number, {})
        order_type = override.get("order_type", "MARKET")
        if (
            execution_mode != TradeExecution.ExecutionMode.MANUAL
            and broker_account is not None
            and broker_account.broker.broker_code in HOSTED_ADAPTERS
            and (order_type != "LIMIT" or override.get("simulation_mode"))
        ):
            raise ValidationError(
                message="This broker only accepts day limit orders through Intuvane.",
                code="BROKER_LIMIT_ORDER_REQUIRED",
            )
        product_type = override.get("product_type") or equity_product(leg.product_type, inst, recommendation.validity)
        error = product_error(product_type, inst)
        if error:
            raise ValidationError(message=error, code="INVALID_ORDER_PRODUCT")
        if product_type != leg.product_type and leg.product_type == "NRML" and inst.instrument_type == "EQ":
            snapshot_legs_by_num.setdefault(leg.leg_number, {})["product_type"] = product_type
        limit_price = (
            Decimal(str(override["limit_price"]))
            if override.get("limit_price") is not None
            else None
        )
        if (not after_market and execution_mode != TradeExecution.ExecutionMode.MANUAL
                and broker_account and broker_account.broker.broker_code == "ZERODHA"
                and inst.instrument_type == "EQ"):
            expected = _kite_entry_limit(snapshot_legs_by_num[leg.leg_number], leg.transaction_type, leg.leg_number)
            if order_type not in ("MARKET", "LIMIT") or (limit_price is not None and limit_price != expected):
                raise ValidationError(message=f"Leg {leg.leg_number}: review the published entry limit.",
                                      code="ENTRY_LIMIT_MISMATCH")
            order_type, limit_price = "LIMIT", expected
        if after_market and (
            inst.exchange.exchange_code not in {"NSE", "BSE"} or inst.instrument_type != Instrument.InstrumentType.EQ
            or product_type != "CNC" or order_type != "LIMIT" or not limit_price or limit_price <= 0
            or override.get("simulation_mode")
        ):
            raise ValidationError(message="Choose a positive limit price for a single equity delivery AMO.",
                                  code="INVALID_AMO_ORDER")
        if dhan:
            _validate_dhan_order(inst, product_type, order_type, limit_price, override.get("simulation_mode"))
            _broker_order_mapping(broker_account, inst)
        _validate_tick_size(limit_price, inst.tick_size, leg.leg_number)

        is_equity_leg = (
            recommendation.category == Recommendation.Category.EQUITY
            or inst.instrument_type == Instrument.InstrumentType.EQ
        )
        if v55_quantity is not None:
            requested_qty = v55_quantity
        elif override.get("quantity") is not None:
            requested_qty = int(override["quantity"])
        elif is_equity_leg:
            requested_qty = lots * leg.recommended_quantity
        elif leg.quantity_type == "LOTS":
            requested_qty = lots * leg.recommended_quantity * inst.lot_size
        else:
            requested_qty = lots * leg.recommended_quantity

        if requested_qty < 1 or requested_qty > 2147483647:
            raise ValidationError(
                message=f"Leg {leg.leg_number}: quantity {requested_qty} must be >= 1.",
                code="INVALID_QUANTITY",
            )
        if not is_equity_leg and (requested_qty % inst.lot_size) != 0:
            raise ValidationError(
                message=(
                    f"Leg {leg.leg_number}: quantity {requested_qty} must be a positive "
                    f"multiple of lot_size {inst.lot_size} (BR-005)."
                ),
                code="INVALID_LOT_QUANTITY",
            )

        if override.get("simulation_mode"):
            simulation_modes[str(leg.leg_number)] = str(override["simulation_mode"])

        prepared_legs.append(
            {
                "leg": leg,
                "instrument": inst,
                "order_type": order_type,
                "product_type": product_type,
                "limit_price": limit_price,
                "requested_quantity": requested_qty,
                "leg_snapshot": snapshot_legs_by_num.get(leg.leg_number, {}),
            }
        )

    if investor_defined:
        from .entry_limits import quantity_ceiling, strategy_key, GENERAL
        from .models import StrategyQuantityLimit
        org_id = getattr(organization, "pk", None) or recommendation.organization_id
        if strategy_key(recommendation) != GENERAL:
            raise ValidationError(message="Managed strategy sizing cannot be overridden.", code="STRATEGY_QUANTITY_LIMIT")
        if any(item["requested_quantity"] > quantity_ceiling(recommendation, item["leg"], org_id) for item in prepared_legs):
            raise ValidationError(message="Requested quantity exceeds the administrator limit.", code="STRATEGY_QUANTITY_LIMIT")
        configured = StrategyQuantityLimit.objects.filter(organization_id=org_id, strategy_code=GENERAL).values_list("max_quantity", flat=True).first()
        if configured is not None and all(item["instrument"].instrument_type == "EQ" for item in prepared_legs) and sum(item["requested_quantity"] for item in prepared_legs) > configured:
            raise ValidationError(message="Total shares exceed the administrator limit.", code="STRATEGY_QUANTITY_LIMIT")
    from apps.executions.tasks import submit_execution_orders_task

    with transaction.atomic():
        from .entry_limits import is_live_account, bounded_value, reserve
        live_entry = execution_mode != TradeExecution.ExecutionMode.MANUAL and is_live_account(broker_account)
        if reviewed_entry or live_entry:
            from django.contrib.auth import get_user_model
            get_user_model().objects.select_for_update().get(pk=user.pk)
            # The first request may have committed while this one prepared its
            # legs. Preserve a same-key replay before checking fresh-key claims.
            existing = find_existing()
            if existing is not None:
                return existing, False
        if reviewed_entry:
            prior = TradeExecution.objects.filter(user=user, recommendation=recommendation)
            if any(not _released_before_dispatch(item) for item in prior):
                raise ValidationError(message="This V55 signal was already submitted. Check My Trades.",
                                      code="V55_ALREADY_SUBMITTED")
            if hybrid_entry:
                recommendation.refresh_from_db()
                if recommendation.version != snapshot["version"]:
                    raise ValidationError(message="Hybrid recommendation changed. Review again.", code=review_error)
            if not review.review_is_current(recommendation, user, review.paper.now()):
                raise ValidationError(message="V55 signal expired before submission.",
                                      code=review_error)
        if live_entry and TradeExecutionLeg.objects.filter(
            trade_execution__user_broker_account=broker_account,
            trade_execution__recommendation=recommendation,
            trade_execution__execution_mode__in=[TradeExecution.ExecutionMode.ASSISTED,
                                                   TradeExecution.ExecutionMode.AUTOMATED],
            execution_status=TradeExecutionLeg.LegExecutionStatus.PENDING,
        ).filter(models.Q(broker_orders__isnull=True) |
                 models.Q(broker_orders__broker_order_id__regex=r"^\s*$")).exists():
            raise ValidationError(
                message=("Dhan has not confirmed the previous submission. Check the Dhan order book before trying again."
                         if dhan else "A previous submission is pending or unconfirmed. Check the broker order book before trying again."),
                code="BROKER_SUBMISSION_UNCONFIRMED",
            )
        if live_entry:
            org_id = getattr(broker_account,"organization_id",None) or recommendation.organization_id
            amount=bounded_value(recommendation,prepared_legs,org_id)
            snapshot["entry_budget"] = {**reserve(user.pk, amount), "dispatch_state": "UNCLAIMED"}
        execution = TradeExecution.objects.create(
            execution_code=generate_reference_code("EXE"),
            user=user,
            recommendation=recommendation,
            user_broker_account=broker_account,
            execution_mode=execution_mode,
            total_legs=len(prepared_legs),
            total_lots=lots,
            execution_status=TradeExecution.ExecutionStatus.PENDING,
            recommendation_snapshot=snapshot,
            idempotency_key=idem_key,
            remarks="Manual execution recorded"
            if execution_mode == TradeExecution.ExecutionMode.MANUAL
            else "",
        )

        for item in prepared_legs:
            leg = item["leg"]
            manual = manual_by_leg.get(leg.leg_number)
            filled_qty = 0
            avg_price = Decimal("0.0000")
            leg_status = TradeExecutionLeg.LegExecutionStatus.PENDING
            executed_at = None
            remarks = ""

            if execution_mode == TradeExecution.ExecutionMode.MANUAL and manual:
                filled_qty = min(
                    item["requested_quantity"], int(manual.get("filled_quantity", 0))
                )
                avg_price = Decimal(str(manual.get("average_fill_price", "0")))
                if filled_qty == item["requested_quantity"]:
                    leg_status = TradeExecutionLeg.LegExecutionStatus.FILLED
                elif filled_qty > 0:
                    leg_status = TradeExecutionLeg.LegExecutionStatus.PARTIAL
                executed_at = datetime.now(timezone.utc) if filled_qty > 0 else None
                remarks = "Manual unverified user entry"

            TradeExecutionLeg.objects.create(
                trade_execution=execution,
                recommendation_leg=leg,
                leg_number=leg.leg_number,
                instrument=item["instrument"],
                transaction_type=leg.transaction_type,
                product_type=item["product_type"],
                order_type=item["order_type"],
                requested_quantity=item["requested_quantity"],
                filled_quantity=filled_qty,
                average_fill_price=avg_price,
                limit_price=item["limit_price"],
                execution_status=leg_status,
                leg_snapshot=item["leg_snapshot"],
                executed_at=executed_at,
                remarks=remarks,
            )

        if execution_mode == TradeExecution.ExecutionMode.MANUAL:
            _recompute_execution_status(execution)
        else:
            exec_id = execution.id
            sim_copy = dict(simulation_modes)
            def publish():
                try:
                    submit_execution_orders_task.delay(exec_id, simulation_modes=sim_copy)
                except Exception:
                    # The queue may have accepted the message. Fence every leg or retain the full reservation.
                    if not live_entry or not cancel_undispatched(exec_id):
                        raise
                    logger.warning("Execution %s cancelled before dispatch after queue failure", exec_id)

            transaction.on_commit(publish)

    execution.refresh_from_db()
    return execution, True


def _validate_dhan_order(instrument, product, order_type, price, simulated):
    if (
        instrument.instrument_type != Instrument.InstrumentType.EQ
        or instrument.exchange.exchange_code not in {"NSE", "BSE"}
        or product not in {"CNC", "MIS"} or simulated
        or order_type not in {"MARKET", "LIMIT"}
        or (order_type == "LIMIT" and (price is None or not price.is_finite() or price <= 0))
        or (order_type == "MARKET" and price is not None)
    ):
        raise ValidationError(
            message="Dhan supports regular NSE/BSE equity orders. For a limit order, enter a positive price.",
            code="INVALID_DHAN_ORDER",
        )


def _broker_order_mapping(account, instrument):
    mappings = BrokerInstrument.objects.filter(broker=account.broker, instrument=instrument, is_active=True)
    code = account.broker.broker_code
    if code not in HOSTED_ADAPTERS and code != "DHAN":
        return mappings.first()
    today = django_timezone.localdate()
    mappings = mappings.filter(effective_from__lte=today).filter(
        models.Q(effective_to__isnull=True) | models.Q(effective_to__gte=today)
    )
    mapping = mappings.first()
    if (
        not mapping or not mapping.broker_instrument_token or not mapping.broker_trading_symbol
        or (code == "DHAN" and (
            not re.fullmatch(r"[1-9][0-9]*", mapping.broker_instrument_token)
            or mappings.count() != 1
        ))
    ):
        raise ValidationError(
            message=(
                "No unambiguous active instrument mapping for this broker. No order was sent."
                if code == "DHAN" else "No active instrument mapping for this broker. No order was sent."
            ),
            code="BROKER_INSTRUMENT_MAPPING_REQUIRED",
        )
    return mapping


def _released_before_dispatch(execution):
    return (execution.execution_status == TradeExecution.ExecutionStatus.CANCELLED
            and execution.recommendation_snapshot.get("entry_budget", {}).get("dispatch_state") == "RELEASED")


@transaction.atomic
def cancel_undispatched(execution_id):
    """Cancel a whole never-claimed live batch. Old or uncertain records stay charged."""
    from .entry_limits import LEDGER_QUANTUM, day_at, positive
    from .models import DailyEntryBudget

    # Same lock order as reconciliation and worker claims. No I/O under these locks.
    legs = list(TradeExecutionLeg.objects.select_for_update().filter(
        trade_execution_id=execution_id).order_by("pk"))
    execution = TradeExecution.objects.select_for_update().get(pk=execution_id)
    if not isinstance(execution.recommendation_snapshot, dict):
        return False
    mark = execution.recommendation_snapshot.get("entry_budget")
    if (not isinstance(mark, dict) or mark.get("claimed_legs") or
            execution.execution_mode != TradeExecution.ExecutionMode.ASSISTED or
            execution.execution_status != TradeExecution.ExecutionStatus.PENDING or
            mark.get("dispatch_state") != "UNCLAIMED" or not legs or len(legs) != execution.total_legs):
        return False
    if any(leg.execution_status != TradeExecutionLeg.LegExecutionStatus.PENDING or
           leg.remarks or leg.executed_at or leg.filled_quantity or leg.average_fill_price or
           leg.transaction_type != "BUY" or leg.order_type != "LIMIT" or
           not leg.requested_quantity or not positive(leg.limit_price) for leg in legs):
        return False
    if BrokerOrder.objects.filter(trade_execution_leg__trade_execution_id=execution_id).exists():
        return False
    amount = positive(mark.get("amount"))
    if not amount or amount != sum(leg.limit_price * leg.requested_quantity for leg in legs):
        return False
    try:
        day = date.fromisoformat(mark["day"])
    except (KeyError, ValueError, TypeError):
        return False
    if day != day_at(execution.initiated_at):
        return False
    budget = DailyEntryBudget.objects.select_for_update().filter(user_id=execution.user_id, day=day).first()
    if not budget or budget.committed < amount:
        return False
    message = "Cancelled before broker dispatch. Review again and confirm a new request."
    budget.committed = (budget.committed - amount).quantize(LEDGER_QUANTUM)
    budget.save(update_fields=["committed", "updated_at"])
    execution.legs.update(execution_status=TradeExecutionLeg.LegExecutionStatus.CANCELLED, remarks=message)
    mark["dispatch_state"] = "RELEASED"
    execution.execution_status = TradeExecution.ExecutionStatus.CANCELLED
    execution.remarks = message
    execution.completed_at = django_timezone.now()
    execution.save(update_fields=["recommendation_snapshot", "execution_status", "remarks", "completed_at"])
    return True


def _update_unclaimed_leg(leg_id, *, remarks, status):
    # Re-read under the same row lock for both outcomes. Never hold it over broker I/O.
    with transaction.atomic():
        pending = TradeExecutionLeg.objects.filter(
            pk=leg_id, execution_status=TradeExecutionLeg.LegExecutionStatus.PENDING,
        ).exclude(remarks=_HOSTED_SUBMISSION_STARTED)
        leg = pending.select_for_update().order_by("pk").first()
        if leg is None or leg.broker_orders.exists():
            return False
        batch = TradeExecution.objects.select_for_update().get(pk=leg.trade_execution_id)
        mark = batch.recommendation_snapshot.get("entry_budget") or {}
        if "dispatch_state" in mark:
            claimed = mark.get("claimed_legs", [])
            if mark["dispatch_state"] not in {"UNCLAIMED", "CLAIMED"} or leg_id in claimed:
                return False
            if mark["dispatch_state"] == "CLAIMED" and not claimed:
                return False
            if remarks == _HOSTED_SUBMISSION_STARTED:
                # Persist the claim independently of mutable display text before any broker I/O.
                mark.update(dispatch_state="CLAIMED", claimed_legs=[*claimed, leg_id])
                batch.save(update_fields=["recommendation_snapshot"])
        return bool(pending.update(remarks=remarks, execution_status=status))


def process_assisted_execution_orders(
    execution_id: int, simulation_modes: dict | None = None
) -> dict:
    """
    Place broker orders leg-by-leg via `BrokerAdapter`.
    Partial fills or individual leg rejections do NOT roll back other placed legs.
    """
    execution = (
        TradeExecution.objects.select_related("user_broker_account__broker", "user", "recommendation")
        .prefetch_related(
            models.Prefetch(
                "legs",
                queryset=TradeExecutionLeg.objects.select_related(
                    "instrument__exchange"
                ).order_by("leg_number"),
            )
        )
        .filter(id=execution_id)
        .first()
    )
    if execution is None or execution.user_broker_account is None:
        return {"processed": False, "reason": "Execution or broker account missing"}

    if execution.execution_mode != TradeExecution.ExecutionMode.ASSISTED:
        return {"processed": False, "reason": "An assisted execution is required"}
    account = execution.user_broker_account
    from apps.recommendations.hybrid_v55 import review as hybrid_review
    saved_code = execution.recommendation_snapshot.get("recommendation_code", "")
    rec_code = getattr(execution.recommendation, "recommendation_code", "")
    hybrid_entry = (
        (isinstance(saved_code, str) and saved_code.upper().startswith(hybrid_review.HYBRID_PREFIX))
        or (isinstance(rec_code, str) and rec_code.upper().startswith(hybrid_review.HYBRID_PREFIX))
    )
    if hybrid_entry:
        legs = list(execution.legs.all())
        if (saved_code != execution.recommendation.recommendation_code or len(legs) != 1
                or not execution.recommendation_snapshot.get("entry_budget")
                or account.organization_id != execution.recommendation.organization_id
                or account.broker.broker_code != "ZERODHA" or account.broker.connection_mode == "DEMO"
                or not account.is_usable or execution.total_lots != 1 or simulation_modes
                or execution.recommendation_snapshot.get("order_session", "REGULAR") != "REGULAR"
                or execution.recommendation_snapshot.get("hybrid_confirmed_quantity") != legs[0].requested_quantity
                or legs[0].transaction_type != "BUY" or legs[0].product_type != "MIS"
                or not hybrid_review.review_is_current(execution.recommendation, execution.user, hybrid_review.paper.now())):
            cancel_undispatched(execution.pk)
            return {"processed": False, "reason": "Hybrid trade review is unavailable"}
    adapter = BrokerAdapterFactory.get_adapter_for_account(account)
    hosted = account.broker.broker_code in HOSTED_ADAPTERS
    dhan = account.broker.broker_code == "DHAN"
    after_market = execution.recommendation_snapshot.get("order_session") == "AMO"
    from apps.recommendations.v55 import review as v55_review
    v55_entry = str(execution.recommendation_snapshot.get("recommendation_code", "")).startswith(v55_review.PREFIX)
    from .entry_limits import is_live_account
    reviewed_entry = v55_entry or hybrid_entry
    guarded = hosted or dhan or after_market or reviewed_entry or is_live_account(account) or "entry_budget" in execution.recommendation_snapshot
    amo_allowed = not after_market or (
        account.broker.broker_code == "ZERODHA" and route_is_enforced()
        and getattr(settings, "ZERODHA_AMO_ENABLED", False)
    )
    if not amo_allowed or not account_capabilities(account)["orders"]:
        for exec_leg in execution.legs.all():
            _update_unclaimed_leg(
                exec_leg.pk,
                status=TradeExecutionLeg.LegExecutionStatus.FAILED,
                remarks=f"{account.broker.broker_name} is read-only; order execution disabled.",
            )
        _recompute_execution_status(execution)
        raise BrokerOperationNotSupportedError(
            message=(
                f"{account.broker.broker_name} is configured in read-only mode "
                "and does not support order placement."
            ),
            code="BROKER_TRADING_NOT_SUPPORTED",
        )
    sim_map = simulation_modes or {}
    now = datetime.now(timezone.utc)
    leg_results = []

    for exec_leg in execution.legs.all():
        if exec_leg.execution_status != TradeExecutionLeg.LegExecutionStatus.PENDING:
            continue

        if guarded:
            if not _update_unclaimed_leg(
                exec_leg.pk,
                status=TradeExecutionLeg.LegExecutionStatus.PENDING,
                remarks=_HOSTED_SUBMISSION_STARTED,
            ):
                continue
        elif BrokerOrder.objects.filter(trade_execution_leg=exec_leg).exists():
            continue

        acknowledged = False
        try:
            from apps.organizations.risk_controls import require_entries_enabled
            scope_ids = (account.organization_id, execution.recommendation.organization_id,
                         execution.recommendation_snapshot.get("risk_scope_organization_id"))
            require_entries_enabled(execution.user_id, scope_ids, v55=reviewed_entry)
            if v55_entry and not v55_review.review_is_current(
                    execution.recommendation, execution.user, v55_review.paper.now()):
                raise ValidationError(message="V55 signal expired before submission.",
                                      code="V55_REVIEW_UNAVAILABLE")
            inst = exec_leg.instrument
            error = product_error(exec_leg.product_type, inst)
            if error:
                raise ValidationError(message=error, code="INVALID_ORDER_PRODUCT")
            if not after_market and account.broker.broker_code == "ZERODHA" and inst.instrument_type == "EQ":
                expected = _kite_entry_limit(exec_leg.leg_snapshot, exec_leg.transaction_type, exec_leg.leg_number)
                if exec_leg.order_type != "LIMIT" or exec_leg.limit_price != expected:
                    raise ValidationError(message="Entry limit changed. Review the recommendation again.",
                                          code="ENTRY_LIMIT_MISMATCH")
                _validate_tick_size(expected, inst.tick_size, exec_leg.leg_number)
            if dhan:
                if len(execution.legs.all()) != 1:
                    raise ValidationError(message="Dhan currently supports single-leg equity orders only.",
                                          code="DHAN_SINGLE_LEG_REQUIRED")
                _validate_dhan_order(inst, exec_leg.product_type, exec_leg.order_type,
                                     exec_leg.limit_price, sim_map.get(str(exec_leg.leg_number)))
            mapping = _broker_order_mapping(account, inst)
            broker_symbol = mapping.broker_trading_symbol if mapping else inst.trading_symbol
            broker_token = (
                mapping.broker_instrument_token if mapping else inst.instrument_token
            )

            sim_mode = sim_map.get(str(exec_leg.leg_number))
            order_tag = f"WI-{execution.id}-L{exec_leg.leg_number}"
            if sim_mode:
                order_tag = f"{order_tag}-SIM:{sim_mode.upper()}"

            order_req = OrderRequest(
                exchange=inst.exchange.exchange_code,
                trading_symbol=broker_symbol,
                broker_instrument_token=broker_token,
                transaction_type=exec_leg.transaction_type,
                quantity=exec_leg.requested_quantity,
                order_type=exec_leg.order_type,
                product_type=exec_leg.product_type,
                price=exec_leg.limit_price,
                order_tag=order_tag,
                simulation_mode=sim_mode,
                order_session="AMO" if after_market else "REGULAR",
                validity="IOC" if hybrid_entry else "DAY",
            )

            from .kite_replay import ReplayAdapter
            # Recheck at dispatch, not only when a queued request was created.
            require_entries_enabled(execution.user_id, scope_ids, v55=reviewed_entry)
            if type(adapter) is not ReplayAdapter:
                from .entry_limits import dispatch_check
                dispatch_check(execution)
                if guarded:
                    current = Recommendation.objects.get(pk=execution.recommendation_id)
                    saved = execution.recommendation_snapshot
                    if (current.status not in {Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE}
                            or current.version != saved.get("version")
                            or current.organization_id != saved.get("recommendation_org_id")):
                        raise ValidationError(message="Recommendation changed. Review again.",
                                              code="RECOMMENDATION_NOT_EXECUTABLE")
                    fresh_account = UserBrokerAccount.objects.filter(
                        pk=account.pk, user_id=execution.user_id, broker_id=saved.get("broker_id"),
                        organization_id=saved.get("broker_org_id"), is_connected=True,
                        credential_version=saved.get("broker_credential_version"),
                    ).first()
                    if (not fresh_account or not fresh_account.is_usable
                            or account.pk != saved.get("broker_account_id")
                            or account.credential_version != fresh_account.credential_version):
                        raise ValidationError(message="Broker connection changed. Review again.",
                                              code="BROKER_ACCOUNT_CHANGED")
                    if current.visibility in {Recommendation.Visibility.PREMIUM, Recommendation.Visibility.PLAN}:
                        ensure_user_entitlement(
                            execution.user,
                            required_plan_code=current.required_plan_code if current.visibility == Recommendation.Visibility.PLAN else None,
                            organization_id=current.organization_id,
                        )
                    if hybrid_entry and not hybrid_review.review_is_current(
                            current, execution.user, hybrid_review.paper.now()):
                        raise ValidationError(message="Hybrid signal expired before broker submission.",
                                              code="HYBRID_REVIEW_UNAVAILABLE")
            try:
                if type(adapter) is ReplayAdapter:
                    resp = adapter.submit_mock_leg(order_req, exec_leg)
                else:
                    resp = adapter.place_order(order_req)
            except BrokerIntegrationError as exc:
                # Hosted adapters already distinguish an explicit rejection from
                # an uncertain transport result. Other live adapters must keep
                # the durable claim on all but known pre-acceptance failures.
                if guarded and not hosted and exc.code not in {
                    "BROKER_INVALID_INPUT", "BROKER_PERMISSION_DENIED", "BROKER_RECONNECT_REQUIRED",
                    "BROKER_RATE_LIMITED", "DHAN_STATIC_ROUTE_UNAVAILABLE",
                    "BROKER_NOT_CONFIGURED", "BROKER_OPERATION_NOT_SUPPORTED", "BROKER_CREDENTIALS_REQUIRED",
                }:
                    raise BrokerOrderSubmissionUnknown() from None
                raise
            except Exception:
                if guarded and type(adapter) is not ReplayAdapter:
                    raise BrokerOrderSubmissionUnknown() from None
                raise
            acknowledged = guarded
            if guarded and (not isinstance(resp.broker_order_id, str) or not resp.broker_order_id.strip()):
                raise BrokerOrderSubmissionUnknown()
            broker_order = BrokerOrder.objects.create(
                trade_execution_leg=exec_leg,
                user_broker_account=account,
                broker_order_id=resp.broker_order_id,
                exchange_order_id=resp.exchange_order_id or "",
                order_tag=order_tag,
                trading_symbol=broker_symbol,
                transaction_type=exec_leg.transaction_type,
                order_type=exec_leg.order_type,
                product_type=exec_leg.product_type,
                quantity=exec_leg.requested_quantity,
                filled_quantity=resp.filled_quantity,
                pending_quantity=resp.pending_quantity,
                price=exec_leg.limit_price,
                average_price=resp.average_price,
                order_status=resp.order_status,
                rejection_reason=resp.rejection_reason,
            )
            BrokerOrderEvent.objects.create(
                broker_order=broker_order,
                event_type="ORDER_SUBMITTED",
                previous_status="",
                new_status=resp.order_status,
                raw_response=resp.raw_response,
            )

            # Record any immediate fills from the broker trade book
            if resp.filled_quantity > 0:
                trades = [
                    t
                    for t in adapter.get_trade_book()
                    if t.broker_order_id == resp.broker_order_id
                ]
                if trades:
                    for tr in trades:
                        BrokerOrderFill.objects.get_or_create(
                            broker_order=broker_order,
                            broker_trade_id=tr.broker_trade_id,
                            defaults={
                                "fill_quantity": tr.fill_quantity,
                                "fill_price": tr.fill_price,
                                "exchange_timestamp": tr.exchange_timestamp,
                                "brokerage": tr.brokerage,
                                "charges": tr.charges,
                            },
                        )
                # A cumulative quantity is not a trade ID. Reconciliation imports broker fills later.

            if resp.order_status == BrokerOrder.OrderStatus.COMPLETE:
                exec_leg.execution_status = TradeExecutionLeg.LegExecutionStatus.FILLED
                exec_leg.executed_at = now
            elif resp.order_status == BrokerOrder.OrderStatus.PARTIAL:
                exec_leg.execution_status = TradeExecutionLeg.LegExecutionStatus.PARTIAL
                exec_leg.executed_at = now
            elif resp.order_status == BrokerOrder.OrderStatus.REJECTED:
                exec_leg.execution_status = TradeExecutionLeg.LegExecutionStatus.FAILED
                exec_leg.remarks = resp.rejection_reason
            else:
                exec_leg.execution_status = TradeExecutionLeg.LegExecutionStatus.PENDING

            if after_market and resp.order_status in {"PENDING", "OPEN"} and not resp.filled_quantity:
                exec_leg.remarks = "After Market Order accepted by the broker; not filled."
            elif (hosted or dhan) and resp.order_status != BrokerOrder.OrderStatus.REJECTED:
                exec_leg.remarks = ""
            exec_leg.filled_quantity = resp.filled_quantity
            exec_leg.average_fill_price = resp.average_price
            # Reconciliation can win while the adapter reads the trade book.
            if not TradeExecutionLeg.objects.filter(
                pk=exec_leg.pk, execution_status=TradeExecutionLeg.LegExecutionStatus.PENDING,
                filled_quantity__lte=resp.filled_quantity,
            ).update(execution_status=exec_leg.execution_status, remarks=exec_leg.remarks,
                     executed_at=exec_leg.executed_at, filled_quantity=exec_leg.filled_quantity,
                     average_fill_price=exec_leg.average_fill_price):
                exec_leg.refresh_from_db()

            leg_results.append(
                {
                    "leg_number": exec_leg.leg_number,
                    "status": exec_leg.execution_status,
                    "broker_order_id": resp.broker_order_id,
                }
            )
        except BrokerOrderSubmissionUnknown:
            # The durable dispatch claim remains in place. Do not mark this as rejected.
            leg_results.append(
                {
                    "leg_number": exec_leg.leg_number,
                    "status": TradeExecutionLeg.LegExecutionStatus.PENDING,
                    "error": _HOSTED_SUBMISSION_STARTED,
                }
            )
        except Exception as exc:
            logger.exception(
                "Order placement failed for execution %s leg %s",
                execution.execution_code,
                exec_leg.leg_number,
            )
            if acknowledged:
                # A broker acknowledgment already exists even if local persistence failed.
                leg_results.append(
                    {"leg_number": exec_leg.leg_number, "status": TradeExecutionLeg.LegExecutionStatus.PENDING,
                     "error": _HOSTED_SUBMISSION_STARTED}
                )
                continue
            exec_leg.execution_status = TradeExecutionLeg.LegExecutionStatus.FAILED
            exec_leg.remarks = str(exc)
            exec_leg.save(update_fields=["execution_status", "remarks"])
            leg_results.append(
                {
                    "leg_number": exec_leg.leg_number,
                    "status": TradeExecutionLeg.LegExecutionStatus.FAILED,
                    "error": str(exc),
                }
            )

    final_status = _recompute_execution_status(execution)

    # Recalculate strategy P&L based on actual fills
    from apps.analytics.services import recalculate_strategy_pnl

    recalculate_strategy_pnl(execution)

    _broadcast_order_event(
        execution.user_id,
        {
            "execution_id": execution.id,
            "execution_code": execution.execution_code,
            "execution_status": final_status,
            "legs": leg_results,
        },
    )
    return {
        "processed": True,
        "execution_id": execution.id,
        "execution_status": final_status,
        "legs": leg_results,
    }


def reconcile_execution(*, execution: TradeExecution) -> TradeExecution:
    """
    Reconcile all broker orders in an execution batch against the broker's
    order book and trade book (BR-016).
    """
    if execution.user_broker_account is None:
        return execution

    adapter = BrokerAdapterFactory.get_adapter_for_account(
        execution.user_broker_account
    )
    if not account_capabilities(execution.user_broker_account)["orders"]:
        raise BrokerOperationNotSupportedError(
            message=(
                f"{execution.user_broker_account.broker.broker_name} is read-only "
                "and does not support order reconciliation."
            ),
            code="BROKER_TRADING_NOT_SUPPORTED",
        )
    after_market = execution.recommendation_snapshot.get("order_session") == "AMO"
    order_book = {e.broker_order_id: e for e in adapter.get_order_book()}
    trades_by_order: dict[str, list] = {}
    for tr in adapter.get_trade_book():
        trades_by_order.setdefault(tr.broker_order_id, []).append(tr)

    now = datetime.now(timezone.utc)
    with transaction.atomic():
        for exec_leg in execution.legs.select_for_update().order_by("pk"):
            for order in exec_leg.broker_orders.select_for_update().order_by("pk"):
                ob_entry = order_book.get(order.broker_order_id)
                if ob_entry is None:
                    continue
                market_status = ob_entry.order_status
                if after_market and market_status in {"AMO REQ RECEIVED", "AMO REQUEST RECEIVED"}:
                    market_status = BrokerOrder.OrderStatus.PENDING
                prev_status = order.order_status
                terminal = {BrokerOrder.OrderStatus.COMPLETE, BrokerOrder.OrderStatus.CANCELLED,
                            BrokerOrder.OrderStatus.REJECTED}
                preserve_status = (
                    (prev_status in terminal and market_status != BrokerOrder.OrderStatus.COMPLETE)
                    or (prev_status == BrokerOrder.OrderStatus.PARTIAL and market_status in {"OPEN", "PENDING"})
                )
                if preserve_status:
                    market_status = prev_status
                if (ob_entry.filled_quantity >= order.filled_quantity
                        and (market_status != prev_status or ob_entry.filled_quantity > order.filled_quantity)):
                    order.order_status = market_status
                    order.filled_quantity = ob_entry.filled_quantity
                    order.pending_quantity = 0 if market_status in terminal else ob_entry.pending_quantity
                    order.average_price = ob_entry.average_price
                    if not preserve_status:
                        order.rejection_reason = ob_entry.rejection_reason
                    order.save()
                    BrokerOrderEvent.objects.create(
                        broker_order=order,
                        event_type="ORDER_RECONCILED",
                        previous_status=prev_status,
                        new_status=market_status,
                        raw_response=ob_entry.raw_response,
                    )
                for tr in trades_by_order.get(order.broker_order_id, []):
                    BrokerOrderFill.objects.get_or_create(
                        broker_order=order,
                        broker_trade_id=tr.broker_trade_id,
                        defaults={
                            "fill_quantity": tr.fill_quantity,
                            "fill_price": tr.fill_price,
                            "exchange_timestamp": tr.exchange_timestamp,
                            "brokerage": tr.brokerage,
                            "charges": tr.charges,
                        },
                    )
                exec_leg.filled_quantity = order.filled_quantity
                exec_leg.average_fill_price = order.average_price
                if order.order_status == BrokerOrder.OrderStatus.COMPLETE:
                    exec_leg.execution_status = TradeExecutionLeg.LegExecutionStatus.FILLED
                    exec_leg.executed_at = exec_leg.executed_at or now
                elif order.order_status == BrokerOrder.OrderStatus.PARTIAL:
                    exec_leg.execution_status = TradeExecutionLeg.LegExecutionStatus.PARTIAL
                    exec_leg.executed_at = exec_leg.executed_at or now
                elif order.order_status == BrokerOrder.OrderStatus.REJECTED:
                    exec_leg.execution_status = TradeExecutionLeg.LegExecutionStatus.FAILED
                elif order.order_status == BrokerOrder.OrderStatus.CANCELLED:
                    exec_leg.execution_status = TradeExecutionLeg.LegExecutionStatus.CANCELLED
                if (after_market or execution.user_broker_account.broker.broker_code == "DHAN") and exec_leg.execution_status != TradeExecutionLeg.LegExecutionStatus.PENDING:
                    exec_leg.remarks = order.rejection_reason
                exec_leg.save()

        _recompute_execution_status(execution)

    from apps.analytics.services import recalculate_strategy_pnl

    recalculate_strategy_pnl(execution)
    execution.refresh_from_db()
    return execution
