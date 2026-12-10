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
        "tagline": "SmartAPI trading, market data and portfolio access",
        "description": "Adapter slot reserved for Angel One SmartAPI.",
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
        "tagline": "Upstox trading and portfolio access",
        "description": "Adapter slot reserved for the Upstox Developer API.",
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
        "broker_code": "DHAN",
        "broker_name": "DhanHQ API",
        "tagline": "Dhan trading, data and portfolio access",
        "description": "Adapter slot reserved for DhanHQ API.",
        "logo_url": "",
        "docs_url": "https://dhanhq.co/docs/v2/",
        "api_base_url": "https://api.dhan.co",
        "login_url": "https://auth.dhan.co",
        "connection_mode": "CREDENTIALS",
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
        "display_order": 50,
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
