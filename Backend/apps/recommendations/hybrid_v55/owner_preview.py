"""Default-off, allowlisted owner-test preview reader for genuine V55 Hybrid live signals.

Reads only from the isolated Hybrid paper journal without creating Recommendation
records, publishing to external investors, or enabling order execution.
"""
from __future__ import annotations

import datetime as dt
import math

from django.conf import settings

from ..v55 import paper


def is_owner_preview_allowed(user, org) -> bool:
    if not (settings.DEBUG and getattr(settings, "HYBRID_OWNER_PREVIEW_ENABLED", False)):
        return False
    if not (user and getattr(user, "is_authenticated", False)
            and getattr(user, "is_active", False) and getattr(user, "is_verified", False)
            and org and getattr(org, "is_active", False)):
        return False
    allowlist = {str(x).strip().lower() for x in getattr(settings, "HYBRID_OWNER_PREVIEW_ALLOWLIST", []) if str(x).strip()}
    email = (getattr(user, "email", "") or "").strip().lower()
    if f"{org.pk}:{email}" not in allowlist and f"{org.pk}:{user.pk}" not in allowlist:
        return False
    from apps.organizations.models import OrganizationMembership
    from ..strategy_models import StrategyAssignment, StrategyPreference
    from apps.subscriptions.strategy_access import restricted_strategy_memberships

    membership = OrganizationMembership.objects.filter(
        organization=org,
        user=user,
        is_active=True,
    ).first()
    if not membership or restricted_strategy_memberships(user).filter(organization=org).exists():
        return False
    preference = StrategyPreference.objects.filter(membership=membership).first()
    if preference is not None and not (preference.completed and isinstance(preference.codes, list)
                                       and "v55-hybrid" in preference.codes[:2]):
        return False
    return StrategyAssignment.objects.filter(
        membership=membership, strategy__organization=org, strategy__enabled=True,
        strategy__code="v55-hybrid", enabled=True,
    ).exists()


def _finite_number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def get_owner_preview_signals(user, org, day: dt.date, clock: dt.datetime, *, version: str = "1.0") -> list[dict]:
    """Return timely, non-baseline, read-only owner-preview Hybrid signals."""
    if not is_owner_preview_allowed(user, org):
        return []
    from . import forward

    if not isinstance(clock, dt.datetime) or clock.utcoffset() is None:
        return []
    clock_ist = clock.astimezone(paper.IST)
    if clock_ist.date() != day:
        return []
    state = forward.read_state(org.pk, day)
    if (state.get("day") != day.isoformat() or state.get("organization") != org.pk
            or state.get("status") not in ("running", "complete")):
        return []

    session_start = dt.datetime.combine(day, dt.time(9, 15), paper.IST)
    session_close = dt.datetime.combine(day, dt.time(15, 15), paper.IST)
    errors = state.get("publication_errors", [])
    if not isinstance(errors, list):
        return []
    parity_failed = {item.get("ticker") for item in errors
                     if isinstance(item, dict) and isinstance(item.get("ticker"), str)
                     and item.get("reason") == "Official candle parity not verified"}
    out, seen = [], set()
    for entry in state.get("entries") or []:
        if not isinstance(entry, dict) or entry.get("arm") not in ("confluence", "pivot recovery", "new compression"):
            continue
        if entry.get("kind") != "theoretical paper entry" or entry.get("date") != day.isoformat():
            continue
        ticker, minute = entry.get("ticker"), entry.get("minute")
        values = [entry.get(k) for k in ("entry", "stop", "target")]
        shares = entry.get("shares")
        if (not isinstance(ticker, str) or not 1 <= len(ticker) <= 50 or ticker in seen or ticker in parity_failed
                or type(minute) is not int or not 25 <= minute < 360
                or not all(_finite_number(v) for v in values)
                or not 0 < values[1] < values[0] < values[2]
                or type(shares) is not int or not 1 <= shares <= 10000):
            continue
        obs_raw = entry.get("observed_at")
        if not isinstance(obs_raw, str):
            continue
        try:
            observed = dt.datetime.fromisoformat(obs_raw)
        except ValueError:
            continue
        if observed.utcoffset() is None or observed.astimezone(paper.IST).date() != day or observed > clock_ist:
            continue
        closed = session_start + dt.timedelta(minutes=minute + 1)
        if not closed <= observed < closed + dt.timedelta(seconds=90):
            continue
        expires_at = min(session_close, closed + dt.timedelta(seconds=90), observed + dt.timedelta(seconds=90))
        if clock_ist >= expires_at:
            continue
        seen.add(ticker)
        out.append({
            "strategy": "v55-hybrid",
            "version": version,
            "symbol": ticker,
            "arm": entry.get("arm"),
            "entry": entry.get("entry"),
            "stop": entry.get("stop"),
            "target": entry.get("target"),
            "shares": entry.get("shares"),
            "observed_at": observed.isoformat(),
            "expires_at": expires_at.isoformat(),
            "execution_enabled": False,
            "is_private_preview": True,
            "incomplete_coverage": bool(state.get("incomplete_coverage", False)),
            "coverage_note": state.get("coverage_note") or "",
            "status_badge": "PRIVATE TEST PREVIEW (UNVERIFIED)",
            "reason": "Owner-only live preview; public publication and execution disabled.",
        })
    return out
