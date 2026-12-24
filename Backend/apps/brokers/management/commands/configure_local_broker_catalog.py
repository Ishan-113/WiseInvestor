"""Idempotent local catalog setup for existing organization tenants."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.brokers.local_catalog import PERSONAL_MODE_FLAGS, organization_broker_defaults
from apps.brokers.models import Broker
from apps.organizations.models import Organization


class Command(BaseCommand):
    help = "Preview or apply personal broker onboarding in local organizations, preserving connected accounts and order safeguards."
    broker_code = None

    def add_arguments(self, parser):
        scope = parser.add_mutually_exclusive_group(required=True)
        scope.add_argument("--organization")
        scope.add_argument("--all-organizations", action="store_true")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.SETTINGS_MODULE != "config.settings.dev":
            raise CommandError("This command is restricted to local development.")
        orgs = Organization.objects.filter(is_active=True, is_platform_org=False).order_by("pk")
        if not options["all_organizations"]:
            orgs = orgs.filter(slug=options["organization"])
            if not orgs.exists():
                raise CommandError("No active organization with that slug.")
        changed = 0
        with transaction.atomic():
            for org in orgs:
                for default in organization_broker_defaults(org):
                    code = default["broker_code"]
                    if self.broker_code and code != self.broker_code:
                        continue
                    flag = PERSONAL_MODE_FLAGS.get(code)
                    if not flag or not default.get("configuration", {}).get(flag):
                        continue  # Standard or configured hosted integration.
                    row = Broker.objects.select_for_update().filter(organization=org, broker_code=code).first()
                    if row is not None:
                        if (row.configuration or {}).get(flag) is True:
                            self.stdout.write(f"{org.slug} {code}: existing personal setup preserved.")
                            continue
                        legacy_modes = {Broker.ConnectionMode.OAUTH, Broker.ConnectionMode.REDIRECT}
                        if code == "ALICEBLUE" and not row.is_active:
                            legacy_modes.add(Broker.ConnectionMode.CREDENTIALS)
                        if (row.configuration or row.user_accounts.exists()
                                or row.connection_mode not in legacy_modes
                                or not row.is_public):
                            self.stdout.write(f"{org.slug} {code}: custom/linked configuration preserved.")
                            continue
                    if not options["apply"]:
                        self.stdout.write(f"{org.slug} {code}: personal setup available; dry run.")
                        continue
                    if row is None:
                        Broker.objects.create(organization=org, **default)
                    else:
                        fields = ("connection_mode", "configuration", "is_active", "supports_orders", "tagline", "description")
                        if code == "GROWW":
                            fields += ("supports_quotes", "supports_websocket", "supports_funds", "supports_holdings", "supports_positions", "docs_url")
                        for field in fields:
                            setattr(row, field, default[field])
                        row.save(update_fields=[*fields, "updated_at"])
                    changed += 1
                    self.stdout.write(f"{org.slug} {code}: personal setup enabled; orders remain disabled.")
                if not self.broker_code:
                    # Effective tenant rows win over platform fallback; no credentials are printed.
                    rows = {b.broker_code: b for b in Broker.objects.filter(organization__isnull=True)}
                    rows.update({b.broker_code: b for b in Broker.objects.filter(organization=org)})
                    for code, broker in sorted(rows.items()):
                        self.stdout.write(f"{org.slug} {code}: {broker.effective_connection_mode}, connect={broker.is_available_for_connection}, orders={broker.effective_capabilities['orders']}")
        self.stdout.write(f"Updated {changed} catalog entries. No account or order changes.")
