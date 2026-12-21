"""Make the local Groww access-token pilot visible to one organization."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.brokers.models import Broker
from apps.organizations.models import Organization


class Command(BaseCommand):
    help = "Enable the local Groww token Connect form; portfolio only, no orders."

    def add_arguments(self, parser):
        parser.add_argument("--organization", required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.SETTINGS_MODULE != "config.settings.dev":
            raise CommandError("Only the local development database may be configured.")
        org = Organization.objects.filter(slug=options["organization"], is_active=True).first()
        if org is None:
            raise CommandError("No active organization with that slug.")
        if not options["apply"]:
            self.stdout.write("Dry run. No catalog changes.")
            return
        with transaction.atomic():
            row, created = Broker.objects.select_for_update().get_or_create(
                broker_code="GROWW", organization=org,
                defaults={"broker_name": "Groww", "is_active": False},
            )
            if not created and not (row.configuration or {}).get("local_token") and (
                row.is_active or row.user_accounts.exists()
            ):
                raise CommandError("An existing Groww integration was not changed.")
            row.is_active = row.is_public = True
            row.supports_orders = row.supports_quotes = row.supports_websocket = False
            row.supports_funds = row.supports_holdings = row.supports_positions = True
            row.connection_mode = Broker.ConnectionMode.CREDENTIALS
            row.docs_url = "https://groww.in/trade-api/docs/curl"
            row.tagline = "Connect with a Groww Trading API access token"
            row.description = "Local portfolio pilot. Live order placement is not available."
            row.configuration = {
                **(row.configuration or {}),
                "local_token": True,
                "setup_fields": [
                    {"key": "account_alias", "label": "Account alias", "required": False},
                    {"key": "broker_client_id", "label": "Groww client ID (UCC)", "required": True},
                    {"key": "access_token", "label": "Groww access token", "required": True,
                     "field_type": "password", "help_text": "Generate this on Groww. Do not enter your password."},
                ],
            }
            row.save()
        self.stdout.write("Local Groww Connect enabled. No orders enabled.")
