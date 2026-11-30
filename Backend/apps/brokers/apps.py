"""Brokers app configuration and default broker catalog seeding."""
from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed_default_brokers(sender, **kwargs):
    from django.db import connection
    from apps.brokers.models import Broker

    if Broker._meta.db_table not in connection.introspection.table_names():
        return

    defaults = [
        {
            "broker_code": "MOCK",
            "broker_name": "Mock Sandbox Broker",
            "api_base_url": "https://sandbox.wiseinvestor.local/mock-broker",
            "login_url": "https://sandbox.wiseinvestor.local/mock-broker/login",
            "is_active": True,
            "supports_orders": True,
            "supports_quotes": True,
            "supports_websocket": False,
            "configuration": {"default_simulation_mode": "COMPLETE", "partial_fill_ratio": 0.5},
        },
        {
            "broker_code": "ZERODHA",
            "broker_name": "Zerodha Kite Connect",
            "api_base_url": "https://api.kite.trade",
            "login_url": "https://kite.zerodha.com/connect/login",
            "is_active": False,
            "supports_orders": True,
            "supports_quotes": True,
            "supports_websocket": True,
            "configuration": {"token_validity_hours": 24},
        },
        {
            "broker_code": "ANGELONE",
            "broker_name": "Angel One SmartAPI",
            "api_base_url": "https://apiconnect.angelone.in",
            "login_url": "https://smartapi.angelone.in/publisher-login",
            "is_active": False,
            "supports_orders": True,
            "supports_quotes": True,
            "supports_websocket": True,
            "configuration": {},
        },
        {
            "broker_code": "UPSTOX",
            "broker_name": "Upstox Developer API",
            "api_base_url": "https://api.upstox.com/v2",
            "login_url": "https://api.upstox.com/v2/login/authorization/dialog",
            "is_active": False,
            "supports_orders": True,
            "supports_quotes": True,
            "supports_websocket": True,
            "configuration": {},
        },
        {
            "broker_code": "DHAN",
            "broker_name": "DhanHQ API",
            "api_base_url": "https://api.dhan.co",
            "login_url": "https://auth.dhan.co",
            "is_active": False,
            "supports_orders": True,
            "supports_quotes": True,
            "supports_websocket": True,
            "configuration": {},
        },
    ]
    for item in defaults:
        code = item["broker_code"]
        Broker.objects.get_or_create(broker_code=code, defaults=item)


class BrokersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.brokers"
    verbose_name = "Broker Management"

    def ready(self) -> None:
        post_migrate.connect(_seed_default_brokers, sender=self)
