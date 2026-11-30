"""
Shared security, encryption, OTP, idempotency, and formatting utilities.
"""
import base64
import hashlib
import hmac
import logging
import secrets
import uuid

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from rest_framework import status
from rest_framework.response import Response

from common.middleware import get_current_request_id

logger = logging.getLogger(__name__)

_ENVELOPE_PREFIX = "v1"
_DEV_FALLBACK_WARNED = False


# ==============================================================================
# Envelope / Fernet Encryption Helpers
# ==============================================================================


def _derive_dev_fernet_key() -> bytes:
    """
    Derive a deterministic Fernet key from SECRET_KEY ONLY when DEBUG=True and
    ENCRYPTION_MASTER_KEY is unset, allowing smooth local development.
    """
    global _DEV_FALLBACK_WARNED
    if not _DEV_FALLBACK_WARNED:
        logger.warning(
            "ENCRYPTION_MASTER_KEY is not set; using SECRET_KEY-derived dev key. "
            "Configure ENCRYPTION_MASTER_KEY before production deployment."
        )
        _DEV_FALLBACK_WARNED = True

    digest = hashlib.sha256(
        f"wiseinvestor-dev-kek:{settings.SECRET_KEY}".encode("utf-8")
    ).digest()
    return base64.urlsafe_b64encode(digest)


def _get_master_multifernet() -> MultiFernet:
    """Build MultiFernet key-encrypting-key (KEK) supporting seamless key rotation."""
    master_key = getattr(settings, "ENCRYPTION_MASTER_KEY", "") or ""
    fallback_keys = getattr(settings, "ENCRYPTION_FALLBACK_KEYS", []) or []

    keys: list[bytes] = []
    if master_key and not master_key.startswith("replace-with-"):
        keys.append(master_key.encode("utf-8"))
    elif getattr(settings, "DEBUG", False):
        keys.append(_derive_dev_fernet_key())
    else:
        raise ImproperlyConfigured(
            "ENCRYPTION_MASTER_KEY must be configured when DEBUG is False."
        )

    for key in fallback_keys:
        if key:
            keys.append(key.encode("utf-8"))

    return MultiFernet([Fernet(k) for k in keys])


def encrypt_secret(plaintext: str) -> str:
    """
    Encrypt sensitive credentials (e.g., broker access/refresh tokens) using
    envelope encryption:
      1. Generate a fresh 256-bit Fernet Data Encryption Key (DEK).
      2. Encrypt the plaintext using the DEK.
      3. Wrap the DEK using the master MultiFernet KEK.
    Returns serialized format `v1:<wrapped_dek>:<ciphertext>`.
    """
    if plaintext is None:
        raise ValueError("Cannot encrypt None value.")

    dek = Fernet.generate_key()
    data_cipher = Fernet(dek)
    ciphertext = data_cipher.encrypt(plaintext.encode("utf-8")).decode("ascii")

    kek = _get_master_multifernet()
    wrapped_dek = kek.encrypt(dek).decode("ascii")
    return f"{_ENVELOPE_PREFIX}:{wrapped_dek}:{ciphertext}"


def decrypt_secret(token: str) -> str:
    """Decrypt an envelope-encrypted secret produced by `encrypt_secret`."""
    if not token:
        raise ValueError("Cannot decrypt empty token.")

    parts = token.split(":", 2)
    kek = _get_master_multifernet()

    try:
        if len(parts) == 3 and parts[0] == _ENVELOPE_PREFIX:
            _, wrapped_dek, ciphertext = parts
            dek = kek.decrypt(wrapped_dek.encode("ascii"))
            return Fernet(dek).decrypt(ciphertext.encode("ascii")).decode("utf-8")

        # Direct MultiFernet fallback for legacy non-envelope ciphertexts
        return kek.decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Failed to decrypt secret: invalid token or key.") from exc


def rotate_secret_envelope(token: str) -> str:
    """Re-wrap an encrypted secret's DEK under the current primary master key."""
    parts = token.split(":", 2)
    kek = _get_master_multifernet()
    if len(parts) == 3 and parts[0] == _ENVELOPE_PREFIX:
        _, wrapped_dek, ciphertext = parts
        rotated_dek = kek.rotate(wrapped_dek.encode("ascii")).decode("ascii")
        return f"{_ENVELOPE_PREFIX}:{rotated_dek}:{ciphertext}"
    return kek.rotate(token.encode("utf-8")).decode("utf-8")


# ==============================================================================
# OTP Generation & Constant-Time Verification Hashing
# ==============================================================================


def generate_numeric_otp(length: int | None = None) -> str:
    """Generate a cryptographically random numeric OTP zero-padded to `length`."""
    otp_len = length or getattr(settings, "OTP_LENGTH", 6)
    if otp_len < 4 or otp_len > 10:
        raise ValueError("OTP length must be between 4 and 10 digits.")
    upper_bound = 10**otp_len
    return f"{secrets.randbelow(upper_bound):0{otp_len}d}"


def hash_otp(otp: str, purpose: str, identifier: str) -> str:
    """
    Compute an HMAC-SHA256 digest bound to `(purpose, normalized_identifier, otp)`.
    Prevents storing plaintext OTPs in Redis and blocks cross-purpose replay.
    """
    normalized = identifier.strip().lower()
    message = f"{purpose}:{normalized}:{otp}".encode("utf-8")
    secret = settings.SECRET_KEY.encode("utf-8")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def verify_otp_hash(
    otp: str, purpose: str, identifier: str, stored_hash: str
) -> bool:
    """Verify an OTP against its stored HMAC digest in constant time."""
    if not otp or not stored_hash:
        return False
    expected = hash_otp(otp.strip(), purpose, identifier)
    return hmac.compare_digest(expected, stored_hash)


# ==============================================================================
# Idempotency, Codes & Request Utilities
# ==============================================================================


def generate_idempotency_key() -> str:
    """Return a unique UUID4 string suitable for execution idempotency keys."""
    return str(uuid.uuid4())


def generate_reference_code(prefix: str, random_bytes: int = 4) -> str:
    """Generate a readable, collision-resistant business identifier."""
    token = secrets.token_hex(random_bytes).upper()
    return f"{prefix.upper()}-{token}"


def get_client_ip(request) -> str | None:
    """Extract client IP address respecting reverse-proxy X-Forwarded-For headers."""
    if request is None:
        return None
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def mask_email(email: str) -> str:
    """Mask an email address for safe user-facing feedback and logs."""
    if not email or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = f"{local[0]}***"
    else:
        masked_local = f"{local[0]}{'*' * (len(local) - 2)}{local[-1]}"
    return f"{masked_local}@{domain}"


def mask_mobile(mobile: str) -> str:
    """Mask a mobile number preserving only the last 4 digits."""
    if not mobile or len(mobile) < 4:
        return "***"
    return f"{'*' * (len(mobile) - 4)}{mobile[-4:]}"


def success_response(
    data=None,
    message: str | None = None,
    status_code: int = status.HTTP_200_OK,
    meta: dict | None = None,
) -> Response:
    """Construct a consistent JSON success envelope."""
    payload: dict = {"success": True}
    if message is not None:
        payload["message"] = message
    if data is not None:
        payload["data"] = data
    if meta is not None:
        payload["meta"] = meta
    payload["request_id"] = get_current_request_id()
    return Response(payload, status=status_code)
