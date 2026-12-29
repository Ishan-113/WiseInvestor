"""Shared, read-only, single-flight Kite market-data hub for V55 Long and Hybrid.

Supports both in-process single-flight coalescing and cross-process immutable
snapshot reuse + rate-limit coordination via atomic files in `cache_dir`.
Strictly read-only: never creates recommendations, publishes signals, or submits orders.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def default_shared_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WiseInvestor" / "SharedMarketData"


def session_fingerprint(key: str, token: str) -> str:
    """One-way hash of Kite credentials for session-isolated cache keys."""
    return hashlib.sha256(f"{key}:{token}".encode("utf8")).hexdigest()[:16]


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, suffix=".tmp") as fp:
        tmp = Path(fp.name)
    try:
        tmp.write_text(json.dumps(payload, allow_nan=False), encoding="utf8")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


class SharedRateLimiter:
    """Thread-safe + cross-process Kite request pacer (1.1s quote, 0.36s instruments)."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._last: dict[tuple[str, str], float] = {}
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None

    def acquire(
        self,
        scope: str,
        kind: str,
        *,
        now_fn: Callable[[], dt.datetime],
        retry_deadline: dt.datetime | None = None,
    ) -> float:
        interval = 1.1 if kind == "quote" else 0.36
        safe_scope = hashlib.sha256(f"{scope}:{kind}".encode("utf8")).hexdigest()[:16]
        with self._lock:
            now_wall = time.time()
            now_mono = time.monotonic()
            prev_mono = self._last.get((scope, kind), 0.0)
            delay = max(0.0, prev_mono + interval - now_mono)
            stamp_file = (self.cache_dir / f"rate_{safe_scope}.json") if self.cache_dir else None
            if stamp_file is not None and stamp_file.exists():
                try:
                    prev_wall = float(json.loads(stamp_file.read_text(encoding="utf8"))["at"])
                    delay = max(delay, prev_wall + interval - now_wall)
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            if retry_deadline is not None and (retry_deadline - now_fn()).total_seconds() < delay + 1:
                raise TimeoutError("Quote retry budget exhausted")
            if delay > 0:
                time.sleep(delay)
            self._last[(scope, kind)] = time.monotonic()
            if stamp_file is not None:
                _atomic_write_json(stamp_file, {"at": time.time()})
            return delay

    def reset(self) -> None:
        with self._lock:
            self._last.clear()


