"""
Redis-backed OTP generation, storage, cooldown enforcement, and verification.

Security properties:
- 6-digit cryptographically random OTP (`secrets.randbelow`).
- OTPs are HMAC-SHA256 hashed before storage; plaintext is never persisted.
- 5-minute TTL (configurable via `OTP_EXPIRY_SECONDS`).
- 60-second resend cooldown (`OTP_RESEND_COOLDOWN_SECONDS`).
- Max 5 verification attempts (`OTP_MAX_ATTEMPTS`) enforced atomically via Redis
  WATCH/MULTI optimistic transactions.
- Immediate deletion upon successful verification.
"""
import hmac
import json
import logging
from datetime import datetime, timezone

import redis
from django.conf import settings
from django.core.cache import cache

from common.exceptions import (
    RateLimitExceededError,
    ValidationError,
    WiseInvestorError,
)
from common.utilities import generate_numeric_otp, hash_otp, mask_email

logger = logging.getLogger(__name__)

_redis_client: redis.Redis | None = None


def get_otp_redis_client() -> redis.Redis:
    """Return a shared Redis client configured for OTP state."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
        )
    return _redis_client


def _otp_key(purpose: str, email: str) -> str:
    return f"wiseinvestor:otp:{purpose}:{email.strip().lower()}"


def _cooldown_key(purpose: str, email: str) -> str:
    return f"wiseinvestor:otp_cooldown:{purpose}:{email.strip().lower()}"


def _get_otp_policy() -> tuple[int, int, int, int]:
    return (
        int(getattr(settings, "OTP_LENGTH", 6)),
        int(getattr(settings, "OTP_EXPIRY_SECONDS", 300)),
        int(getattr(settings, "OTP_MAX_ATTEMPTS", 5)),
        int(getattr(settings, "OTP_RESEND_COOLDOWN_SECONDS", 60)),
    )


def create_otp(email: str, purpose: str, *, binding: str | None = None) -> tuple[str, int]:
    """
    Generate and store a hashed OTP in Redis while enforcing resend cooldown.
    Returns `(plaintext_otp, expiry_seconds)`.
    """
    normalized_email = email.strip().lower()
    otp_len, expiry_seconds, max_attempts, cooldown_seconds = _get_otp_policy()
    otp_key = _otp_key(purpose, normalized_email)
    cooldown_key = _cooldown_key(purpose, normalized_email)

    otp_code = generate_numeric_otp(otp_len)
    payload = {
        "otp_hash": hash_otp(otp_code, purpose, normalized_email),
        "binding": binding,
        "attempts": 0,
        "max_attempts": max_attempts,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    if getattr(settings, "OTP_USE_DJANGO_CACHE", False):
        if cache.get(cooldown_key):
            raise RateLimitExceededError(
                message="Please wait before requesting another OTP.",
                code="OTP_COOLDOWN",
                retry_after=cooldown_seconds,
            )
        cache.set(otp_key, json.dumps(payload), timeout=expiry_seconds)
        cache.set(cooldown_key, "1", timeout=cooldown_seconds)
        return otp_code, expiry_seconds

    client = get_otp_redis_client()
    try:
        ttl_remaining = client.ttl(cooldown_key)
        if ttl_remaining and ttl_remaining > 0:
            raise RateLimitExceededError(
                message=(
                    f"Please wait {ttl_remaining} seconds before requesting another OTP."
                ),
                code="OTP_COOLDOWN",
                retry_after=int(ttl_remaining),
            )

        with client.pipeline() as pipe:
            pipe.set(otp_key, json.dumps(payload), ex=expiry_seconds)
            pipe.set(cooldown_key, "1", ex=cooldown_seconds)
            pipe.execute()
    except RateLimitExceededError:
        raise
    except redis.RedisError as exc:
        logger.error(
            "Redis failure storing OTP for %s (%s): %s",
            mask_email(normalized_email),
            purpose,
            exc,
        )
        raise WiseInvestorError(
            message="OTP service is temporarily unavailable. Please try again shortly.",
            code="OTP_STORE_UNAVAILABLE",
            status_code=503,
        ) from exc

    return otp_code, expiry_seconds


def verify_otp(email: str, purpose: str, otp_code: str, *, binding: str | None = None) -> bool:
    """
    Atomically verify `otp_code` against the hashed OTP stored in Redis.
    Increments attempt counter on failure and invalidates immediately on success.
    """
    normalized_email = email.strip().lower()
    _, expiry_seconds, max_attempts_default, _ = _get_otp_policy()
    otp_key = _otp_key(purpose, normalized_email)
    cooldown_key = _cooldown_key(purpose, normalized_email)
    candidate_hash = hash_otp(otp_code.strip(), purpose, normalized_email)

    if getattr(settings, "OTP_USE_DJANGO_CACHE", False):
        return _verify_otp_django_cache(
            otp_key,
            cooldown_key,
            candidate_hash,
            expiry_seconds,
            max_attempts_default,
            binding,
        )

    client = get_otp_redis_client()
    try:
        with client.pipeline() as pipe:
            for _ in range(5):
                try:
                    pipe.watch(otp_key)
                    raw = pipe.get(otp_key)
                    if raw is None:
                        pipe.unwatch()
                        raise ValidationError(
                            message="OTP has expired or was not requested.",
                            code="OTP_EXPIRED",
                        )

                    payload = json.loads(raw)
                    _check_binding(payload, binding)
                    attempts = int(payload.get("attempts", 0))
                    max_attempts = int(
                        payload.get("max_attempts", max_attempts_default)
                    )

                    if attempts >= max_attempts:
                        pipe.multi()
                        pipe.delete(otp_key)
                        pipe.execute()
                        raise RateLimitExceededError(
                            message=(
                                "Maximum OTP verification attempts exceeded. "
                                "Please request a new OTP."
                            ),
                            code="OTP_MAX_ATTEMPTS",
                        )

                    if hmac.compare_digest(candidate_hash, payload["otp_hash"]):
                        pipe.multi()
                        pipe.delete(otp_key, cooldown_key)
                        pipe.execute()
                        return True

                    new_attempts = attempts + 1
                    remaining_attempts = max(0, max_attempts - new_attempts)
                    ttl_remaining = pipe.ttl(otp_key)

                    pipe.multi()
                    if new_attempts >= max_attempts:
                        pipe.delete(otp_key)
                    else:
                        payload["attempts"] = new_attempts
                        effective_ttl = (
                            int(ttl_remaining)
                            if ttl_remaining and ttl_remaining > 0
                            else expiry_seconds
                        )
                        pipe.set(otp_key, json.dumps(payload), ex=effective_ttl)
                    pipe.execute()

                    if new_attempts >= max_attempts:
                        raise RateLimitExceededError(
                            message=(
                                "Maximum OTP verification attempts exceeded. "
                                "Please request a new OTP."
                            ),
                            code="OTP_MAX_ATTEMPTS",
                        )
                    raise ValidationError(
                        message="Invalid OTP code.",
                        code="INVALID_OTP",
                        details={"remaining_attempts": remaining_attempts},
                    )
                except redis.WatchError:
                    continue
    except (ValidationError, RateLimitExceededError):
        raise
    except redis.RedisError as exc:
        logger.error(
            "Redis failure verifying OTP for %s (%s): %s",
            mask_email(normalized_email),
            purpose,
            exc,
        )
        raise WiseInvestorError(
            message="OTP verification service is temporarily unavailable.",
            code="OTP_STORE_UNAVAILABLE",
            status_code=503,
        ) from exc

    raise WiseInvestorError(
        message="Unable to verify OTP due to concurrent updates. Please retry.",
        code="OTP_VERIFICATION_RETRY",
        status_code=409,
    )


def _check_binding(payload, binding):
    if payload.get("binding") != binding:
        raise ValidationError(
            message="This sign-in attempt has expired. Sign in again.",
            code="LOGIN_CHALLENGE_EXPIRED",
        )


def _verify_otp_django_cache(
    otp_key: str,
    cooldown_key: str,
    candidate_hash: str,
    expiry_seconds: int,
    max_attempts_default: int,
    binding: str | None,
) -> bool:
    """Django cache fallback used strictly when `OTP_USE_DJANGO_CACHE=True` in tests."""
    raw = cache.get(otp_key)
    if raw is None:
        raise ValidationError(
            message="OTP has expired or was not requested.",
            code="OTP_EXPIRED",
        )

    payload = json.loads(raw)
    _check_binding(payload, binding)
    attempts = int(payload.get("attempts", 0))
    max_attempts = int(payload.get("max_attempts", max_attempts_default))

    if attempts >= max_attempts:
        cache.delete(otp_key)
        raise RateLimitExceededError(
            message=(
                "Maximum OTP verification attempts exceeded. Please request a new OTP."
            ),
            code="OTP_MAX_ATTEMPTS",
        )

    if hmac.compare_digest(candidate_hash, payload["otp_hash"]):
        cache.delete(otp_key)
        cache.delete(cooldown_key)
        return True

    new_attempts = attempts + 1
    if new_attempts >= max_attempts:
        cache.delete(otp_key)
        raise RateLimitExceededError(
            message=(
                "Maximum OTP verification attempts exceeded. Please request a new OTP."
            ),
            code="OTP_MAX_ATTEMPTS",
        )

    payload["attempts"] = new_attempts
    cache.set(otp_key, json.dumps(payload), timeout=expiry_seconds)
    raise ValidationError(
        message="Invalid OTP code.",
        code="INVALID_OTP",
        details={"remaining_attempts": max_attempts - new_attempts},
    )


def invalidate_otp(email: str, purpose: str) -> None:
    """Explicitly revoke any active OTP and cooldown keys for `(email, purpose)`."""
    normalized_email = email.strip().lower()
    otp_key = _otp_key(purpose, normalized_email)
    cooldown_key = _cooldown_key(purpose, normalized_email)

    if getattr(settings, "OTP_USE_DJANGO_CACHE", False):
        cache.delete(otp_key)
        cache.delete(cooldown_key)
        return

    try:
        get_otp_redis_client().delete(otp_key, cooldown_key)
    except redis.RedisError as exc:
        logger.warning("Failed to invalidate OTP in Redis: %s", exc)
