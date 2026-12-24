"""Turn current scanner evidence into an analyst draft, never an order."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Q

from apps.instruments.models import Instrument
from ..models import PaperCall, Recommendation
from ..services import create_recommendation
from . import paper

PREFIX = "V55-SIGNAL-"


def candidate(org, symbol, clock):
    from .portal import journal, review_queue, snapshot

    folder = journal(org)
    day = clock.date()
    return next((row for row in review_queue(snapshot(folder, day), clock,
                 (folder / f"{day}.lock").exists())
                 if row["ticker"] == symbol and row["previewable"]), None)


def code_for(call):
    return f"{PREFIX}{call.pk}"


def open_recommendations(calls, clock):
    pairs = Q(pk__in=[])
    for call in calls:
        pairs |= Q(recommendation_code=code_for(call), organization_id=call.organization_id)
    return Recommendation.objects.filter(
        pairs, recommendation_type=Recommendation.RecommendationType.LIVE,
        visibility=Recommendation.Visibility.FREE, entry_start__lte=clock, entry_end__gt=clock,
        status__in=[Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE],
    )


@transaction.atomic
def prepare_draft(org, analyst, symbol, quantity, clock):
    call = PaperCall.objects.select_for_update().filter(
        organization=org, symbol=symbol, day=clock.date()).first()
    signal = candidate(org, symbol, clock) if call else None
    if not signal:
        raise ValueError("A fresh, pending V55 signal is required.")
    if type(quantity) is not int or not 1 <= quantity <= min(signal["shares"], 10000):
        raise ValueError("Enter a share quantity within the scanner limit.")
    code = code_for(call)
    existing = Recommendation.objects.filter(recommendation_code=code, organization=org).first()
    if existing:
        if existing.created_by_id != analyst.pk:
            raise ValueError("The assigned analyst already prepared this signal.")
        return existing, False
    instrument = Instrument.objects.select_related("exchange").filter(
        exchange__exchange_code="NSE", exchange__is_active=True, is_active=True,
        instrument_type=Instrument.InstrumentType.EQ, trading_symbol=symbol,
    ).filter(Q(organization=org) | Q(organization__isnull=True)).first()
    if not instrument:
        raise ValueError("This NSE equity is not available in the workspace catalog.")
    entry, stop, target = [Decimal(str(signal[k])).quantize(Decimal(".0001"))
                           for k in ("entry", "stop", "target")]
    entry = (entry // instrument.tick_size) * instrument.tick_size
    if not 0 < stop < entry < target:
        raise ValueError("The signal levels are invalid at the instrument tick size.")
    close = clock.replace(hour=9, minute=40, second=0, microsecond=0)
    observed = paper.dt.datetime.fromisoformat(signal["evidence"]["signal_at"])
    end = min(close, observed + paper.dt.timedelta(seconds=90))
    if clock >= end:
        raise ValueError("This signal expired. No draft created.")
    rec = create_recommendation(
        created_by=analyst, organization=org,
        validated_data=dict(recommendation_code=code, title=f"V55 Long / {symbol}",
            description="Scanner-derived draft. Entry only; stop and target are references, not submitted exits.",
            exchange=instrument.exchange, underlying_symbol=symbol, category=Recommendation.Category.EQUITY,
            strategy_type=Recommendation.StrategyType.BULLISH, validity=Recommendation.Validity.INTRADAY,
            status=Recommendation.Status.DRAFT, entry_start=clock, entry_end=end,
            stop_loss_value=stop, target_value=target, estimated_capital=entry * quantity),
        legs_data=[dict(instrument=instrument, transaction_type="BUY", product_type="MIS",
            recommended_quantity=quantity, entry_price_min=entry, entry_price_max=entry,
            stop_loss_price=stop, target_price=target)],
    )
    return rec, True


def review_is_current(rec, user, clock):
    from apps.organizations.models import OrganizationMembership

    if not rec or not rec.organization_id or not rec.entry_start or not rec.entry_end:
        return False
    if (rec.status not in (Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE)
            or rec.recommendation_type != Recommendation.RecommendationType.LIVE
            or not rec.entry_start <= clock < rec.entry_end
            or not OrganizationMembership.objects.filter(
                organization_id=rec.organization_id, organization__is_active=True,
                user=user, is_active=True).exists()):
        return False
    from ..preferences import v55_selected
    if not v55_selected(user, rec.organization_id):
        return False
    call = PaperCall.objects.filter(organization_id=rec.organization_id, day=clock.date(),
                                    symbol=rec.underlying_symbol).first()
    return bool(call and code_for(call) == rec.recommendation_code
                and candidate(rec.organization, call.symbol, clock))
