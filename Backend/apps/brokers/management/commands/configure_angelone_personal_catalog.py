"""Compatibility entry point for the shared local broker catalog."""
from apps.brokers.management.commands.configure_local_broker_catalog import Command as LocalCatalogCommand


class Command(LocalCatalogCommand):
    broker_code = "ANGELONE"
