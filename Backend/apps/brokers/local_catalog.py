"""Shared development-only broker setup; production vendor authorization is unchanged."""
from django.conf import settings


def personal_shoonya_defaults(defaults):
    from integrations.brokers.hosted_login import ShoonyaBrokerAdapter

    if (
        not settings.DEBUG
        or settings.SETTINGS_MODULE != "config.settings.dev"
        or ShoonyaBrokerAdapter.is_configured({})
    ):
        return defaults
    return {
        **defaults,
        "connection_mode": "CREDENTIALS",
        "is_active": True,
        "supports_orders": False,
        "tagline": "Connect with your own Shoonya API app",
        "description": "Use Shoonya-hosted sign-in and your personal API app on this local instance.",
        "configuration": {
            "personal_oauth": True,
            "setup_fields": [
                {"key": "account_alias", "label": "Account alias", "required": False},
                {"key": "broker_client_id", "label": "Shoonya user ID", "required": True},
                {"key": "api_key", "label": "Shoonya API client ID", "required": True, "is_sensitive": True},
                {"key": "api_secret", "label": "Shoonya API secret code", "required": True, "field_type": "password"},
                {"key": "request_token", "label": "One-time authorization code", "required": True,
                 "field_type": "password", "help_text": "After sign-in, copy only the code value from your registered redirect URL."},
            ],
        },
    }


def personal_angelone_defaults(defaults):
    from integrations.brokers.hosted_login import AngelOneBrokerAdapter

    if (not settings.DEBUG or settings.SETTINGS_MODULE != "config.settings.dev"
            or AngelOneBrokerAdapter.is_configured({})):
        return defaults
    return {
        **defaults,
        "connection_mode": "CREDENTIALS", "is_active": True, "is_public": True,
        "supports_orders": False,
        "tagline": "Connect with your own Angel One SmartAPI app",
        "description": "Local sign-in and portfolio pilot; live orders unavailable.",
        "configuration": {
            "personal_2fa": True,
            "setup_fields": [
                {"key": "account_alias", "label": "Account alias", "required": False},
                {"key": "broker_client_id", "label": "Angel One client ID", "required": True},
                {"key": "api_key", "label": "SmartAPI app key", "required": True, "is_sensitive": True},
                {"key": "broker_pin", "label": "Broker PIN (not saved)", "required": True, "field_type": "password"},
                {"key": "otp_code", "label": "TOTP code (6 digits)", "required": True,
                 "field_type": "password", "help_text": "Enter the current code shown by your authenticator app, not the setup key or QR code."},
            ],
        },
    }


def personal_groww_defaults():
    return {
        "broker_code": "GROWW", "broker_name": "Groww",
        "connection_mode": "CREDENTIALS", "is_active": True, "is_public": True,
        "supports_orders": False, "supports_quotes": False, "supports_websocket": False,
        "supports_funds": True, "supports_holdings": True, "supports_positions": True,
        "docs_url": "https://groww.in/trade-api/docs/curl",
        "tagline": "Connect with Groww API details and daily approval",
        "description": "Local portfolio pilot. Live order placement is not available.",
        "configuration": {
            "local_token": True,
            "setup_fields": [
                {"key": "account_alias", "label": "Account alias", "required": False},
                {"key": "broker_client_id", "label": "Groww client ID (UCC)", "required": True},
                {"key": "access_token", "label": "Groww access token", "required": True,
                 "field_type": "password", "help_text": "Generate this on Groww. Do not enter your password."},
            ],
        },
    }


def personal_aliceblue_defaults(defaults):
    return {
        **defaults,
        "connection_mode": "CREDENTIALS",
        "is_active": True,
        "supports_orders": False,
        "configuration": {
            "personal_oauth": True,
            "read_only": True,
            "setup_fields": [
                {"key": "account_alias", "label": "Account alias", "required": False},
                {"key": "broker_client_id", "label": "AliceBlue user ID", "required": True},
                {"key": "api_key", "label": "AliceBlue app code", "required": True, "is_sensitive": True},
                {"key": "api_secret", "label": "AliceBlue API secret", "required": True, "field_type": "password"},
                {"key": "request_token", "label": "One-time authorization code", "required": True,
                 "field_type": "password", "help_text": "Copy authCode from the AliceBlue sign-in return."},
            ],
        },
    }


def organization_broker_defaults(organization):
    from apps.brokers.apps import DEFAULT_BROKER_CATALOG
    from apps.brokers.models import Broker
    from integrations.brokers.hosted_login import HOSTED_ADAPTERS

    # Only an explicitly activated, configured hosted global catalog can be
    # inherited by new tenants. The provider's approval must precede rollout.
    enabled_hosted = set(Broker.objects.filter(
        organization__isnull=True, broker_code__in=HOSTED_ADAPTERS,
        is_active=True, is_public=True,
    ).values_list("broker_code", flat=True))
    defaults = [
        {**row, "is_active": True, "supports_orders": False}
        if row["broker_code"] in enabled_hosted and HOSTED_ADAPTERS[row["broker_code"]].is_configured()
        else row
        for row in DEFAULT_BROKER_CATALOG
    ]
    if (organization.is_platform_org or not settings.DEBUG
            or settings.SETTINGS_MODULE != "config.settings.dev"):
        return defaults
    personal = {"SHOONYA": personal_shoonya_defaults, "ANGELONE": personal_angelone_defaults,
                "ALICEBLUE": personal_aliceblue_defaults}
    return [personal[row["broker_code"]](row) if row["broker_code"] in personal else row
            for row in defaults] + [personal_groww_defaults()]


PERSONAL_MODE_FLAGS = {
    "SHOONYA": "personal_oauth", "ANGELONE": "personal_2fa", "GROWW": "local_token",
    "ALICEBLUE": "personal_oauth",
}
