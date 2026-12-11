"""Shared API-key rate limiting across users and broker accounts."""
from __future__ import annotations

import hashlib
import math
import threading
import time
from typing import Any

from django.core.cache import caches

from integrations.brokers.exceptions import BrokerRateLimitError

_LOCAL_LOCK = threading.RLock()

_LUA_INCR_FIXED_WINDOW = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('PEXPIRE', KEYS[1], tonumber(ARGV[1]))
elseif redis.call('PTTL', KEYS[1]) < 0 then
    redis.call('PEXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return current
"""


def _hash_api_key(api_key: str) -> str:
    return hashlib.sha256((api_key or "").encode("utf-8")).hexdigest()[:16]


def describe_cache_enforcement(cache_alias: str = "default") -> dict[str, Any]:
    """Inspect configured Django cache backend and report cross-worker guarantee."""
    backend = caches[cache_alias]
    backend_path = f"{backend.__class__.__module__}.{backend.__class__.__name__}"
    raw_cache = getattr(backend, "_cache", None)
    is_redis = raw_cache is not None and hasattr(raw_cache, "get_client")
    return {
        "cache_alias": cache_alias,
        "cache_backend": backend_path,
        "is_distributed": bool(is_redis),
        "enforcement_scope": (
            "Cross-worker atomic Redis fixed-window limiter"
            if is_redis
            else "Single-process thread-safe LocMem fixed-window limiter (not shared across OS workers)"
        ),
    }


class SharedApiKeyRateLimiter:
    """Enforce per-API-key rate limits across all users sharing an app key.

    - Production (`RedisCache`): uses an atomic Redis Lua `INCR` + `PEXPIRE`
      script via `redis.Redis` so all processes/workers share the exact ceiling.
    - Development/Test (`LocMemCache` or non-Redis cache): uses a process-wide
      `threading.RLock()` around Django's cache so concurrent threads stay
      strictly bounded inside one Python process.
    """

    def __init__(
        self,
        *,
        provider: str = "ZERODHA",
        limit_per_window: int = 10,
        window_seconds: float = 1.0,
        cache_alias: str = "default",
    ) -> None:
        self.provider = (provider or "BROKER").strip().upper()
        self.limit_per_window = max(1, int(limit_per_window))
        self.window_seconds = max(0.1, float(window_seconds))
        self.cache_alias = cache_alias

    def _bucket_key(self, api_key: str, bucket: str, window_slot: int) -> str:
        digest = _hash_api_key(api_key)
        clean_bucket = (bucket or "default").strip().lower()
        return f"broker_rl:{self.provider}:{clean_bucket}:{digest}:{window_slot}"

    def _increment_redis(
        self, backend: Any, raw_key: str, window_ms: int
    ) -> int | None:
        raw_cache = getattr(backend, "_cache", None)
        if raw_cache is None or not hasattr(raw_cache, "get_client"):
            return None
        cache_key = backend.make_key(raw_key)
        client = raw_cache.get_client(cache_key, write=True)
        result = client.eval(_LUA_INCR_FIXED_WINDOW, 1, cache_key, int(window_ms))
        return int(result)

    def acquire(self, *, api_key: str, bucket: str = "default") -> int:
        """Consume one request slot for ``api_key`` or raise ``BrokerRateLimitError``."""
        if not (api_key or "").strip():
            return 0

        now = time.time()
        window_slot = int(math.floor(now / self.window_seconds))
        window_ms = max(1000, int(math.ceil(self.window_seconds * 1000)) + 1000)
        ttl_seconds = max(2, int(math.ceil(self.window_seconds)) + 1)
        raw_key = self._bucket_key(api_key.strip(), bucket, window_slot)
        backend = caches[self.cache_alias]

        redis_count = self._increment_redis(backend, raw_key, window_ms)
        if redis_count is not None:
            current = redis_count
        else:
            with _LOCAL_LOCK:
                existing = backend.get(raw_key)
                current = (int(existing) if existing is not None else 0) + 1
                backend.set(raw_key, current, timeout=ttl_seconds)

        if current > self.limit_per_window:
            raise BrokerRateLimitError(
                message=(
                    f"{self.provider} API rate limit exceeded across active sessions. "
                    "Please retry shortly."
                ),
                code="BROKER_RATE_LIMITED",
            )
        return current
