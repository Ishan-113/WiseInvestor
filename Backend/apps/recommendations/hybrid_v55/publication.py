"""Read-only market evidence validation and explicit analyst candidate preparation.

Never submits orders, sizes from broker funds or assigns an investor.
"""
from datetime import timedelta
from math import isfinite
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
import logging
from apps.organizations.risk_controls import blocked_scopes
from ..strategy_models import StrategyDefinition, StrategyScan
from ..v55 import paper
from . import forward
from .engine import VERSION

log = logging.getLogger(__name__)
CODE = "v55-hybrid"
SOURCE = "kite-hybrid-verified"
JOURNAL_SOURCE = "kite-hybrid-verified-prefix"
ARMS = ("confluence", "pivot recovery", "new compression")


def auto_publication_enabled(org):
    return bool(settings.DEBUG and org.is_active and
                org.slug in getattr(settings, "HYBRID_AUTO_PUBLISH_ORGANIZATIONS", ()))


def review_enabled(org):
    return bool(auto_publication_enabled(org) and
                org.slug in getattr(settings, "HYBRID_ASSISTED_REVIEW_ORGANIZATIONS", ()))

def market_plan(org, symbol, clock):
    state = forward.read_state(org.pk, clock.date())
    session = forward.active_local_kite_session()
    if (not settings.DEBUG or not session or session[2] != org.pk or
            state.get("status") != "running" or state.get("coverage_complete") is False or
            state.get("organization") != org.pk or state.get("day") != str(clock.date()) or
            state.get("market_source") != JOURNAL_SOURCE or
            any(state.get(k) for k in ("sample", "synthetic", "is_sample"))):
        raise ValidationError("No genuine current Hybrid market observation.")
    matches = [t for t in state["entries"] if isinstance(t, dict) and t.get("ticker") == symbol]
    if len(matches) != 1:
        raise ValidationError("A unique current Hybrid observation is required.")
    row = matches[0]
    try:
        if (row.get("kind") != "market-derived entry observation" or row.get("arm") not in ARMS
                or row.get("date") != str(clock.date())):
            raise ValueError("Unverified source")
        minute = row["minute"]
        if type(minute) is not int or not 25 <= minute <= 280 or type(state["last_completed"]) is not int or state["last_completed"] < minute:
            raise ValueError("Uncompleted minute")
        observed = paper.dt.datetime.fromisoformat(row["observed_at"])
        if observed.utcoffset() is None:
            raise ValueError("Naive timestamp")
        closed = clock.replace(hour=9, minute=15, second=0, microsecond=0) + timedelta(minutes=minute+1)
        expires = min(closed + timedelta(seconds=90), clock.replace(hour=13,minute=57,second=0,microsecond=0))
        if not closed <= observed <= clock < expires:
            raise ValueError("Expired observation")
        stop, entry, target = (row[k] for k in ("stop", "entry", "target"))
        if not all(type(v) in (int,float) and isfinite(v) for v in (stop,entry,target)) or not 0 < stop < entry < target:
            raise ValueError("Invalid plan")
        result = {"stop":stop, "entry":entry, "target":target,
            "arm":row["arm"], "confirmed":True, "market_source":JOURNAL_SOURCE,
            "sizing":"Historical model prices; investor quantity not calculated",
            "execution_available":False}
        # A scanner quantity is only a maximum; investor account cash and risk
        # are checked afresh by the existing signed sizing review.
        ceiling = row.get("shares")
        if type(ceiling) is int and 1 <= ceiling <= 10000:
            result["model_quantity_ceiling"] = ceiling
        return observed, expires, result
    except (KeyError, ValueError, TypeError, OverflowError) as exc:
        raise ValidationError("Hybrid market observation is stale or invalid.") from exc

@transaction.atomic
def prepare_candidate(org, analyst, symbol, clock):
    from ..v55.portal import _analyst_kite_membership
    if (not _analyst_kite_membership(analyst, org) or
            blocked_scopes(analyst.pk, (org.pk,), v55=True)):
        raise ValidationError("An active same-organization analyst and unpaused review are required.")
    strategy = StrategyDefinition.objects.select_for_update().filter(
        organization=org, code=CODE, version=VERSION, enabled=True).first()
    if not strategy or (strategy.symbols and symbol not in strategy.symbols):
        raise ValidationError("Hybrid investor publication and symbol approval must be configured by the organization.")
    observed, expires, result = market_plan(org, symbol, clock)
    scan, created = StrategyScan.objects.get_or_create(strategy=strategy, symbol=symbol, observed_at=observed,
        defaults={"version":VERSION, "source":SOURCE, "expires_at":expires, "result":result, "status":"candidate"})
    if not created and (scan.source != SOURCE or scan.version != VERSION or scan.result != result or scan.expires_at != expires):
        raise ValidationError("Existing observation differs; retained for review.")
    return scan

def current_candidate(scan, clock):
    if (scan.strategy.code != CODE or scan.strategy.version != VERSION or scan.version != VERSION or
            scan.source != SOURCE or not scan.strategy.enabled or
            (scan.strategy.symbols and scan.symbol not in scan.strategy.symbols)):
        return False
    try:
        observed, expires, plan = market_plan(scan.strategy.organization, scan.symbol, clock.astimezone(paper.IST))
        return scan.observed_at == observed and scan.expires_at == expires and scan.result == plan
    except ValidationError:
        return False


def auto_publish(org, analyst, clock):
    """Optional post-durable-write hook. No broker reads or order dispatch."""
    if not auto_publication_enabled(org):
        return []
    from ..options_radar.service import publish_scan
    clock = clock.astimezone(paper.IST)
    state = forward.read_state(org.pk, clock.date())
    if (state.get("status") != "running" or state.get("market_source") != JOURNAL_SOURCE
            or any(state.get(k) for k in ("sample", "synthetic", "is_sample"))):
        return []
    published = []
    for symbol in sorted({r["ticker"] for r in state.get("entries", []) if isinstance(r,dict)
                          and isinstance(r.get("ticker"),str) and r.get("kind")=="market-derived entry observation"}):
        try:
            with transaction.atomic():
                clock = paper.now()
                scan = prepare_candidate(org, analyst, symbol, clock)
                if scan.status == "candidate":
                    scan = publish_scan(scan, analyst, now=paper.now())
                    published.append(scan.pk)
        except ValidationError:
            log.warning("Hybrid publication withheld for %s (current plan or authorization rejected)",symbol)
            continue
        except Exception as exc:
            # Publication telemetry must not kill a genuine scanner; no raw
            # provider error bodies or account details in logs.
            log.warning("Hybrid publication failed: %s", type(exc).__name__)
    return published
