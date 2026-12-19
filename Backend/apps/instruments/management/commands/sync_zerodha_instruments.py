"""Synchronize the Kite instrument dump using the app-wide authorized session."""
import requests
from django.core.management.base import BaseCommand, CommandError

from apps.instruments.zerodha_sync import sync_zerodha_derivatives, sync_zerodha_instruments
from apps.marketdata import local_kite_quotes
from common.exceptions import BrokerIntegrationError
from integrations.brokers.zerodha_client import ZerodhaKiteClient


class Command(BaseCommand):
    help = "Sync Zerodha Kite instruments into the canonical database master."

    def add_arguments(self, parser):
        parser.add_argument(
            "--local-nfo", action="store_true",
            help="Sync NSE futures/options only using the saved local development Kite session.",
        )

    def handle(self, *args, **options):
        try:
            if options["local_nfo"]:
                credentials = local_kite_quotes.read_local_kite_session()
                if credentials is None:
                    raise CommandError("No valid local Kite session. Sign in again before syncing NSE derivatives.")
                key, token = credentials
                with requests.Session() as session:
                    session.trust_env = False
                    csv_text = ZerodhaKiteClient(
                        api_key=key, session=session, timeout_seconds=30
                    ).get_instruments(access_token=token, nfo_only=True)
                count = sync_zerodha_derivatives(csv_text)
            else:
                count = sync_zerodha_instruments()
        except BrokerIntegrationError as exc:
            raise CommandError(exc.message) from exc
        self.stdout.write(
            self.style.SUCCESS(f"Synced {count} Zerodha instruments into the master.")
        )
