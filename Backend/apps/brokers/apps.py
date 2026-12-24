"""Brokers app configuration and default broker catalog seeding."""
from django.apps import AppConfig
from django.db.models.signals import post_migrate

DEFAULT_BROKER_CATALOG = [
    {
        "broker_code": "MOCK",
        "broker_name": "Mock Sandbox Broker",
        "tagline": "Local simulation for connection, sync, and order testing",
        "description": (
            "Stateful in-memory sandbox used by development and automated tests. "
            "No external broker API is contacted and no real money moves."
        ),
        "logo_url": "",
        "docs_url": "",
        "api_base_url": "https://sandbox.wiseinvestor.local/mock-broker",
        "login_url": "",
        "connection_mode": "DEMO",
        "supported_exchanges": ["NSE", "BSE", "NFO"],
        "supported_products": ["CNC", "MIS", "NRML"],
        "is_active": True,
        "is_public": True,
        "supports_orders": True,
        "supports_quotes": True,
        "supports_websocket": False,
        "supports_funds": True,
        "supports_holdings": True,
        "supports_positions": True,
        "display_order": 10,
        "configuration": {"default_simulation_mode": "COMPLETE", "partial_fill_ratio": 0.5},
    },
    {
        "broker_code": "ZERODHA",
        "broker_name": "Zerodha Kite Connect",
        "tagline": "Portfolio holdings, positions & margins via Kite Connect v3 (Read-only)",
        "description": (
            "Kite Connect v3 integration scoped strictly to authentication and "
            "read-only portfolio, holdings, positions, and margin retrieval. "
            "Order placement is disabled."
        ),
        "logo_url": "",
        "docs_url": "https://kite.trade/docs/connect/v3/",
        "api_base_url": "https://api.kite.trade",
        "login_url": "https://kite.zerodha.com/connect/login",
        "connection_mode": "OAUTH",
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
        "display_order": 20,
        "configuration": {"token_validity_hours": 24, "read_only": True},
    },
    {
        "broker_code": "ANGELONE",
        "broker_name": "Angel One SmartAPI",
        "tagline": "SmartAPI login and portfolio sync",
        "description": "Sign in on Angel One. Order access requires operator and broker approval.",
        "logo_url": "",
        "docs_url": "https://smartapi.angelone.in/docs",
        "api_base_url": "https://apiconnect.angelone.in",
        "login_url": "https://smartapi.angelone.in/publisher-login",
        "connection_mode": "REDIRECT",
        "supported_exchanges": ["NSE", "BSE", "NFO", "BFO", "MCX"],
        "supported_products": ["CNC", "MIS", "NRML"],
        "is_active": False,
        "is_public": True,
        "supports_orders": True,
        "supports_quotes": True,
        "supports_websocket": True,
        "supports_funds": True,
        "supports_holdings": True,
        "supports_positions": True,
        "display_order": 30,
        "configuration": {},
    },
    {
        "broker_code": "UPSTOX",
        "broker_name": "Upstox Developer API",
        "tagline": "Upstox login and portfolio sync",
        "description": "Sign in on Upstox. Order access requires operator and broker approval.",
        "logo_url": "",
        "docs_url": "https://upstox.com/developer/api-documentation/",
        "api_base_url": "https://api.upstox.com/v2",
        "login_url": "https://api.upstox.com/v2/login/authorization/dialog",
        "connection_mode": "OAUTH",
        "supported_exchanges": ["NSE", "BSE", "NFO", "BFO", "MCX"],
        "supported_products": ["CNC", "MIS", "NRML"],
        "is_active": False,
        "is_public": True,
        "supports_orders": True,
        "supports_quotes": True,
        "supports_websocket": True,
        "supports_funds": True,
        "supports_holdings": True,
        "supports_positions": True,
        "display_order": 40,
        "configuration": {},
    },
    {
        "broker_code": "SHOONYA",
        "broker_name": "Shoonya",
        "tagline": "Shoonya vendor OAuth and portfolio sync",
        "description": "Sign in on Shoonya. Order access requires operator and broker approval.",
        "logo_url": "",
        "docs_url": "https://shoonya.com/api-documentation/",
        "api_base_url": "https://api.shoonya.com",
        "login_url": "https://api.shoonya.com/OAuthlogin/authorize/oauth",
        "connection_mode": "OAUTH",
        "supported_exchanges": ["NSE", "BSE", "NFO", "BFO", "CDS", "MCX"],
        "supported_products": ["CNC", "MIS", "NRML"],
        "is_active": False,
        "is_public": True,
        "supports_orders": True,
        "supports_quotes": False,
        "supports_websocket": False,
        "supports_funds": True,
        "supports_holdings": True,
        "supports_positions": True,
        "display_order": 50,
        "configuration": {},
    },
    {
        "broker_code": "DHAN",
        "broker_name": "DhanHQ API",
        "tagline": "Portfolio holdings, positions & margins via DhanHQ v2 (Read-only)",
        "description": (
            "DhanHQ v2 integration using per-user Dhan Client ID and 24-hour "
            "Access Token for read-only portfolio, holdings, positions, and "
            "margin retrieval. Order placement is disabled."
        ),
        "logo_url": "",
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
    },
    {
        "broker_code": "ALICEBLUE",
        "broker_name": "AliceBlue ANT",
        "tagline": "Personal ANT OAuth (local, read-only)",
        "description": "Individual login and read-only portfolio; order access is disabled.",
        "logo_url": "",
        "docs_url": "https://ant.aliceblueonline.com/productdocumentation/Authentication/",
        "api_base_url": "https://a3.aliceblueonline.com",
        "login_url": "https://ant.aliceblueonline.com/",
        "connection_mode": "CREDENTIALS",
        "supported_exchanges": ["NSE", "BSE", "NFO", "CDS", "MCX"],
        "supported_products": ["CNC", "MIS", "NRML"],
        "is_active": False,
        "is_public": True,
        "supports_orders": False,
        "supports_quotes": False,
        "supports_websocket": False,
        "supports_funds": True,
        "supports_holdings": True,
        "supports_positions": True,
        "display_order": 60,
        "configuration": {},
    },
]


def _seed_default_brokers(sender, **kwargs):
    from django.db import connection
    from apps.brokers.models import Broker

    if Broker._meta.db_table not in connection.introspection.table_names():
        return

    for item in DEFAULT_BROKER_CATALOG:
        code = item["broker_code"]
        if not Broker.objects.filter(broker_code=code, organization__isnull=True).exists():
            Broker.objects.create(organization=None, **item)


class BrokersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.brokers"
    verbose_name = "Broker Management"

    def ready(self) -> None:
        post_migrate.connect(_seed_default_brokers, sender=self)
