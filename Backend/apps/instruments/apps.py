"""Instruments app configuration and canonical exchange seeding."""
from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed_default_exchanges(sender, **kwargs):
    from django.db import connection
    from apps.instruments.models import Exchange

    if Exchange._meta.db_table not in connection.introspection.table_names():
        return

    for code, name in (
        ("NSE", "National Stock Exchange of India"),
        ("BSE", "Bombay Stock Exchange"),
        ("NFO", "NSE Futures & Options"),
    ):
        Exchange.objects.get_or_create(
            exchange_code=code,
            defaults={"exchange_name": name, "is_active": True},
        )


class InstrumentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.instruments"
    verbose_name = "Exchanges & Instruments"

    def ready(self) -> None:
        post_migrate.connect(_seed_default_exchanges, sender=self)
