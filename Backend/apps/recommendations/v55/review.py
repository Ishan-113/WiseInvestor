"""Turn current scanner evidence into an analyst draft, never an order."""
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from apps.instruments.models import Instrument
from ..models import PaperCall, Recommendation
from ..services import create_recommendation
from . import paper

AUTO_REASON = "Verified scanner automatic review v1"
PREFIX = "V55-SIGNAL-"
HYBRID_PREFIX = "HYBRID-SIGNAL-"


def guarded_code(code):
    return isinstance(code,str) and code.startswith((PREFIX,HYBRID_PREFIX))


def subscribed(user, org, code, *, version=None, symbol=None):
    """Live scanner plans need this tenant's current subscription and assignment."""
    from django.utils import timezone
    from apps.subscriptions.models import UserSubscription
    from ..strategy_models import StrategyAssignment, StrategyPreference

    if not (user.is_active and user.is_verified and org.is_active):
        return False
    assignments = StrategyAssignment.objects.filter(
        strategy__organization=org, strategy__code=code, strategy__enabled=True,
        membership__organization=org, membership__user=user, membership__is_active=True,
        membership__role__role_name__in=("USER", "ORG_MEMBER"),
        membership__signup_plan__in=("SILVER", "GOLD", "PLATINUM"), enabled=True)
    if code == "v55-long":
        version = "1"  # Long registry schema, independent of the model number.
    if version:
        assignments = assignments.filter(strategy__version=version)
    assignment = assignments.select_related("strategy").first()
    if not assignment or (symbol and assignment.strategy.symbols and symbol not in assignment.strategy.symbols):
        return False
    pref = StrategyPreference.objects.filter(membership_id=assignment.membership_id).first()
    if pref and (not pref.completed or code not in pref.codes[:2]):
        return False
    now = timezone.now()
    return UserSubscription.objects.filter(
        user=user, subscription_plan__organization=org, subscription_plan__is_active=True,
        subscription_plan__recommendation_access=True, status="ACTIVE",
        start_date__lte=now, end_date__gt=now).exists()


def equity_instrument(org, symbol):
    rows = Instrument.objects.select_related("exchange").filter(
        exchange__exchange_code="NSE", exchange__is_active=True, is_active=True,
        instrument_type="EQ", trading_symbol=symbol,
    ).filter(Q(exchange__organization=org) | Q(exchange__organization__isnull=True))
    candidates = list(rows.filter(organization=org)[:2]) or list(rows.filter(organization__isnull=True)[:2])
    if len(candidates) == 1 and candidates[0].tick_size > 0:
        return candidates[0]
    return None


def candidate(org, symbol, clock):
    from .portal import journal, review_queue, snapshot, incomplete_coverage, worker_active

    folder = journal(org)
    day = clock.date()
    state = snapshot(folder, day)
    if incomplete_coverage(state):
        return None
    return next((row for row in review_queue(state, clock,
                 worker_active(folder / f"{day}.lock"))
                 if row["ticker"] == symbol and row["previewable"]), None)


def code_for(call):
    return f"{PREFIX}{call.pk}"


def open_recommendations(calls, clock):
    pairs = Q(pk__in=[])
    for call in calls:
        pairs |= Q(recommendation_code=code_for(call), organization_id=call.organization_id)
    return Recommendation.objects.filter(
        pairs, recommendation_type=Recommendation.RecommendationType.LIVE,
        visibility__in=("FREE", "PREMIUM"), entry_start__lte=clock, entry_end__gt=clock,
        status__in=[Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE],
    )


@transaction.atomic
def prepare_draft(org, analyst, symbol, quantity, clock, *, automatic=False):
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
    instrument = equity_instrument(org, symbol)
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
        scanner_generated=True,
        created_by=analyst, organization=org,
        validated_data=dict(recommendation_code=code, title=f"V55 Long / {symbol}",
            description="Scanner-derived draft. Entry only; stop and target are references, not submitted exits.",
            exchange=instrument.exchange, underlying_symbol=symbol, category=Recommendation.Category.EQUITY,
            strategy_type=Recommendation.StrategyType.BULLISH, validity=Recommendation.Validity.INTRADAY,
            visibility="PREMIUM" if automatic else "FREE",
            status=Recommendation.Status.DRAFT, entry_start=clock, entry_end=end,
            stop_loss_value=stop, target_value=target, estimated_capital=entry * quantity),
        legs_data=[dict(instrument=instrument, transaction_type="BUY", product_type="MIS",
            **({"quantity_type":"UNITS"} if automatic else {}), recommended_quantity=quantity, entry_price_min=entry, entry_price_max=entry,
            stop_loss_price=stop, target_price=target)],
    )
    return rec, True


def auto_scoped_evidence(org,clock):
    from .portal import journal, snapshot, active_local_kite_session
    folder=journal(org)
    state=snapshot(folder,clock.date())
    session=active_local_kite_session()
    return bool(session and session[2]==org.pk and
                state.get("coverage_complete") is True and state.get("market_source")=="kite-v55-verified-scoped" and
                state.get("organization")==org.pk and state.get("day")==str(clock.date()))


