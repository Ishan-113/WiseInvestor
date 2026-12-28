"""Shared pacing for local, read-only Kite clients in one process."""
from contextlib import contextmanager
from threading import Lock
import time
import hashlib
from datetime import datetime
from zoneinfo import ZoneInfo

# Kite allows 1 quote/s, 3 historical/s and 10 other reads/s. Keep margin.
_INTERVALS = {"quote": 1.1, "historical": .36, "instruments": .36}
_LOCKS = {kind: Lock() for kind in _INTERVALS}
_LAST = {}


@contextmanager
def paced_read(kind, *, remaining=None, guard=None):
    """Serialize the request itself, not scanner sessions or unrelated kinds."""
    lock = _LOCKS[kind]
    if remaining is None:
        lock.acquire()
    elif not lock.acquire(timeout=max(0, remaining()-1)):
        raise TimeoutError("Quote retry budget exhausted")
    try:
        delay = max(0, _LAST.get(kind, float("-inf")) + _INTERVALS[kind] - time.monotonic())
        if remaining is not None and remaining() < delay + 1:
            raise TimeoutError("Quote retry budget exhausted")
        if delay:
            time.sleep(delay)
        if guard is not None:
            guard()
        if remaining is not None and remaining() < 1:
            raise TimeoutError("Quote retry budget exhausted")
        _LAST[kind] = time.monotonic()
        yield
    finally:
        lock.release()


_IST = ZoneInfo("Asia/Kolkata")
_status_lock = Lock()
_status = {}
_masters = {}
_master_lock = Lock()


def scope_id(org_id, auth):
    return hashlib.sha256(repr((org_id, tuple(auth))).encode()).digest()


def record_read(scope, kind, status, data=None):
    """Keep transport health and market timestamps distinct. No credentials or response bodies."""
    at = datetime.now(_IST)
    observed = []
    if kind == "quote" and isinstance(data, dict):
        for row in data.values():
            if not isinstance(row, dict):
                continue
            try:
                stamp = datetime.fromisoformat(row.get("timestamp") or row.get("last_trade_time"))
                stamp = stamp.astimezone(_IST) if stamp.tzinfo else stamp.replace(tzinfo=_IST)
                if stamp <= at:
                    observed.append(stamp)
            except (TypeError, ValueError, OverflowError):
                continue
    with _status_lock:
        if scope not in _status:
            _status.clear()
        info = _status.setdefault(scope, {})
        if status == 200:
            info["last_read"] = at.strftime("%d %b %H:%M:%S IST")
            if kind == "quote":
                info["latest"] = max(observed, default=None)
            if info.get("failed_kind") == kind:
                info.pop("failure", None)
                info.pop("failed_kind", None)
        else:
            info["failed_kind"] = kind
            reason = f"HTTP {status}" if type(status) is int else "Read failed"
            info["failure"] = f"{kind} · {reason} at {at:%H:%M:%S} IST"


def read_status(scope):
    with _status_lock:
        info = dict(_status.get(scope, {}))
    latest = info.pop("latest", None)
    if latest:
        age = int((datetime.now(_IST) - latest).total_seconds())
        if age >= 0:
            info["quote_age"] = f"{age:,} s"
    return info


def shared_master(scope, path, guard, load):
    """Reuse only within the same login, exchange and IST date. Callers still validate mappings."""
    if path not in ("instruments/NSE", "instruments/NFO"):
        return load()
    guard()
    with _master_lock:
        guard()
        key = scope, datetime.now(_IST).date(), path
        cached = _masters.get(key)
        if cached and 0 <= time.monotonic() - cached[0] < 300:
            return cached[1]
        text = load()
        guard()
        header, _, body = text.partition("\n")
        if body.strip() and {"instrument_token", "tradingsymbol"}.issubset(header.strip().split(",")):
            if len(_masters) >= 2 and key not in _masters:
                _masters.clear()
            _masters[key] = time.monotonic(), text
        return text
