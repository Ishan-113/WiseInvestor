"""Live market-data observation only; never simulates fills or submits orders."""
import json
import os
import threading
from datetime import time, timedelta
from pathlib import Path

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone
from apps.marketdata.local_kite_quotes import active_local_kite_session
from apps.organizations.risk_controls import blocked_scopes
from ..strategy_models import StrategyDefinition
from ..v55.portal import _analyst_kite_membership, _kite_transition
from ..v55.scheduler import trading_day
from . import private_observer as reader
from .engine import CODE, VERSION, IST, analyze, stamp
from .service import record_live_scan, provider_approved

_guard_lock = threading.Lock()


def root():
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WiseInvestor" / "RadarLive"


def path(org_id, day):
    return root() / str(int(org_id)) / (str(day) + ".json")


def approved(org):
    # Confirm broker/provider authorization for customer-facing use separately.
    # This allowlist is intentionally empty unless the server owner configures it.
    return provider_approved(org)


def read_state(org_id, day):
    p = path(org_id, day)
    try:
        state = json.loads(p.read_text(encoding="utf8"))
        if state.get("organization") != org_id or state.get("day") != str(day):
            raise ValueError("Invalid journal identity")
        if state.get("status") == "running" and (not p.with_suffix(".lock").exists()
                or state.get("pid") != os.getpid()):
            state.update(status="blocked", reason="Previous scanner interrupted; journal retained")
        return state
    except FileNotFoundError:
        return {"status": "not_started", "scans": 0, "reason": "No live scan started today"}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"status": "blocked", "scans": 0, "reason": "Unreadable scanner journal"}


def save(p, state):
    from ..scanner_journal import write_json
    write_json(p, state, allow_nan=False)


def worker(org, user, p, pinned):
    state = read_state(org.pk, reader.now().date())
    day = reader.now().date()

    def guard():
        clock = reader.now()
        if p.with_suffix(".stop").exists():
            raise InterruptedError("Stopped by analyst")
        if clock.date() != day or clock.time() >= time(14, 30):
            raise InterruptedError("Entry scan window closed")
        if not settings.DEBUG or not _analyst_kite_membership(user, org):
            raise RuntimeError("Local verified analyst access required")
        if blocked_scopes(user.pk, (org.pk,)):
            raise RuntimeError("Trading pause active")
        if active_local_kite_session() != pinned:
            raise RuntimeError("Scoped Kite session changed")

    try:
        guard()
        data = reader.Data(scope=org.pk, day=day, emit=lambda *a, **k: None, guard=guard)
        data.init()
        event = threading.Event()
        last = None
        failures = 0
        while True:
            guard()
            clock = reader.now()
            if clock.time() < time(9, 45) or (last and clock-last < timedelta(seconds=180)):
                event.wait(1)
                continue
            try:
                snapshot, diagnostics = data.snapshot()
            except (RuntimeError, ValueError, OSError, reader.requests.RequestException):
                guard()  # revoked session / cutoff must not be retried
                failures += 1
                state.update(errors=state["errors"]+1, reason="Market-data read failed; retry pending")
                with _guard_lock:
                    save(p, state)
                if failures >= 3:
                    raise RuntimeError("Repeated market-data read failure")
                last = clock
                continue
            failures = 0
            guard()
            observed = stamp(snapshot["observed_at"])
            last = observed
            if diagnostics.get("partial_chain") or not 0 <= (reader.now()-observed).total_seconds() <= 90:
                state.update(reason="Incomplete or stale chain; no candidate recorded", errors=state["errors"]+1)
            else:
                decision = analyze(snapshot, observed)
                state["scans"] += 1
                state.update(last_observation=observed.isoformat(), reason=decision.get("reason", ""), view=decision.get("view"))
                with _guard_lock:
                    guard()
                    strategy = StrategyDefinition.objects.filter(organization=org, code=CODE, version=VERSION, enabled=True).first()
                    # Private observed quotes never become customer candidates without
                    # verified provider permission and an enabled strategy.
                    if strategy and approved(org):
                        row = record_live_scan(strategy, snapshot, now=timezone.now())
                        state["candidates"] += int(row.status == "candidate")
            with _guard_lock:
                guard()
                save(p, state)
    except InterruptedError as exc:
        state.update(status="stopped", reason=str(exc))
    except Exception:
        state.update(status="blocked", reason="Live market-data scan failed or session unavailable")
    finally:
        try:
            with _guard_lock:
                save(p, state)
                p.with_suffix(".lock").unlink(missing_ok=True)
        finally:
            close_old_connections()


def start(org, user):
    with _kite_transition:
        return _start(org, user)


def _start(org, user):
    clock = reader.now()
    if not settings.DEBUG or not _analyst_kite_membership(user, org):
        return "Local verified analyst access required."
    if not trading_day(clock.date(), automatic=True) or not time(6) <= clock.time() < time(14, 30):
        return "NSE closed or outside the live scan window."
    pinned = active_local_kite_session()
    if not pinned or pinned[2] != org.pk:
        return "Connect market data for this organization through Super Admin."
    if blocked_scopes(user.pk, (org.pk,)):
        return "Trading pause active."
    p = path(org.pk, clock.date())
    p.parent.mkdir(parents=True, exist_ok=True)
    with _guard_lock:
        lock = p.with_suffix(".lock")
        if lock.exists():
            return "Today's live scan journal is retained; no duplicate scanner started."
        state = read_state(org.pk, clock.date())
        if p.exists() and (state.get("day") != str(clock.date()) or state.get("status") not in ("blocked", "stopped")):
            return "Today's live scan journal is retained; restart unavailable."
        try:
            lock.touch(exist_ok=False)
        except FileExistsError:
            return "Today's live scan journal is retained; no duplicate scanner started."
        except OSError:
            return "Live scanner could not start."
        try:
            p.with_suffix(".stop").unlink(missing_ok=True)
            state.update(day=str(clock.date()), organization=org.pk, status="running", pid=os.getpid(),
                         reason="Connecting live Kite market data", scans=state.get("scans", 0),
                         errors=state.get("errors", 0), candidates=state.get("candidates", 0))
            save(p, state)
            threading.Thread(target=worker, args=(org, user, p, pinned), daemon=True, name="radar-live-scan").start()
        except (OSError, RuntimeError):
            lock.unlink(missing_ok=True)
            return "Live scanner could not start."
    return None


def stop(org, user):
    if not settings.DEBUG or not _analyst_kite_membership(user, org):
        return "Local verified analyst access required."
    p = path(org.pk, reader.now().date())
    with _guard_lock:
        if not p.with_suffix(".lock").exists():
            return "No running scanner."
        p.with_suffix(".stop").touch(exist_ok=True)
    return None
