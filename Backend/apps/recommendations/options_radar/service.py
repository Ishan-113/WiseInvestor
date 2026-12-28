"""Persist candidate decisions with idempotency; never contacts a broker."""
from datetime import timedelta
import hashlib
import json
from django.db import transaction
from django.conf import settings
from django.utils import timezone
from django.core.exceptions import ValidationError
from apps.organizations.models import OrganizationMembership
from ..strategy_models import StrategyDefinition, StrategyScan
from .engine import analyze, stamp, VERSION, CODE, IST, SCAN_START, ENTRY_END


LIVE_SOURCE = "kite-radar-live"


def provider_approved(org):
    return org.slug in getattr(settings, "RADAR_APPROVED_LIVE_ORGANIZATIONS", ())


def record_scan(strategy, snapshot, *, source, now=None):
    if source == LIVE_SOURCE:
        raise ValidationError("Reserved live source; use the scoped live scanner.")
    return _record_scan(strategy, snapshot, source=source, now=now, verified_live=False)


def record_live_scan(strategy, snapshot, *, now=None):
    return _record_scan(strategy, snapshot, source=LIVE_SOURCE, now=now, verified_live=True)


@transaction.atomic
def _record_scan(strategy, snapshot, *, source, now, verified_live):
    now = now or timezone.now()
    strategy = StrategyDefinition.objects.select_for_update().get(pk=strategy.pk)
    if strategy.code != CODE or strategy.version != VERSION or not strategy.enabled:
        raise ValidationError("Options Radar is disabled or version does not match.")
    if verified_live and not provider_approved(strategy.organization):
        raise ValidationError("Live provider publication is not authorized.")
    symbol = str(snapshot.get("symbol", "")).upper()
    if symbol not in strategy.symbols:
        raise ValidationError("Symbol is not approved for this strategy.")
    observed = stamp(snapshot["observed_at"])
    existing = StrategyScan.objects.filter(strategy=strategy, symbol=symbol, observed_at=observed).first()
    if existing:
        if existing.source != source or existing.result.get("verified_live") is not verified_live:
            raise ValidationError("Observation already recorded with different provenance.")
        return existing
    result = analyze(snapshot, now)
    result["input_sha256"] = hashlib.sha256(json.dumps(snapshot,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()
    result["verified_live"] = verified_live
    previous = StrategyScan.objects.filter(strategy=strategy, symbol=symbol, observed_at__lt=observed, version=VERSION, source=source, result__verified_live=verified_live).order_by("-observed_at").first()
    # Two distinct, consecutive matching fresh scans. No duplicate or stale confirmation.
    confirmed = bool(result.get("eligible") and previous and
        120 <= (observed-previous.observed_at).total_seconds() <= 360 and previous.result.get("eligible") and
        previous.result.get("view")==result["view"] and
        previous.result.get("best",{}).get("key")==result["best"]["key"] and
        previous.result.get("expiry")==result["expiry"])
    result["confirmed"] = confirmed
    if result.get("eligible") and not confirmed:
        result["reason"]="Waiting for a second matching scan"
    return StrategyScan.objects.create(strategy=strategy,version=VERSION,symbol=symbol,
        observed_at=observed,expires_at=observed+timedelta(seconds=90),source=source,
        result=result,status="candidate" if confirmed else "rejected")


@transaction.atomic
def publish_scan(scan, user, now=None):
    now=now or timezone.now()
    scan=StrategyScan.objects.select_for_update().select_related("strategy").get(pk=scan.pk)
    member=OrganizationMembership.objects.filter(organization=scan.strategy.organization,user=user,
        is_active=True,organization__is_active=True,role__role_name__in=["ORG_ADMIN","RESEARCH_ANALYST"]).exists()
    if not (user.is_active and user.is_verified and member):
        raise ValidationError("Only an authorized organization analyst or administrator may publish.")
    clock=now.astimezone(IST)
    if clock.weekday()>=5 or not SCAN_START<=clock.time()<ENTRY_END:
        raise ValidationError("Entry window is closed.")
    if not scan.strategy.enabled or scan.status!="candidate" or scan.expires_at<=now or not scan.result.get("confirmed"):
        raise ValidationError("Candidate is not fresh, confirmed and enabled.")
    if scan.strategy.code == CODE and (scan.source != LIVE_SOURCE or scan.version != VERSION
            or scan.strategy.version != VERSION or scan.result.get("verified_live") is not True
            or not provider_approved(scan.strategy.organization)):
        raise ValidationError("Live provider publication is not authorized.")
    if scan.strategy.code == "v55-hybrid":
        from ..hybrid_v55.publication import current_candidate
        from apps.organizations.risk_controls import blocked_scopes
        if blocked_scopes(user.pk,(scan.strategy.organization_id,),v55=True) or not current_candidate(scan,now):
            raise ValidationError("Hybrid candidate is not a current verified market observation.")
    scan.status="published"
    scan.published_at=now
    scan.published_by=user
    scan.save(update_fields=["status","published_at","published_by"])
    if scan.strategy.code=="v55-hybrid":
        from ..hybrid_v55.publication import review_enabled
        if review_enabled(scan.strategy.organization):
            from ..hybrid_v55.order_review import prepare_review
            from common.exceptions import ValidationError as APIValidationError
            try:
                # Failure to prepare an optional order review leaves a valid
                # signal read-only. Savepoint avoids partially created orders.
                with transaction.atomic():
                    prepare_review(scan,user,now)
            except (ValidationError,APIValidationError):
                pass
    return scan
