"""Turn verified independent Hybrid observations into analyst Recommendation drafts."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from hashlib import sha256

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q

from apps.instruments.models import Instrument
from apps.organizations.risk_controls import blocked_scopes
from apps.subscriptions.services import user_has_entitlement
from apps.subscriptions.strategy_access import restricted_strategy_memberships
from ..models import Recommendation, RecommendationHistory
from ..services import create_recommendation, transition_recommendation_status
from ..strategy_models import StrategyAssignment
from ..v55 import paper
from ..v55.review import auto_publish_allowed

HYBRID_PREFIX = "V55-HYBRID-"
EVIDENCE_REASON = "Verified V55 Hybrid scanner observation"


def hybrid_code_for(day: dt.date | str, symbol: str, organization_id=None) -> str:
    stamp = day.isoformat() if isinstance(day, dt.date) else str(day)
    key = symbol if organization_id is None else sha256(f"{organization_id}:{symbol}".encode()).hexdigest()[:18]
    return f"{HYBRID_PREFIX}{stamp}-{key}"


def assigned_organizations(user):
    restricted = restricted_strategy_memberships(user).values("organization_id")
    return StrategyAssignment.objects.filter(
        membership__user=user, membership__is_active=True,
        membership__organization__is_active=True, enabled=True,
        strategy__enabled=True, strategy__code="v55-hybrid",
        strategy__organization_id=F("membership__organization_id"),
    ).exclude(membership__organization_id__in=restricted).filter(
        Q(membership__strategypreference__isnull=True)
        | (Q(membership__strategypreference__completed=True)
           & (Q(membership__strategypreference__codes__0="v55-hybrid")
              | Q(membership__strategypreference__codes__1="v55-hybrid")))
    ).values("membership__organization_id")


def scanner_terms(rec):
    legs = list(rec.legs.select_related("instrument__exchange")[:2])
    if len(legs) != 1:
        return None
    leg = legs[0]
    instrument = leg.instrument
    entry, stop, target = leg.entry_price_min, leg.stop_loss_price, leg.target_price
    if not (
        rec.category == Recommendation.Category.EQUITY
        and rec.validity == Recommendation.Validity.INTRADAY
        and rec.recommendation_type == Recommendation.RecommendationType.LIVE
        and rec.entry_start and rec.entry_end and rec.entry_start < rec.entry_end
        and rec.entry_end - rec.entry_start <= dt.timedelta(seconds=90)
        and leg.transaction_type == "BUY" and leg.product_type == "MIS"
        and leg.quantity_type == "UNITS" and 1 <= leg.recommended_quantity <= 10000
        and instrument.is_active and instrument.exchange.is_active
        and instrument.instrument_type == Instrument.InstrumentType.EQ
        and instrument.exchange.exchange_code == "NSE"
        and instrument.exchange_id == rec.exchange_id
        and instrument.organization_id in (None, rec.organization_id)
        and instrument.trading_symbol == rec.underlying_symbol
        and all(value is not None and value.is_finite() for value in (entry, stop, target))
        and 0 < stop < entry < target and entry == leg.entry_price_max
        and stop == rec.stop_loss_value and target == rec.target_value
        and instrument.tick_size and instrument.tick_size > 0 and entry % instrument.tick_size == 0
    ):
        return None
    return dict(
        code=rec.recommendation_code, org=rec.organization_id, source=rec.created_by_id,
        start=rec.entry_start.astimezone(dt.timezone.utc).isoformat(),
        end=rec.entry_end.astimezone(dt.timezone.utc).isoformat(),
        leg=leg.pk, instrument=instrument.pk, quantity=leg.recommended_quantity,
        entry=f"{entry:.4f}", stop=f"{stop:.4f}", target=f"{target:.4f}",
    )


def publication_is_current(rec, clock):
    terms = scanner_terms(rec)
    return bool(
        rec.organization_id and rec.organization.is_active and terms
        and rec.entry_start <= clock < rec.entry_end
        and not blocked_scopes(None, (rec.organization_id,), v55=True)
        and rec.history.filter(version_number=1, change_reason=EVIDENCE_REASON, updated_data=terms).exists()
    )


def review_is_current(recommendation: Recommendation, user, clock: dt.datetime) -> bool:
    """Confirm an authorized Hybrid recommendation is fresh, open, and actionable."""
    if not (getattr(settings, "HYBRID_TRADE_REVIEW_ENABLED", False)
            and getattr(settings, "HYBRID_KITE_PIPELINE_ENABLED", False)):
        return False
    return bool(
        user.is_active and user.is_verified
        and recommendation.status in {Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE}
        and recommendation.published_at and recommendation.published_at <= clock
        and recommendation.recommendation_code.upper().startswith(HYBRID_PREFIX)
        and publication_is_current(recommendation, clock)
        and not blocked_scopes(user.pk, (recommendation.organization_id,), v55=True)
        and assigned_organizations(user).filter(membership__organization_id=recommendation.organization_id).exists()
        and user_has_entitlement(
            user, required_plan_code=(recommendation.required_plan_code
                                      if recommendation.visibility == Recommendation.Visibility.PLAN else None),
            organization_id=recommendation.organization_id,
        )
    )


@transaction.atomic
def prepare_hybrid_draft(org, analyst, entry_row: dict, clock: dt.datetime):
    """Create one idempotent DRAFT Recommendation for an independent Hybrid observation."""
    from ..v55.portal import _analyst_kite_membership
    if not _analyst_kite_membership(analyst, org):
        raise ValueError("An authorized workspace analyst is required for a Hybrid draft.")
    if not isinstance(entry_row, dict) or entry_row.get("arm") == "baseline":
        raise ValueError("Inherited V55 Long observations use the V55 Long draft workflow.")
    symbol = entry_row.get("ticker", "")
    if not symbol:
        raise ValueError("Missing symbol for Hybrid draft.")
    day = dt.date.fromisoformat(str(entry_row["date"]))
    if day != clock.date():
        raise ValueError("Hybrid draft requires a current-session observation.")

    code = hybrid_code_for(day, symbol, org.pk)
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

    quantity = entry_row["shares"]
    if type(quantity) is not int or not 1 <= quantity <= 10000:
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
    # Serialize retries for this tenant even before the recommendation exists.
    type(org).objects.select_for_update().get(pk=org.pk)
    existing = Recommendation.objects.select_for_update().filter(
        recommendation_code__in=(code, hybrid_code_for(day, symbol)), organization=org,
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
        scanner_hybrid=True,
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
                quantity_type="UNITS",
                recommended_quantity=quantity,
                entry_price_min=entry,
                entry_price_max=entry,
                stop_loss_price=stop,
                target_price=target,
            )
        ],
    )
    terms = scanner_terms(rec)
    if terms is not None:
        RecommendationHistory.objects.create(
            recommendation=rec, version_number=1, change_reason=EVIDENCE_REASON,
            previous_data={}, updated_data=terms, changed_by=analyst,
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
