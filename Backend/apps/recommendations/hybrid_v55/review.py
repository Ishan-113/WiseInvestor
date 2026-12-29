"""Turn verified independent Hybrid observations into analyst Recommendation drafts."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from apps.instruments.models import Instrument
from ..models import Recommendation
from ..services import create_recommendation, transition_recommendation_status
from ..v55 import paper
from ..v55.review import auto_publish_allowed

HYBRID_PREFIX = "V55-HYBRID-"


def hybrid_code_for(day: dt.date | str, symbol: str) -> str:
    stamp = day.isoformat() if isinstance(day, dt.date) else str(day)
    return f"{HYBRID_PREFIX}{stamp}-{symbol}"


@transaction.atomic
def prepare_hybrid_draft(org, analyst, entry_row: dict, clock: dt.datetime):
    """Create one idempotent DRAFT Recommendation for an independent Hybrid observation."""
    if not isinstance(entry_row, dict) or entry_row.get("arm") == "baseline":
        raise ValueError("Inherited V55 Long observations use the V55 Long draft workflow.")
    symbol = entry_row.get("ticker", "")
    if not symbol:
        raise ValueError("Missing symbol for Hybrid draft.")
    day = dt.date.fromisoformat(str(entry_row["date"]))
    if day != clock.date():
        raise ValueError("Hybrid draft requires a current-session observation.")

    code = hybrid_code_for(day, symbol)
    instrument = (
        Instrument.objects.select_related("exchange")
        .filter(
            exchange__exchange_code="NSE",
            exchange__is_active=True,
            is_active=True,
            instrument_type=Instrument.InstrumentType.EQ,
            trading_symbol=symbol,
        )
        .filter(Q(organization=org) | Q(organization__isnull=True))
        .first()
    )
    if not instrument:
        raise ValueError("This NSE equity is not available in the workspace catalog.")

    entry = Decimal(str(entry_row["entry"])).quantize(Decimal(".0001"))
    stop = Decimal(str(entry_row["stop"])).quantize(Decimal(".0001"))
    target = Decimal(str(entry_row["target"])).quantize(Decimal(".0001"))
    if instrument.tick_size:
        entry = (entry // instrument.tick_size) * instrument.tick_size
    if not 0 < stop < entry < target:
        raise ValueError("The Hybrid signal levels are invalid at the instrument tick size.")

    quantity = int(entry_row["shares"])
    if not 1 <= quantity <= 10000:
        raise ValueError("Hybrid share quantity outside allowed bounds.")

    observed_raw = entry_row.get("observed_at")
    if not isinstance(observed_raw, str):
        raise ValueError("Hybrid draft requires an observation timestamp.")
    observed = dt.datetime.fromisoformat(observed_raw)
    if (observed.utcoffset() is None or clock.utcoffset() is None or observed > clock
            or observed.astimezone(paper.IST).date() != day):
        raise ValueError("Invalid Hybrid observation time.")
    session_close = clock.replace(hour=15, minute=15, second=0, microsecond=0)
    end = min(session_close, observed + dt.timedelta(seconds=90))
    if clock >= end:
        raise ValueError("This Hybrid signal expired. No draft created.")

    # A retry can reuse the same live terms, never extend the original window.
    existing = Recommendation.objects.select_for_update().filter(
        recommendation_code=code, organization=org,
    ).first()
    if existing:
        if not existing.entry_end or clock >= existing.entry_end or existing.entry_end != end:
            raise ValueError("Hybrid retry has an expired or changed entry window.")
        terms = existing.legs.values_list(
            "instrument_id", "transaction_type", "product_type", "recommended_quantity",
            "entry_price_min", "entry_price_max", "stop_loss_price", "target_price",
        )
        if (list(terms) != [(instrument.pk, "BUY", "MIS", quantity, entry, entry, stop, target)]
                or existing.stop_loss_value != stop or existing.target_value != target):
            raise ValueError("Hybrid retry does not match the existing recommendation terms.")
        return existing, False

    rec = create_recommendation(
        created_by=analyst,
        organization=org,
        validated_data=dict(
            recommendation_code=code,
            title=f"V55 Hybrid / {symbol}",
            description=(
                f"Hybrid ({entry_row.get('arm', 'fallback')}) scanner-derived draft. "
                "Entry only; stop and target are references, not submitted exits."
            ),
            exchange=instrument.exchange,
            underlying_symbol=symbol,
            category=Recommendation.Category.EQUITY,
            strategy_type=Recommendation.StrategyType.BULLISH,
            validity=Recommendation.Validity.INTRADAY,
            status=Recommendation.Status.DRAFT,
            entry_start=clock,
            entry_end=end,
            stop_loss_value=stop,
            target_value=target,
            estimated_capital=entry * quantity,
        ),
        legs_data=[
            dict(
                instrument=instrument,
                transaction_type="BUY",
                product_type="MIS",
                recommended_quantity=quantity,
                entry_price_min=entry,
                entry_price_max=entry,
                stop_loss_price=stop,
                target_price=target,
            )
        ],
    )
    if (
        auto_publish_allowed(org, "hybrid")
        and getattr(settings, "HYBRID_KITE_PIPELINE_ENABLED", False)
        and rec.status == Recommendation.Status.DRAFT
        and clock < rec.entry_end
    ):
        rec = transition_recommendation_status(
            recommendation=rec,
            target_status=Recommendation.Status.PUBLISHED,
            actor=analyst,
            reason="Authorized V55 Hybrid automatic publication",
        )
    return rec, True
