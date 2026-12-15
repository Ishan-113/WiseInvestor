"""Activate global DHAN catalog entry with read-only DhanHQ v2 defaults."""
from django.db import migrations


DHAN_CATALOG_DEFAULTS = {
    "broker_name": "DhanHQ API",
    "tagline": "Portfolio holdings, positions & margins via DhanHQ v2 (Read-only)",
    "description": (
        "DhanHQ v2 integration using per-user Dhan Client ID and 24-hour "
        "Access Token for read-only portfolio, holdings, positions, and "
        "margin retrieval. Order placement is disabled."
    ),
    "docs_url": "https://dhanhq.co/docs/v2/",
    "api_base_url": "https://api.dhan.co",
    "login_url": "https://auth.dhan.co",
    "connection_mode": "CREDENTIALS",
    "supported_exchanges": ["NSE", "BSE", "NFO", "BFO", "CDS", "MCX"],
    "supported_products": ["CNC", "MIS", "NRML"],
    "is_active": True,
    "is_public": True,
    "supports_orders": False,
    "supports_quotes": False,
    "supports_websocket": False,
    "supports_funds": True,
    "supports_holdings": True,
    "supports_positions": True,
    "display_order": 25,
    "configuration": {
        "token_validity_hours": 24,
        "read_only": True,
        "setup_fields": [
            {
                "key": "account_alias",
                "label": "Account Alias",
                "field_type": "text",
                "is_sensitive": False,
                "required": False,
                "placeholder": "e.g. Dhan Primary",
                "help_text": "Friendly label shown in your WiseInvestor account list.",
            },
            {
                "key": "broker_client_id",
                "label": "Dhan Client ID",
                "field_type": "text",
                "is_sensitive": False,
                "required": True,
                "placeholder": "e.g. 1000000001",
                "help_text": "Your numeric Dhan Client ID from web.dhan.co -> My Profile.",
            },
            {
                "key": "access_token",
                "label": "Dhan Access Token (24h)",
                "field_type": "password",
                "is_sensitive": True,
                "required": True,
                "placeholder": "Paste JWT access token",
                "help_text": "Generate a 24-hour Access Token from web.dhan.co -> My Profile -> DhanHQ Trading APIs.",
            },
        ],
    },
}


def activate_dhan_catalog(apps, schema_editor):
    Broker = apps.get_model("brokers", "Broker")
    Broker.objects.update_or_create(
        broker_code="DHAN",
        organization=None,
        defaults=DHAN_CATALOG_DEFAULTS,
    )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("brokers", "0005_userbrokeraccount_api_key_encrypted_and_more"),
    ]

    operations = [
        migrations.RunPython(activate_dhan_catalog, noop_reverse),
    ]
