"""Opt in one local organization to AliceBlue individual OAuth, read only."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.brokers.apps import DEFAULT_BROKER_CATALOG
from apps.brokers.models import Broker
from apps.organizations.models import Organization


class Command(BaseCommand):
    help = "Enable AliceBlue personal setup in a local organization; never enable orders."

    def add_arguments(self, parser):
        parser.add_argument("--organization", required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.SETTINGS_MODULE != "config.settings.dev":
            raise CommandError("Local development only.")
        org = Organization.objects.filter(slug=options["organization"], is_active=True).first()
        if not org:
            raise CommandError("No active organization.")
        if not options["apply"]:
            self.stdout.write(f"{org.slug}: AliceBlue read-only pilot can be enabled; no changes made.")
            return
        defaults = next(row for row in DEFAULT_BROKER_CATALOG if row["broker_code"] == "ALICEBLUE")
        fields = [
            {"key":"account_alias","label":"Account alias","required":False},
            {"key":"broker_client_id","label":"AliceBlue user ID","required":True},
            {"key":"api_key","label":"AliceBlue app code","required":True,"is_sensitive":True},
            {"key":"api_secret","label":"AliceBlue API secret","required":True,"field_type":"password"},
            {"key":"request_token","label":"One-time authorization code","required":True,"field_type":"password",
             "help_text":"Copy authCode from the AliceBlue sign-in return."},
        ]
        with transaction.atomic():
            row,created = Broker.objects.select_for_update().get_or_create(organization=org,broker_code="ALICEBLUE",
                defaults={k:v for k,v in defaults.items() if k!="broker_code"})
            if not created and not (row.configuration or {}).get("personal_oauth") and (row.is_active or row.user_accounts.exists()):
                raise CommandError("Existing AliceBlue configuration was not replaced.")
            row.connection_mode = Broker.ConnectionMode.CREDENTIALS
            row.configuration = {**row.configuration,"personal_oauth":True,"setup_fields":fields,"read_only":True}
            row.is_active = True
            row.supports_orders = False
            row.save(update_fields=["connection_mode","configuration","is_active","supports_orders","updated_at"])
        self.stdout.write(f"{org.slug}: AliceBlue personal Connect active; no order capability.")