def auto_review_enabled(org):
    return bool(settings.DEBUG and org.is_active and
                org.slug in getattr(settings, "V55_AUTO_REVIEW_ORGANIZATIONS", ()))


@transaction.atomic
def auto_review(org, analyst, call, clock):
    # Never promote an existing recommendation, manually edited or otherwise.
    from .portal import _analyst_kite_membership, signal_prices
    from apps.organizations.risk_controls import blocked_scopes
    from ..services import transition_recommendation_status
    if (not auto_review_enabled(org) or not auto_scoped_evidence(org,clock) or not _analyst_kite_membership(analyst,org)
            or blocked_scopes(analyst.pk,(org.pk,),v55=True)):
        return None
    call=PaperCall.objects.select_for_update().filter(pk=call.pk,organization=org,
        analyst=analyst,day=clock.date()).first()
    signal=candidate(org,call.symbol,clock) if call else None
    if not signal or any(getattr(call,k)!=v for k,v in signal_prices(signal).items()):
        return None
    rec,created=prepare_draft(org,analyst,call.symbol,min(signal["shares"],10000),clock,automatic=True)
    if not created:
        return None
    if not auto_scoped_evidence(org,paper.now()) or candidate(org,call.symbol,paper.now()) != signal or blocked_scopes(analyst.pk,(org.pk,),v55=True):
        raise ValueError("Scanner observation changed before publication.")
    return transition_recommendation_status(recommendation=rec,
        target_status=Recommendation.Status.PUBLISHED,actor=analyst,reason=AUTO_REASON)


def automatic_review(rec):
    return rec.recommendation_code.startswith(PREFIX) and rec.history.filter(
        change_reason=AUTO_REASON, version_number=2).exists()


def call_visible(call, user):
    # A switch-off cannot turn previously published subscriber evidence into a free paper call.
    controlled = auto_review_enabled(call.organization) or Recommendation.objects.filter(
        organization_id=call.organization_id, recommendation_code=code_for(call),
        history__change_reason=AUTO_REASON).exists()
    return not controlled or subscribed(user, call.organization, "v55-long", symbol=call.symbol)


def review_is_current(rec, user, clock, *, for_order=False):
    if rec and rec.recommendation_code.startswith(HYBRID_PREFIX):
        from ..hybrid_v55.order_review import review_is_current as hybrid_current
        return hybrid_current(rec,user,clock)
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
    signal = candidate(rec.organization,call.symbol,clock) if call else None
    if not (call and code_for(call) == rec.recommendation_code and signal):
        return False
    automatic = automatic_review(rec)
    if (automatic or for_order) and not subscribed(user, rec.organization, "v55-long", symbol=call.symbol):
        return False
    if automatic:
        from .portal import _analyst_kite_membership, signal_prices
        from apps.organizations.risk_controls import blocked_scopes
        if (not auto_review_enabled(rec.organization) or not auto_scoped_evidence(rec.organization,clock) or rec.version!=2
                or rec.visibility != "PREMIUM"
                or blocked_scopes(user.pk, (rec.organization_id,), v55=True)
                or call.analyst_id!=rec.created_by_id
                or not _analyst_kite_membership(rec.created_by,rec.organization)
                or blocked_scopes(rec.created_by_id,(rec.organization_id,),v55=True)
                or any(getattr(call,k)!=v for k,v in signal_prices(signal).items())):
            return False
        legs=list(rec.legs.select_related("instrument__exchange")[:2])
        if len(legs)!=1:
            return False
        leg=legs[0]
        entry,stop,target=[Decimal(str(signal[k])).quantize(Decimal(".0001")) for k in ("entry","stop","target")]
        if leg.instrument != equity_instrument(rec.organization, call.symbol) or rec.exchange_id != leg.instrument.exchange_id:
            return False
        entry=(entry//leg.instrument.tick_size)*leg.instrument.tick_size
        observed=paper.dt.datetime.fromisoformat(signal["evidence"]["signal_at"])
        end=min(clock.replace(hour=9,minute=40,second=0,microsecond=0),observed+paper.dt.timedelta(seconds=90))
        return bool(rec.entry_end==end and leg.instrument.organization_id in (None,rec.organization_id)
            and leg.instrument.exchange.organization_id in (None,rec.organization_id)
            and leg.instrument.trading_symbol==call.symbol and leg.instrument.instrument_type=="EQ"
            and leg.instrument.exchange.exchange_code=="NSE" and leg.instrument.is_active
            and leg.instrument.exchange.is_active and leg.transaction_type=="BUY"
            and leg.product_type=="MIS" and leg.quantity_type=="UNITS"
            and rec.validity=="INTRADAY" and rec.category=="EQUITY"
            and leg.recommended_quantity==min(signal["shares"],10000)
            and leg.entry_price_min==entry and leg.entry_price_max==entry
            and leg.stop_loss_price==stop and leg.target_price==target
            and rec.stop_loss_value==stop and rec.target_value==target)
    return True
