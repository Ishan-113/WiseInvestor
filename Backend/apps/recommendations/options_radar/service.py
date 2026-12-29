"""Persist candidate decisions with idempotency; never contacts a broker."""
from datetime import timedelta
import hashlib
import json
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import ValidationError
from apps.organizations.models import OrganizationMembership
from ..strategy_models import StrategyDefinition, StrategyScan
from .engine import analyze, stamp, VERSION, CODE, IST, SCAN_START, ENTRY_END


@transaction.atomic
def record_scan(strategy, snapshot, *, source, now=None):
    now = now or timezone.now()
    strategy = StrategyDefinition.objects.select_for_update().get(pk=strategy.pk)
    if strategy.code != CODE or strategy.version != VERSION or not strategy.enabled:
        raise ValidationError("Options Radar is disabled or version does not match.")
    symbol = str(snapshot.get("symbol", "")).upper()
    if symbol not in strategy.symbols:
        raise ValidationError("Symbol is not approved for this strategy.")
    observed = stamp(snapshot["observed_at"])
    existing = StrategyScan.objects.filter(strategy=strategy, symbol=symbol, observed_at=observed).first()
    if existing:
        return existing
    result = analyze(snapshot, now)
    result["input_sha256"] = hashlib.sha256(json.dumps(snapshot,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()
    previous = StrategyScan.objects.filter(strategy=strategy, symbol=symbol, observed_at__lt=observed, version=VERSION).order_by("-observed_at").first()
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
    scan.status="published"
    scan.published_at=now
    scan.published_by=user
    scan.save(update_fields=["status","published_at","published_by"])
    return scan
