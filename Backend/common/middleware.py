"""Request correlation ID middleware and logging filter."""
import contextvars
import logging
import re
import uuid

from urllib.parse import urlsplit

from django.utils import timezone

_request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)
_local_pilot_ctx = contextvars.ContextVar("local_pilot_request", default=False)


def is_local_pilot_request(request):
    if request.META.get("REMOTE_ADDR") not in {"127.0.0.1", "::1"}:
        return False
    if any(request.META.get(key) for key in ("HTTP_FORWARDED", "HTTP_X_FORWARDED_FOR", "HTTP_X_FORWARDED_HOST", "HTTP_X_REAL_IP")):
        return False
    try:
        return urlsplit("//" + request.get_host()).hostname in {"localhost", "127.0.0.1", "::1"}
    except Exception:
        return False


def local_pilot_request():
    return _local_pilot_ctx.get()


_VALID_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
# Start the broad field-name alternative only at the beginning of a token.
# Otherwise a long non-sensitive token backtracks from every suffix.
# Check for a marker separately to avoid backtracking repeated markers.
# Keep the literal alternatives unchanged: e.g. legacy `prefixcode=...`.
_SENSITIVE_VALUE_RE = re.compile(
    r"""(?ix)
    (?P<prefix>
        [\"']?
        (?:
            (?<![a-z0-9_.-])(?=[a-z0-9_.-]*(?:authorization|auth|token|secret|api[_-]?key|credential))[a-z0-9_.-]+
            |request[_-]?token|state|access[_-]?token|refresh[_-]?token
            |api[_-]?key|api[_-]?secret|code|checksum|password
        )
        [\"']?\s*[:=]\s*
    )
    # Consume escaped delimiters as part of quoted credentials rather than
    # leaving a sensitive suffix after the first escaped quote.
    (?P<value>\"(?:\\[\s\S]|[^\"\\])*\"|'(?:\\[\s\S]|[^'\\])*'|[^\s&,;)\]}]+)
    """
)
# Find header shape once, then test the field name separately. Walking the
# marker inside two unbounded repeats is quadratic on long non-header tokens.
_HEADER_RE = re.compile(r"(?im)^(?P<prefix>[ \t]*(?P<field>[A-Za-z0-9_.-]+)[ \t]*:[ \t]*).+$")
_HEADER_SENSITIVE_MARKER_RE = re.compile(r"authorization|auth|token|secret|api[-_]?key|credential", re.I)
_BEARER_CREDENTIAL_RE = re.compile(r"(?i)\b(?:bearer|basic)\s+[^\s,;]+")
_SENSITIVE_FIELD_MARKERS = (
    "authorization",
    "auth",
    "token",
    "secret",
    "apikey",
    "credential",
)


def is_sensitive_log_field(name: object) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", str(name).lower())
    return normalized in {
        "requesttoken",
        "state",
        "accesstoken",
        "refreshtoken",
        "apikey",
        "apisecret",
        "token",
        "code",
        "authorization",
        "checksum",
        "password",
    } or any(marker in normalized for marker in _SENSITIVE_FIELD_MARKERS)


def sanitize_sensitive_log_text(message: object, *, secrets=()) -> str:
    """Redact sensitive fields and known credential values from log text."""
    sanitized = str(message)
    for secret in sorted((str(value) for value in secrets if value), key=len, reverse=True):
        sanitized = sanitized.replace(secret, "REDACTED")
    sanitized = _HEADER_RE.sub(
        lambda match: f"{match.group('prefix')}REDACTED"
        if _HEADER_SENSITIVE_MARKER_RE.search(match.group('field')) else match.group(0),
        sanitized,
    )
    # Mask bearer/basic pairs before field replacement can hide the scheme.
    sanitized = _BEARER_CREDENTIAL_RE.sub("REDACTED", sanitized)
    sanitized = _SENSITIVE_VALUE_RE.sub(
        lambda match: f"{match.group('prefix')}REDACTED", sanitized
    )
    return sanitized


def get_current_request_id() -> str:
    """Return the correlation ID bound to the current execution context."""
    return _request_id_ctx.get()


class RequestCorrelationLogFilter(logging.Filter):
    """Attach the active request correlation ID to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_current_request_id()
        return True


class SensitiveDataLogFilter(logging.Filter):
    """Redact credentials from rendered log messages and exception tracebacks."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = sanitize_sensitive_log_text(record.getMessage())
        record.args = ()
        if record.exc_info:
            record.exc_text = sanitize_sensitive_log_text(
                record.exc_text or logging.Formatter().formatException(record.exc_info)
            )
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = sanitize_sensitive_log_text(record.exc_text)
        return True


class NativeAdminTimeZoneMiddleware:
    """Use IST only inside native admin requests, including form parsing."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info.startswith("/django-admin/"):
            with timezone.override("Asia/Kolkata"):
                return self.get_response(request)
        return self.get_response(request)


class RequestCorrelationMiddleware:
    """
    Propagate or generate an `X-Request-ID` header for end-to-end request tracing.
    """

    HEADER_NAME = "HTTP_X_REQUEST_ID"
    RESPONSE_HEADER = "X-Request-ID"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming_id = request.META.get(self.HEADER_NAME, "").strip()
        if incoming_id and _VALID_REQUEST_ID_RE.match(incoming_id):
            request_id = incoming_id
        else:
            request_id = uuid.uuid4().hex

        request.request_id = request_id
        token = _request_id_ctx.set(request_id)
        local_token = _local_pilot_ctx.set(is_local_pilot_request(request))
        try:
            response = self.get_response(request)
        finally:
            _request_id_ctx.reset(token)
            _local_pilot_ctx.reset(local_token)

        response[self.RESPONSE_HEADER] = request_id
        return response
