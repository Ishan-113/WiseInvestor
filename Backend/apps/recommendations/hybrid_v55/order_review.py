"""Immutable evidence linkage for individually confirmed Hybrid entry review.

No broker operation here; all quantity and execution checks are delegated to
the existing account-based signed V55 review and assisted execution service.
"""
from decimal import Decimal, InvalidOperation
from django.core.exceptions import ValidationError
from django.db import transaction
from apps.organizations.risk_controls import blocked_scopes
from apps.subscriptions.services import user_has_entitlement
from ..models import Recommendation
from ..services import create_recommendation
from ..strategy_models import StrategyScan
from .publication import CODE, VERSION, SOURCE, current_candidate, review_enabled

PREFIX = "HYBRID-SIGNAL-"


def assigned(user, org):
    from ..v55.review import subscribed
    return subscribed(user, org, CODE, version=VERSION)


def _terms(scan, instrument):
    try:
        ceiling=scan.result["model_quantity_ceiling"]
        entry,stop,target=(Decimal(str(scan.result[k])).quantize(Decimal(".0001"))
                           for k in ("entry","stop","target"))
        if type(ceiling) is not int or not 1<=ceiling<=10000 or instrument.tick_size<=0:
            raise ValueError()
        entry=(entry//instrument.tick_size)*instrument.tick_size
        if not 0<stop<entry<target:
            raise ValueError()
        return entry,stop,target,ceiling
    except (KeyError,ArithmeticError,InvalidOperation,ValueError,TypeError):
        raise ValidationError("Hybrid levels or model quantity ceiling unavailable.")


def _instrument(scan):
    from ..v55.review import equity_instrument
    instrument = equity_instrument(scan.strategy.organization, scan.symbol)
    if not instrument:
        raise ValidationError("Unambiguous NSE equity instrument unavailable.")
    return instrument


@transaction.atomic
def prepare_review(scan, analyst, clock):
    from ..v55.portal import _analyst_kite_membership
    org=scan.strategy.organization
    if (not review_enabled(org) or not _analyst_kite_membership(analyst,org)
            or blocked_scopes(analyst.pk,(org.pk,),v55=True)
            or scan.status!="published" or scan.published_by_id!=analyst.pk
            or not current_candidate(scan,clock)):
        raise ValidationError("Hybrid assisted review unavailable.")
    inst=_instrument(scan)
    entry,stop,target,ceiling=_terms(scan,inst)
    code=f"{PREFIX}{scan.pk}"
    existing=Recommendation.objects.filter(recommendation_code=code).first()
    if existing:
        if not _matches(existing,scan,inst):
            raise ValidationError("Existing Hybrid order review differs.")
        return existing
    return create_recommendation(
        scanner_generated=True,
        organization=org,created_by=analyst,
        validated_data=dict(recommendation_code=code,title=f"V55 Hybrid / {scan.symbol}",
            description="Verified scanner-derived plan. Entry only; stop and target are references, not attached exit orders.",
            exchange=inst.exchange,underlying_symbol=scan.symbol,category=Recommendation.Category.EQUITY,
            strategy_type=Recommendation.StrategyType.BULLISH,validity=Recommendation.Validity.INTRADAY,
            status=Recommendation.Status.PUBLISHED,visibility=Recommendation.Visibility.PREMIUM,
            entry_start=scan.observed_at,entry_end=scan.expires_at,stop_loss_value=stop,target_value=target),
        legs_data=[dict(instrument=inst,transaction_type="BUY",product_type="MIS",quantity_type="UNITS",
                        recommended_quantity=ceiling,entry_price_min=entry,entry_price_max=entry,
                        stop_loss_price=stop,target_price=target)])


def _matches(rec, scan, inst):
    entry,stop,target,ceiling=_terms(scan,inst)
    legs=list(rec.legs.all()[:2])
    return bool(rec.recommendation_code==f"{PREFIX}{scan.pk}" and
        rec.organization_id==scan.strategy.organization_id and rec.underlying_symbol==scan.symbol and
        rec.created_by_id==scan.published_by_id and rec.exchange_id==inst.exchange_id and
        rec.version==1 and rec.status in ("PUBLISHED","ACTIVE") and
        rec.recommendation_type=="LIVE" and rec.validity=="INTRADAY" and rec.category=="EQUITY" and
        rec.visibility=="PREMIUM" and rec.entry_start==scan.observed_at and rec.entry_end==scan.expires_at and
        rec.stop_loss_value==stop and rec.target_value==target and len(legs)==1 and
        legs[0].instrument_id==inst.pk and legs[0].transaction_type=="BUY" and legs[0].product_type=="MIS" and
        legs[0].quantity_type=="UNITS" and legs[0].recommended_quantity==ceiling and
        legs[0].entry_price_min==entry and legs[0].entry_price_max==entry and
        legs[0].stop_loss_price==stop and legs[0].target_price==target)


def review_is_current(rec,user,clock):
    if not rec or not rec.organization_id or not rec.recommendation_code.startswith(PREFIX):
        return False
    suffix=rec.recommendation_code[len(PREFIX):]
    if not suffix.isascii() or not suffix.isdecimal() or len(suffix)>18:
        return False
    org=rec.organization
    if not (review_enabled(org) and assigned(user,org) and
            user_has_entitlement(user,organization_id=org.pk) and
            not blocked_scopes(user.pk,(org.pk,),v55=True)):
        return False
    scan=StrategyScan.objects.select_related("strategy__organization").filter(
        pk=int(suffix),strategy__organization=org,strategy__code=CODE,
        strategy__version=VERSION,strategy__enabled=True,version=VERSION,source=SOURCE,
        status="published",published_at__lte=clock,published_by__isnull=False,
        expires_at__gt=clock).first()
    from ..v55.portal import _analyst_kite_membership
    if (not scan or not _analyst_kite_membership(scan.published_by,org)
            or blocked_scopes(scan.published_by_id, (org.pk,), v55=True)
            or not current_candidate(scan,clock)):
        return False
    try:
        return _matches(rec,scan,_instrument(scan))
    except ValidationError:
        return False


def current_review(scan,user,clock):
    if not review_enabled(scan.strategy.organization):
        return None
    rec=Recommendation.objects.filter(recommendation_code=f"{PREFIX}{scan.pk}",
        organization=scan.strategy.organization).first()
    return rec if review_is_current(rec,user,clock) else None


def review_id(scan,user,clock):
    rec = current_review(scan,user,clock)
    return rec.pk if rec else None
