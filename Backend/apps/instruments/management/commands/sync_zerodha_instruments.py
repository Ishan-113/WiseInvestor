"""Synchronize the Kite instrument dump using the app-wide authorized session."""
from django.core.management.base import BaseCommand, CommandError

from common.exceptions import BrokerIntegrationError
from apps.instruments.zerodha_sync import sync_zerodha_instruments


class Command(BaseCommand):
    help = "Sync Zerodha Kite instruments into the canonical database master."

    def handle(self, *args, **options):
        try:
            count = sync_zerodha_instruments()
        except BrokerIntegrationError as exc:
            raise CommandError(exc.message) from exc
        self.stdout.write(
            self.style.SUCCESS(f"Synced {count} Zerodha instruments into the master.")
        )
