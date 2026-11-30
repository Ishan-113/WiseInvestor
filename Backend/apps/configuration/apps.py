"""Configuration app configuration and default system settings/disclosure seeding."""
from datetime import date

from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed_defaults(sender, **kwargs):
    from django.db import connection
    from apps.configuration.models import RiskDisclosure, SystemSetting

    tables = set(connection.introspection.table_names())
    if SystemSetting._meta.db_table not in tables or RiskDisclosure._meta.db_table not in tables:
        return

    SystemSetting.objects.get_or_create(
        setting_key="max_recommendation_legs",
        defaults={"setting_value": {"value": 10}},
    )
    SystemSetting.objects.get_or_create(
        setting_key="automated_execution_enabled",
        defaults={"setting_value": {"value": False}},
    )
    RiskDisclosure.objects.get_or_create(
        version="1.0",
        defaults={
            "title": "SEBI Standard Market & F&O Risk Disclosure",
            "content": (
                "Trading in equities, futures, and options involves substantial risk of loss "
                "and is not suitable for every investor. Past performance is not indicative "
                "of future returns."
            ),
            "document_reference": "DISCLOSURE-V1.0",
            "effective_from": date(2026, 1, 1),
            "is_active": True,
        },
    )


class ConfigurationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.configuration"
    verbose_name = "System Settings & Risk Disclosures"

    def ready(self) -> None:
        post_migrate.connect(_seed_defaults, sender=self)
