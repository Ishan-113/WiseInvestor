"""Opt a single local organization into Shoonya personal OAuth."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.brokers.apps import DEFAULT_BROKER_CATALOG
from apps.brokers.models import Broker
from apps.organizations.models import Organization


class Command(BaseCommand):
    help = "Enable the personal Shoonya connect form for one local organization. Does not enable orders."

    def add_arguments(self, parser):
        parser.add_argument("--organization", required=True, help="Organization slug.")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.SETTINGS_MODULE != "config.settings.dev":
            raise CommandError("This command is restricted to local development.")
        org = Organization.objects.filter(slug=options["organization"], is_active=True).first()
        if org is None:
            raise CommandError("No active organization with that slug.")
        if not options["apply"]:
            self.stdout.write(f"{org.slug}: personal Shoonya Connect can be enabled locally; no changes made.")
            return
        defaults = next(row for row in DEFAULT_BROKER_CATALOG if row["broker_code"] == "SHOONYA")
        fields = [
            {"key": "account_alias", "label": "Account alias", "required": False},
            {"key": "broker_client_id", "label": "Shoonya user ID", "required": True},
            {"key": "api_key", "label": "Shoonya API client ID", "required": True, "is_sensitive": True},
            {"key": "api_secret", "label": "Shoonya API secret code", "required": True, "field_type": "password"},
            {"key": "request_token", "label": "One-time authorization code", "required": True, "field_type": "password",
             "help_text": "After sign-in, copy only the code value from your registered redirect URL."},
        ]
        with transaction.atomic():
            row, created = Broker.objects.select_for_update().get_or_create(
                organization=org, broker_code="SHOONYA",
                defaults={k: v for k, v in defaults.items() if k != "broker_code"},
            )
            personal = (row.configuration or {}).get("personal_oauth") is True
            if not created and not personal and (row.is_active or row.user_accounts.exists()):
                raise CommandError("This organization already uses Shoonya. No configuration was replaced.")
            row.connection_mode = Broker.ConnectionMode.CREDENTIALS
            row.configuration = {
                **row.configuration, "personal_oauth": True, "setup_fields": fields,
            }
            row.is_active = True
            if not personal:
                row.supports_orders = False
            row.tagline = "Connect with your own Shoonya API app"
            row.description = "Use Shoonya-hosted sign-in and a personal API app on this local instance."
            row.save(update_fields=["connection_mode", "configuration", "is_active", "supports_orders",
                                     "tagline", "description", "updated_at"])
        self.stdout.write(f"{org.slug}: personal Shoonya Connect is active locally. No order capability was enabled.")
