"""Inspect or enable a configured hosted broker for login and portfolio only."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.brokers.apps import DEFAULT_BROKER_CATALOG
from apps.brokers.models import Broker
from integrations.brokers.hosted_login import HOSTED_ADAPTERS


class Command(BaseCommand):
    help = "Inspect or enable a hosted broker catalog row, without enabling orders."

    def add_arguments(self, parser):
        parser.add_argument("broker", choices=sorted(HOSTED_ADAPTERS))
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        code = options["broker"]
        adapter = HOSTED_ADAPTERS[code]
        configured = adapter.is_configured()
        self.stdout.write(f"{code}: app settings and callback configured: {configured}.")
        if not options["apply"]:
            self.stdout.write("Dry run. No catalog changes.")
            return
        if not configured:
            raise CommandError("Set the broker-approved app settings and exact callback URL first.")
        defaults = next(item for item in DEFAULT_BROKER_CATALOG if item["broker_code"] == code)
        values = {key: value for key, value in defaults.items() if key != "broker_code"}
        values.update(is_active=True, supports_orders=False)
        with transaction.atomic():
            row, _ = Broker.objects.get_or_create(broker_code=code, organization=None, defaults=values)
            fields = ("is_active", "supports_orders", "supports_holdings", "supports_positions", "supports_funds", "description", "tagline")
            for field in fields:
                setattr(row, field, values[field])
            row.save(update_fields=fields)
        self.stdout.write(f"{code} connection and portfolio enabled; orders disabled.")
