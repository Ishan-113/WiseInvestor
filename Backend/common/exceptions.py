"""Standardized domain exceptions and DRF global exception handler."""
import logging
from pathlib import Path
import sys
import traceback

if __name__ == "__main__" and __package__ in (None, ""):
    # Allow running/debugging this module directly without breaking `common.*` imports.
    _project_root = str(Path(__file__).resolve().parent.parent)
    if _project_root not in sys.path:
        sys.path.insert(0, _project_root)

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import APIException, Throttled, ValidationError as DRFValidationError
from rest_framework.response import Response

from common.middleware import (
    get_current_request_id,
    is_sensitive_log_field,
    sanitize_sensitive_log_text,
)

logger = logging.getLogger(__name__)


class WiseInvestorError(Exception):
    """Base application-level exception rendered uniformly by the API handler."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "APPLICATION_ERROR"
    default_message = "An error occurred while processing your request."

    def __init__(
        self,
        message: str | None = None,
        code: str | None = None,
        details=None,
        status_code: int | None = None,
    ):
        self.message = message or self.default_message
        self.code = code or self.default_code
        self.details = details
        if status_code is not None:
            self.status_code = status_code
        super().__init__(self.message)


class ValidationError(WiseInvestorError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "VALIDATION_ERROR"
    default_message = "Invalid input provided."


class AuthenticationFailedError(WiseInvestorError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "AUTHENTICATION_FAILED"
    default_message = "Authentication credentials were invalid or expired."


class PermissionDeniedError(WiseInvestorError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "PERMISSION_DENIED"
    default_message = "You do not have permission to perform this action."


class NotFoundError(WiseInvestorError):
    status_code = status.HTTP_404_NOT_FOUND
    default_code = "NOT_FOUND"
    default_message = "The requested resource was not found."


class ConflictError(WiseInvestorError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "CONFLICT"
    default_message = "The request conflicts with the current state of the resource."


class IdempotencyConflictError(ConflictError):
    default_code = "IDEMPOTENCY_CONFLICT"
    default_message = "Duplicate request detected for this idempotency key."


class RateLimitExceededError(WiseInvestorError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "RATE_LIMIT_EXCEEDED"
    default_message = "Too many requests. Please try again later."

    def __init__(
        self,
        message: str | None = None,
        code: str | None = None,
        details=None,
        retry_after: int | None = None,
    ):
        self.retry_after = retry_after
        if retry_after is not None and details is None:
            details = {"retry_after_seconds": retry_after}
        super().__init__(message=message, code=code, details=details)


class BrokerIntegrationError(WiseInvestorError):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_code = "BROKER_INTEGRATION_ERROR"
    default_message = "Unable to complete operation with broker provider."


class SubscriptionRequiredError(WiseInvestorError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "SUBSCRIPTION_REQUIRED"
    default_message = "An active subscription plan is required for this resource."


class FeatureDisabledError(WiseInvestorError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "FEATURE_DISABLED"
    default_message = "This feature is currently disabled by platform policy."


def _extract_error_message(data, fallback: str) -> str:
    """Derive a clean top-level summary message from DRF error payloads."""
    if isinstance(data, dict):
        if "detail" in data:
            return str(data["detail"])
        for value in data.values():
            if isinstance(value, list) and value:
                return str(value[0])
            if isinstance(value, str):
                return value
    elif isinstance(data, list) and data:
        return str(data[0])
    elif isinstance(data, str):
        return data
    return fallback


def _build_error_response(
    *,
    code: str,
    message: str,
    status_code: int,
    details=None,
    request_id: str | None = None,
    headers: dict | None = None,
) -> Response:
    payload = {
        "success": False,
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": request_id or get_current_request_id(),
        },
    }
    return Response(payload, status=status_code, headers=headers)


def _request_sensitive_values(request) -> tuple[str, ...]:
    values: list[str] = []

    def collect(mapping) -> None:
        if not hasattr(mapping, "items"):
            return
        for key, value in mapping.items():
            if is_sensitive_log_field(key):
                candidates = value if isinstance(value, (list, tuple)) else (value,)
                values.extend(str(item) for item in candidates if item is not None)
            elif hasattr(value, "items"):
                collect(value)

    if request is None:
        return ()
    collect(getattr(request, "query_params", None))
    collect(getattr(request, "headers", None))
    collect(getattr(request, "_full_data", None))
    return tuple(value for value in values if value)


def _safe_exception_traceback(exc, request) -> str:
    rendered = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    return sanitize_sensitive_log_text(
        rendered, secrets=_request_sensitive_values(request)
    )


def custom_exception_handler(exc, context):
    """
    Central DRF exception handler producing a consistent JSON error envelope
    across domain errors, validation errors, throttling, and database conflicts.
    """
    request = context.get("request")
    request_id = getattr(request, "request_id", None) or get_current_request_id()

    if isinstance(exc, WiseInvestorError):
        headers = {}
        if isinstance(exc, RateLimitExceededError) and exc.retry_after is not None:
            headers["Retry-After"] = str(exc.retry_after)
        return _build_error_response(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            details=exc.details,
            request_id=request_id,
            headers=headers or None,
        )

    if isinstance(exc, DjangoValidationError):
        details = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        return _build_error_response(
            code="VALIDATION_ERROR",
            message=_extract_error_message(details, "Validation failed."),
            status_code=status.HTTP_400_BAD_REQUEST,
            details=details,
            request_id=request_id,
        )

    if isinstance(exc, IntegrityError):
        logger.error(
            "Database integrity error:\n%s", _safe_exception_traceback(exc, request)
        )
        return _build_error_response(
            code="INTEGRITY_CONFLICT",
            message="The operation conflicts with an existing record or constraint.",
            status_code=status.HTTP_409_CONFLICT,
            request_id=request_id,
        )

    if isinstance(exc, Http404):
        return _build_error_response(
            code="NOT_FOUND",
            message="The requested resource was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            request_id=request_id,
        )

    if isinstance(exc, DjangoPermissionDenied):
        return _build_error_response(
            code="PERMISSION_DENIED",
            message=str(exc) or "You do not have permission to perform this action.",
            status_code=status.HTTP_403_FORBIDDEN,
            request_id=request_id,
        )

    from rest_framework.views import exception_handler as drf_exception_handler

    response = drf_exception_handler(exc, context)
    if response is None:
        logger.error(
            "Unhandled exception during API request:\n%s",
            _safe_exception_traceback(exc, request),
        )
        return _build_error_response(
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            request_id=request_id,
        )

    headers = dict(response.headers) if hasattr(response, "headers") else {}
    if isinstance(exc, Throttled) and exc.wait is not None:
        headers["Retry-After"] = str(int(exc.wait) + 1)

    if isinstance(exc, DRFValidationError):
        code = "VALIDATION_ERROR"
        message = _extract_error_message(response.data, "Request validation failed.")
        details = response.data
    elif isinstance(exc, APIException):
        raw_code = exc.get_codes()
        code = (
            raw_code.upper()
            if isinstance(raw_code, str)
            else exc.default_code.upper()
        )
        message = _extract_error_message(response.data, str(exc.detail))
        details = response.data if isinstance(response.data, (dict, list)) else None
    else:
        code = "API_ERROR"
        message = _extract_error_message(response.data, "Request failed.")
        details = response.data

    return _build_error_response(
        code=code,
        message=message,
        status_code=response.status_code,
        details=details,
        request_id=request_id,
        headers=headers or None,
    )


if __name__ == "__main__":
    import os
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    django.setup()
    sample = custom_exception_handler(ValidationError("Sample validation error."), {})
    print(f"common.exceptions OK (status={sample.status_code}, data={sample.data})")
