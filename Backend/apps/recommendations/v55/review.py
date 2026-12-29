"""Turn current scanner evidence into an analyst draft, never an order."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Q

from apps.instruments.models import Instrument
from apps.organizations.risk_controls import blocked_scopes
from django.conf import settings
from ..models import PaperCall, Recommendation
from ..services import create_recommendation, transition_recommendation_status
from . import paper

PREFIX = "V55-SIGNAL-"


def auto_publish_allowed(org, strategy: str = "v55") -> bool:
    """Return True only when `org` is explicitly authorized for automated publication."""
    if not org or not getattr(org, "is_active", False):
        return False
    if blocked_scopes(None, (org.pk,), v55=True):
        return False
    setting_name = "HYBRID_AUTO_PUBLISH_ORGANIZATIONS" if strategy == "hybrid" else "V55_AUTO_REVIEW_ORGANIZATIONS"
    allowed = getattr(settings, setting_name, ()) or ()
    tokens = {str(item).strip().lower() for item in allowed if str(item).strip()}
    return str(org.pk) in tokens or str(getattr(org, "slug", "")).lower() in tokens


def auto_publication_status(org, strategy: str = "v55") -> str:
    """Report explicit automatic publication state: active, blocked, or manual."""
    if blocked_scopes(None, (org.pk,), v55=True):
        return "blocked"
    if strategy == "hybrid" and not getattr(settings, "HYBRID_KITE_PIPELINE_ENABLED", False):
        return "blocked"
    return "active" if auto_publish_allowed(org, strategy) else "manual"


def candidate(org, symbol, clock, state=None, running=None):
    from .portal import journal, review_queue, snapshot

    folder = journal(org)
    day = clock.date()
    if state is None:
        state = snapshot(folder, day)
    if running is None:
        running = (folder / f"{day}.lock").exists()
    return next((row for row in review_queue(state, clock,
                 running)
                 if row["ticker"] == symbol and row["previewable"]), None)


def code_for(call):
    return f"{PREFIX}{call.pk}"


def _paper_call_matches_signal(call, signal):
    from .portal import signal_prices

    try:
        prices = signal_prices(signal)
    except (ArithmeticError, TypeError, ValueError):
        return False
    return all(getattr(call, key) == value for key, value in prices.items())


def _recommendation_matches_signal(rec, signal, clock):
    legs = list(rec.legs.select_related("instrument__exchange").all())
    if len(legs) != 1:
        return False
    leg = legs[0]
    try:
        entry = Decimal(str(signal["entry"])).quantize(Decimal(".0001"))
        stop = Decimal(str(signal["stop"])).quantize(Decimal(".0001"))
        target = Decimal(str(signal["target"])).quantize(Decimal(".0001"))
        tick_size = leg.instrument.tick_size
        if not tick_size:
            return False
        entry = (entry // tick_size) * tick_size
        signal_at = paper.dt.datetime.fromisoformat(signal["evidence"]["signal_at"])
    except (ArithmeticError, KeyError, TypeError, ValueError):
        return False
    expiry = min(
        clock.replace(hour=9, minute=40, second=0, microsecond=0),
        signal_at + paper.dt.timedelta(seconds=90),
    )
    return (
        rec.entry_end == expiry
        and rec.stop_loss_value == stop
        and rec.target_value == target
        and leg.entry_price_min == entry
        and leg.entry_price_max == entry
        and leg.stop_loss_price == stop
        and leg.target_price == target
        and leg.recommended_quantity <= signal["shares"]
        and leg.transaction_type == "BUY"
        and leg.product_type == "MIS"
        and leg.instrument.trading_symbol == rec.underlying_symbol
        and leg.instrument.exchange.exchange_code == "NSE"
    )


def open_recommendations(calls, clock, user):
    pairs = Q(pk__in=[])
    for call in calls:
        pairs |= Q(recommendation_code=code_for(call), organization_id=call.organization_id)
    recommendations = Recommendation.objects.filter(
        pairs, recommendation_type=Recommendation.RecommendationType.LIVE,
        visibility=Recommendation.Visibility.FREE, entry_start__lte=clock, entry_end__gt=clock,
        status__in=[Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE],
    )
    return [rec for rec in recommendations if review_is_current(rec, user, clock)]


@transaction.atomic
def prepare_draft(org, analyst, symbol, quantity, clock, *, state=None, running=None):
    call = PaperCall.objects.select_for_update().filter(
        organization=org, symbol=symbol, day=clock.date()).first()
    signal = candidate(org, symbol, clock, state=state, running=running) if call else None
    if not signal:
        raise ValueError("A fresh, pending V55 signal is required.")
    if not _paper_call_matches_signal(call, signal):
        raise ValueError("The V55 paper call no longer matches its scanner observation.")
    if type(quantity) is not int or not 1 <= quantity <= min(signal["shares"], 10000):
        raise ValueError("Enter a share quantity within the scanner limit.")
    code = code_for(call)
    existing = Recommendation.objects.filter(recommendation_code=code, organization=org).first()
    if existing:
        if existing.created_by_id != analyst.pk:
            raise ValueError("The assigned analyst already prepared this signal.")
        if not _recommendation_matches_signal(existing, signal, clock):
            raise ValueError("The scanner observation changed after this draft was created.")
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
    if auto_publish_allowed(org, "v55") and rec.status == Recommendation.Status.DRAFT and clock < rec.entry_end:
        rec = transition_recommendation_status(
            recommendation=rec,
            target_status=Recommendation.Status.PUBLISHED,
            actor=analyst,
            reason="Authorized V55 Long automatic publication",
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
    signal = candidate(rec.organization, call.symbol, clock) if call else None
    return bool(
        call and code_for(call) == rec.recommendation_code and signal
        and _paper_call_matches_signal(call, signal)
        and _recommendation_matches_signal(rec, signal, clock)
    )
