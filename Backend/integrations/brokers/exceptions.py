"""Normalized domain exceptions raised by broker adapters and HTTP clients."""
from rest_framework import status

from common.exceptions import BrokerIntegrationError


class BrokerConfigurationError(BrokerIntegrationError):
    """Raised when required server-side broker configuration is missing or invalid."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "BROKER_NOT_CONFIGURED"
    default_message = "Broker integration is missing required server configuration."


class BrokerSessionExpiredError(BrokerIntegrationError):
    """Raised when the provider rejects an expired, revoked, or invalid access token."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "BROKER_RECONNECT_REQUIRED"
    default_message = "Broker session has expired. Reconnect the account to continue."


class BrokerOperationNotSupportedError(BrokerIntegrationError):
    """Raised when an operation (such as trading) is unsupported or disabled by policy."""

    status_code = status.HTTP_403_FORBIDDEN
    default_code = "BROKER_OPERATION_NOT_SUPPORTED"
    default_message = "This operation is not supported for the selected broker."


class BrokerRateLimitError(BrokerIntegrationError):
    """Raised when the upstream broker API throttles requests (HTTP 429)."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "BROKER_RATE_LIMITED"
    default_message = "Broker rate limit reached. Please retry shortly."