class MarketDataHub:
    """Single-flight immutable snapshot cache shared across V55 Long and Hybrid (in-process & cross-process)."""

    def __init__(self, rate_limiter: SharedRateLimiter | None = None, cache_dir: Path | None = None) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self.rate_limiter = rate_limiter or SharedRateLimiter(self.cache_dir)
        self._lock = threading.Lock()
        self._inflight: dict[tuple, threading.Event] = {}
        self._snapshots: dict[tuple, dict[str, Any]] = {}
        self._opening_snapshots: dict[tuple, dict[str, Any]] = {}
        self._stats = {"fetches": 0, "cache_hits": 0, "disk_hits": 0, "coalesced_waits": 0}

    @staticmethod
    def _norm_params(params: dict[str, Any]) -> tuple[tuple[str, Any], ...]:
        norm = []
        for k in sorted(params):
            v = params[k]
            norm.append((k, tuple(v) if isinstance(v, list) else v))
        return tuple(norm)

    def make_key(self, org_id: int, session_fp: str, day: dt.date, path: str, params: dict[str, Any]) -> tuple:
        return (int(org_id), session_fp, day.isoformat(), path, self._norm_params(params))

    def _disk_key_path(self, key: tuple) -> Path | None:
        if self.cache_dir is None:
            return None
        digest = hashlib.sha256(repr(key).encode("utf8")).hexdigest()[:24]
        return self.cache_dir / f"snap_{digest}.json"

    def _opening_disk_path(self, org_id: int, session_fp: str, day: dt.date) -> Path | None:
        if self.cache_dir is None:
            return None
        return self.cache_dir / f"opening_{int(org_id)}_{session_fp}_{day.isoformat()}.json"

    def get_or_fetch(
        self,
        *,
        org_id: int,
        session_fp: str,
        day: dt.date,
        path: str,
        params: dict[str, Any],
        fetcher: Callable[[], Any],
        cacheable: bool = True,
    ) -> Any:
        key = self.make_key(org_id, session_fp, day, path, params)
        disk_path = self._disk_key_path(key) if cacheable else None
        while True:
            with self._lock:
                if cacheable and key in self._snapshots:
                    self._stats["cache_hits"] += 1
                    return copy.deepcopy(self._snapshots[key]["payload"])
                if disk_path is not None and disk_path.exists():
                    try:
                        saved = json.loads(disk_path.read_text(encoding="utf8"))
                        if saved.get("org_id") == int(org_id) and saved.get("session_fp") == session_fp and saved.get("day") == day.isoformat():
                            self._snapshots[key] = saved
                            self._stats["disk_hits"] += 1
                            return copy.deepcopy(saved["payload"])
                    except (OSError, ValueError, KeyError):
                        pass
                event = self._inflight.get(key)
                if event is None:
                    event = threading.Event()
                    self._inflight[key] = event
                    owner = True
                    break
                owner = False
                self._stats["coalesced_waits"] += 1
            event.wait(timeout=30.0)
            with self._lock:
                if cacheable and key in self._snapshots:
                    return copy.deepcopy(self._snapshots[key]["payload"])

        if owner:
            try:
                payload = fetcher()
                entry = {
                    "org_id": int(org_id),
                    "session_fp": session_fp,
                    "day": day.isoformat(),
                    "payload": copy.deepcopy(payload),
                    "fetched_at": dt.datetime.now(IST).isoformat(),
                }
                with self._lock:
                    self._stats["fetches"] += 1
                    if cacheable:
                        self._snapshots[key] = entry
                if cacheable and disk_path is not None:
                    _atomic_write_json(disk_path, entry)
                return copy.deepcopy(payload)
            finally:
                with self._lock:
                    ev = self._inflight.pop(key, None)
                    if ev is not None:
                        ev.set()

    def publish_opening_snapshot(
        self,
        *,
        org_id: int,
        session_fp: str,
        day: dt.date,
        quotes: dict,
        gaps: dict,
        diagnostics: dict,
        attempted: int,
    ) -> dict[str, Any]:
        key = (int(org_id), session_fp, day.isoformat())
        snapshot = {
            "org_id": int(org_id),
            "session_fp": session_fp,
            "day": day.isoformat(),
            "attempted": attempted,
            "fresh": len(quotes),
            "stale": sum(1 for v in gaps.values() if "stale" in str(v).lower()),
            "missing": len(gaps),
            "recovered": diagnostics.get("recovered_count", 0),
            "quotes": copy.deepcopy(quotes),
            "gaps": copy.deepcopy(gaps),
            "diagnostics": copy.deepcopy(diagnostics),
            "published_at": dt.datetime.now(IST).isoformat(),
        }
        with self._lock:
            self._opening_snapshots[key] = snapshot
        disk_path = self._opening_disk_path(org_id, session_fp, day)
        if disk_path is not None:
            _atomic_write_json(disk_path, snapshot)
        return copy.deepcopy(snapshot)

    def get_opening_snapshot(self, org_id: int, session_fp: str, day: dt.date) -> dict[str, Any] | None:
        key = (int(org_id), session_fp, day.isoformat())
        with self._lock:
            snap = self._opening_snapshots.get(key)
            if snap is not None:
                return copy.deepcopy(snap)
        disk_path = self._opening_disk_path(org_id, session_fp, day)
        if disk_path is not None and disk_path.exists():
            try:
                saved = json.loads(disk_path.read_text(encoding="utf8"))
                if (
                    saved.get("org_id") == int(org_id)
                    and saved.get("session_fp") == session_fp
                    and saved.get("day") == day.isoformat()
                ):
                    with self._lock:
                        self._opening_snapshots[key] = saved
                        self._stats["disk_hits"] += 1
                    return copy.deepcopy(saved)
            except (OSError, ValueError, KeyError):
                pass
        return None

    def stats(self) -> dict[str, int]:
        with self._lock:
            return dict(self._stats)

    def clear(self) -> None:
        with self._lock:
            self._snapshots.clear()
            self._opening_snapshots.clear()
            self._stats = {"fetches": 0, "cache_hits": 0, "disk_hits": 0, "coalesced_waits": 0}
        self.rate_limiter.reset()


SHARED_RATE_LIMITER = SharedRateLimiter(default_shared_dir())
SHARED_HUB = MarketDataHub(SHARED_RATE_LIMITER, default_shared_dir())
