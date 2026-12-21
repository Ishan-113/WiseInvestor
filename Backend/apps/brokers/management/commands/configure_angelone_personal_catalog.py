"""Enable one organization's local Angel One personal sign-in; not live orders."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.brokers.apps import DEFAULT_BROKER_CATALOG
from apps.brokers.models import Broker
from apps.organizations.models import Organization


class Command(BaseCommand):
    help = "Enable local personal Angel One sign-in and portfolio for one organization."

    def add_arguments(self, parser):
        parser.add_argument("--organization", required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.SETTINGS_MODULE != "config.settings.dev":
            raise CommandError("Only available in local development.")
        org = Organization.objects.filter(slug=options["organization"], is_active=True).first()
        if org is None:
            raise CommandError("No active organization with that slug.")
        if not options["apply"]:
            self.stdout.write("Dry run; no catalog changes.")
            return
        fields = [
            {"key": "account_alias", "label": "Account alias", "required": False},
            {"key": "broker_client_id", "label": "Angel One client ID", "required": True},
            {"key": "api_key", "label": "SmartAPI app key", "required": True, "is_sensitive": True},
            {"key": "broker_pin", "label": "Broker PIN (not saved)", "required": True, "field_type": "password"},
            {"key": "otp_code", "label": "TOTP code (6 digits)", "required": True,
             "field_type": "password", "help_text": "Enter the current code shown by your authenticator app, not the setup key or QR code."},
        ]
        defaults = next(row for row in DEFAULT_BROKER_CATALOG if row["broker_code"] == "ANGELONE")
        with transaction.atomic():
            row, created = Broker.objects.select_for_update().get_or_create(
                organization=org, broker_code="ANGELONE",
                defaults={k: v for k, v in defaults.items() if k != "broker_code"},
            )
            if (not created and (row.configuration or {}).get("personal_2fa") is not True
                    and (row.is_active or row.user_accounts.exists())):
                raise CommandError("This organization already uses Angel One. Nothing changed.")
            row.configuration = {**(row.configuration or {}), "personal_2fa": True, "setup_fields": fields}
            row.connection_mode = Broker.ConnectionMode.CREDENTIALS
            row.is_active = True
            row.is_public = True
            row.supports_orders = False
            row.tagline = "Connect with your own Angel One SmartAPI app"
            row.description = "Local sign-in and portfolio pilot; live orders unavailable."
            row.save(update_fields=["configuration", "connection_mode", "is_active", "is_public",
                                    "supports_orders", "tagline", "description", "updated_at"])
        self.stdout.write("Local Angel One Connect enabled. Orders remain off.")
