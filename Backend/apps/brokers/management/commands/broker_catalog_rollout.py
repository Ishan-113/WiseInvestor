"""Inspect or enable a configured hosted broker for login and portfolio only."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.brokers.apps import DEFAULT_BROKER_CATALOG
from apps.brokers.models import Broker
from apps.organizations.models import Organization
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
            # Tenant defaults shadow the global entry. Explicit approved rollout
            # also updates blank, unlinked defaults without replacing customized
            # broker settings, active accounts, or existing integrations.
            for org in Organization.objects.filter(is_active=True, is_platform_org=False):
                tenant, created = Broker.objects.select_for_update().get_or_create(
                    organization=org, broker_code=code, defaults=values,
                )
                if created:
                    continue
                if (tenant.configuration or tenant.user_accounts.exists() or not tenant.is_public
                        or tenant.connection_mode != defaults["connection_mode"]):
                    self.stdout.write(f"{org.slug}: custom/linked configuration preserved.")
                    continue
                if tenant.is_active and tenant.is_configured:
                    # Already in use; don't rewrite an operator's order policy.
                    continue
                for field in fields:
                    setattr(tenant, field, values[field])
                tenant.save(update_fields=[*fields, "updated_at"])
        self.stdout.write(f"{code} connection and portfolio enabled; orders disabled.")
