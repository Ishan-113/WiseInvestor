"""Shared, read-only, single-flight Kite market-data hub for V55 Long and Hybrid.

Supports both in-process single-flight coalescing and cross-process immutable
snapshot reuse + rate-limit coordination via atomic files in `cache_dir`.
Strictly read-only: never creates recommendations, publishes signals, or submits orders.
"""
from __future__ import annotations

from contextlib import contextmanager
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
        for attempt in range(8):
            try:
                tmp.replace(target)
                return
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in (5, 32) or attempt == 7:
                    raise
                time.sleep(0.02 * (attempt + 1))
    finally:
        tmp.unlink(missing_ok=True)


def _acquire_file_lock(lock_path: Path, *, stale_seconds: float = 10.0, wait_timeout: float = 10.0) -> None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + wait_timeout
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.close(fd)
            return
        except (FileExistsError, PermissionError):
            try:
                age = time.time() - lock_path.stat().st_mtime
                if age > stale_seconds:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError("Cross-process rate lock timeout")
            time.sleep(0.01)


@contextmanager
def _exclusive(path, *, timeout=10):
    if path is None:
        yield
        return
    _acquire_file_lock(path, stale_seconds=120, wait_timeout=timeout)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


@contextmanager
def _stream_lease(path):
    """Use an OS lock so process exit releases ownership without a stale-lock race."""
    if path is None:
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Kite stream belongs to another scanner process") from exc
        yield


class SharedRateLimiter:
    """Thread-safe + cross-process Kite request pacer (1.05s quote, 0.36s historical/instruments)."""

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
        interval = 1.05 if kind == "quote" else 0.36
        safe_scope = hashlib.sha256(f"{scope}:{kind}".encode("utf8")).hexdigest()[:16]
        with self._lock:
            lock_path = (self.cache_dir / f"rate_{safe_scope}.lock") if self.cache_dir else None
            stamp_file = (self.cache_dir / f"rate_{safe_scope}.json") if self.cache_dir else None
            if lock_path is not None:
                _acquire_file_lock(lock_path, stale_seconds=10.0, wait_timeout=10.0)
            try:
                now_wall = time.time()
                prev_wall = self._last.get((scope, kind), 0.0)
                if stamp_file is not None and stamp_file.exists():
                    try:
                        saved = json.loads(stamp_file.read_text(encoding="utf8"))
                        prev_wall = max(prev_wall, float(saved.get("next_at", saved.get("at"))),
                                        stamp_file.stat().st_mtime)
                    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                        raise RuntimeError("Unreadable shared rate state") from exc
                slot_at = max(now_wall, prev_wall + interval) if prev_wall > 0 else now_wall
                delay = max(0.0, slot_at - now_wall)
                if retry_deadline is not None and (retry_deadline - now_fn()).total_seconds() < delay + 1:
                    raise TimeoutError("Quote retry budget exhausted")
                if delay > 10:
                    raise TimeoutError("Shared rate clock out of sync")
                if delay > 0:
                    time.sleep(delay)
                # Do not release delayed Windows reservations together.
                slot_at = time.time()
                self._last[(scope, kind)] = slot_at
                if stamp_file is not None:
                    _atomic_write_json(stamp_file, {"next_at": slot_at, "at": slot_at})
                    os.utime(stamp_file, None)
            finally:
                if lock_path is not None:
                    lock_path.unlink(missing_ok=True)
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
        self._stream = None
        self._stream_users = 0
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

    @staticmethod
    def _has_final_minute(path, params, payload):
        # A late last candle must be fetched again under the same request key.
        if not path.endswith("/minute") or "to" not in params:
            return True
        try:
            end = dt.datetime.fromisoformat(params["to"])
            if end.tzinfo is None:
                end = end.replace(tzinfo=IST)
            last = dt.datetime.fromisoformat(payload["candles"][-1][0])
            return last == end.replace(second=0, microsecond=0)
        except (IndexError, KeyError, TypeError, ValueError):
            return False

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
                        if saved.get("org_id") == int(org_id) and saved.get("session_fp") == session_fp and saved.get("day") == day.isoformat() and self._has_final_minute(path, params, saved["payload"]):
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
            inflight_lock = (disk_path.with_suffix(".lock") if cacheable and disk_path is not None else None)
            acquired_disk_lock = False
            try:
                if inflight_lock is not None:
                    _acquire_file_lock(inflight_lock, stale_seconds=120.0, wait_timeout=30.0)
                    acquired_disk_lock = True
                    if disk_path.exists():
                        try:
                            saved = json.loads(disk_path.read_text(encoding="utf8"))
                            if saved.get("org_id") == int(org_id) and saved.get("session_fp") == session_fp and saved.get("day") == day.isoformat() and self._has_final_minute(path, params, saved["payload"]):
                                with self._lock:
                                    self._snapshots[key] = saved
                                    self._stats["disk_hits"] += 1
                                return copy.deepcopy(saved["payload"])
                        except (OSError, ValueError, KeyError):
                            pass
                payload = fetcher()
                if path.startswith("instruments/historical/") and (not isinstance(payload, dict) or not isinstance(payload.get("candles"), list)):
                    raise ValueError("Malformed historical response")
                if path == "quote" and not isinstance(payload, dict):
                    raise ValueError("Malformed quote response")
                cacheable = cacheable and self._has_final_minute(path, params, payload)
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
                if acquired_disk_lock and inflight_lock is not None:
                    inflight_lock.unlink(missing_ok=True)
                with self._lock:
                    ev = self._inflight.pop(key, None)
                    if ev is not None:
                        ev.set()

    def opening_scan(self, org_id, session_fp, day):
        path = self._opening_disk_path(org_id, session_fp, day)
        return _exclusive(path.with_suffix(".scan") if path else None, timeout=30)

    @contextmanager
    def opening_stream(self, org_id, session_fp, start, tokens, factory):
        """Both scanner workers lease the same local, session-scoped producer."""
        scope = org_id, session_fp, start, frozenset(tokens)
        with self._lock:
            if self._stream is not None:
                active_scope, producer, lease = self._stream
                if active_scope != scope:
                    raise RuntimeError("Existing Kite stream has a different session or universe")
            else:
                lease = _stream_lease(self.cache_dir / "kite-stream.lease" if self.cache_dir else None)
                lease.__enter__()
                try:
                    producer = factory()
                    producer.start()
                except BaseException:
                    lease.__exit__(None, None, None)
                    raise
                self._stream = (scope, producer, lease)
            self._stream_users += 1
        try:
            yield producer
        finally:
            with self._lock:
                self._stream_users -= 1
                if not self._stream_users:
                    try:
                        producer.close()
                    finally:
                        lease.__exit__(None, None, None)
                        self._stream = None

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
        disk_path = self._opening_disk_path(org_id, session_fp, day)
        if disk_path is not None:
            with _exclusive(disk_path.with_suffix(".lock")):
                _atomic_write_json(disk_path, snapshot)
        with self._lock:
            self._opening_snapshots[key] = snapshot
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
                with _exclusive(disk_path.with_suffix(".lock")):
                    saved = json.loads(disk_path.read_text(encoding="utf8"))
                if (
                    isinstance(saved, dict)
                    and isinstance(saved.get("quotes"), dict)
                    and isinstance(saved.get("gaps"), dict)
                    and isinstance(saved.get("diagnostics"), dict)
                    and saved.get("org_id") == int(org_id)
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
