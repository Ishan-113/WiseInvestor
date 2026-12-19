"""Encrypted handoff from the broker's redirect to the authenticated app."""
import re
import secrets

from django.core.cache import cache

from common.exceptions import ValidationError
from common.utilities import decrypt_secret, encrypt_secret


def _receipt_key(state, receipt):
    return f"broker-hosted-receipt:{state}:{receipt}"


def _valid_nonce(value):
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{43}", value or ""))


def issue_receipt(*, state, credential):
    if not _valid_nonce(state) or not credential or len(credential) > 8192:
        raise ValidationError(message="The broker did not return a valid authorization.")
    if any(ord(char) < 32 or ord(char) == 127 for char in credential):
        raise ValidationError(message="The broker returned an invalid authorization.")
    receipt = secrets.token_urlsafe(32)
    cache.set(_receipt_key(state, receipt), encrypt_secret(credential), timeout=120)
    return receipt


def redeem_receipt(*, state, receipt):
    # Called only after the authenticated user has atomically claimed the state.
    if _valid_nonce(state) and _valid_nonce(receipt):
        key = _receipt_key(state, receipt)
        credential = cache.get(key)
        if credential:
            cache.delete(key)
            return decrypt_secret(credential)
    raise ValidationError(
        message="Broker authorization is missing or expired. Restart the connection.",
        code="BROKER_HOSTED_RECEIPT_INVALID",
    )
