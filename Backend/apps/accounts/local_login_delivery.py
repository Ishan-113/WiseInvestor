"""Bounded, process-local SMTP dispatch for the eager, LocMem development server.

The development OTP challenge itself is process-local, so pending jobs are not
durable across restart either. Production continues to use Celery.
"""
import json
import logging
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from django.conf import settings
from django.core.cache import cache, caches
from django.core.cache.backends.locmem import LocMemCache
from common.exceptions import WiseInvestorError
from common.utilities import hash_otp

from apps.accounts.constants import OTPPurpose
from apps.accounts.otp import _otp_key
from apps.accounts.tasks import send_otp_email_task

logger = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="local-login-mail")
_capacity = BoundedSemaphore(10)  # two workers + at most eight waiting


def enabled():
    return (
        getattr(settings, "SETTINGS_MODULE", "") == "config.settings.dev"
        and settings.DEBUG
        and getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False)
        and getattr(settings, "OTP_USE_DJANGO_CACHE", False)
        and isinstance(caches['default'], LocMemCache)
        and settings.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend"
    )


def reserve():
    if not _capacity.acquire(blocking=False):
        raise WiseInvestorError(
            message="The sign-in email service is busy. Please try again shortly.",
            code="OTP_DELIVERY_BUSY", status_code=503,
        )


def release():
    _capacity.release()


def _status_key(challenge):
    return f"wiseinvestor:login-delivery:{challenge}"


def status(challenge):
    entry = cache.get(_status_key(challenge))
    return entry[1] if entry else "requested"


def submit(*, email, otp, challenge, user_name, expiry, identity=None):
    """Submit a job after reserving capacity; the worker releases capacity."""
    identity = identity or email
    attempt = secrets.token_urlsafe(12)
    key = _status_key(challenge)
    cache.set(key, (attempt, "queued"), timeout=expiry)

    def still_current():
        return cache.get(key) == (attempt, "queued") and cache.get(
            f"wiseinvestor:login-challenge:{challenge}"
        ) is not None

    def finish(state):
        if still_current():
            cache.set(key, (attempt, state), timeout=expiry)

    def send():
        try:
            # Never dispatch a superseded / expired queued code.
            payload = json.loads(cache.get(_otp_key(OTPPurpose.LOGIN_OTP, identity)) or "{}")
            if not still_current():
                return
            if (payload.get("binding") != challenge or
                    payload.get("otp_hash") != hash_otp(otp, OTPPurpose.LOGIN_OTP, identity.strip().lower())):
                finish("failed")
                return
            # Call once in this dev worker. The production Celery task remains
            # unchanged; local resend policy is the explicit retry mechanism.
            outcome = send_otp_email_task.run(
                email=email, otp=otp, purpose=OTPPurpose.LOGIN_OTP, user_name=user_name,
            )
            finish("sent" if outcome.get("delivered") is True else "failed")
        except Exception:
            logger.warning("Local sign-in email delivery failed; no credentials or code logged.")
            finish("failed")
        finally:
            release()

    try:
        _executor.submit(send)
    except Exception as exc:
        finish("failed")
        raise WiseInvestorError(message="Could not queue the sign-in email. Please try again shortly.",
                                code="OTP_DELIVERY_UNAVAILABLE", status_code=503) from exc
