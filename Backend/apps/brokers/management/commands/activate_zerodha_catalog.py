"""Safely inspect or activate the read-only global ZERODHA broker catalog entry."""
from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.brokers.apps import DEFAULT_BROKER_CATALOG
from apps.brokers.models import Broker


def _zerodha_defaults() -> dict:
    for entry in DEFAULT_BROKER_CATALOG:
        if entry["broker_code"] == "ZERODHA":
            return {k: v for k, v in entry.items() if k != "broker_code"}
    raise RuntimeError("ZERODHA definition missing from DEFAULT_BROKER_CATALOG.")


class Command(BaseCommand):
    """Dry-run by default; activates/repairs global ZERODHA read-only row with --apply."""

    help = (
        "Ensure exactly one read-only global ZERODHA broker catalog row exists and is active "
        "(dry-run by default; pass --apply to write changes)."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Persist catalog changes to the database. Without --apply, performs a dry run only.",
        )

    def handle(self, *args, **options) -> None:
        apply_changes = bool(options.get("apply"))
        defaults = _zerodha_defaults()

        existing = list(
            Broker.objects.filter(
                broker_code__iexact="ZERODHA", organization__isnull=True
            ).order_by("id")
        )
        if len(existing) > 1:
            ids = ", ".join(str(b.id) for b in existing)
            raise CommandError(
                f"Refusing to modify catalog: multiple global ZERODHA rows exist (ids: {ids})."
            )

        if not existing:
            self.stdout.write(
                "Action planned: CREATE global ZERODHA catalog entry "
                "(is_active=True, is_public=True, supports_orders=False, read_only=True)."
            )
            if not apply_changes:
                self.stdout.write("Dry-run complete. Re-run with --apply to persist.")
                return
            with transaction.atomic():
                row = Broker.objects.create(
                    organization=None,
                    broker_code="ZERODHA",
                    **defaults,
                )
            self.stdout.write(
                self.style.SUCCESS(f"Created global ZERODHA catalog row (id={row.id}).")
            )
            return

        row = existing[0]
        changed_fields: list[str] = []
        desired = {
            "broker_code": "ZERODHA",
            "broker_name": defaults["broker_name"],
            "connection_mode": defaults["connection_mode"],
            "api_base_url": defaults["api_base_url"],
            "login_url": defaults["login_url"],
            "is_active": True,
            "is_public": True,
            "supports_orders": False,
            "supports_quotes": False,
            "supports_websocket": False,
            "supports_funds": True,
            "supports_holdings": True,
            "supports_positions": True,
        }
        for field, target_val in desired.items():
            if getattr(row, field) != target_val:
                changed_fields.append(field)
                setattr(row, field, target_val)

        cfg = dict(row.configuration or {})
        if cfg.get("read_only") is not True or "token_validity_hours" not in cfg:
            cfg["token_validity_hours"] = cfg.get("token_validity_hours", 24)
            cfg["read_only"] = True
            row.configuration = cfg
            changed_fields.append("configuration")

        if not changed_fields:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Global ZERODHA catalog row (id={row.id}) is already clean and active."
                )
            )
            return

        self.stdout.write(
            f"Action planned: UPDATE global ZERODHA row id={row.id} fields: {', '.join(changed_fields)}"
        )
        if not apply_changes:
            self.stdout.write("Dry-run complete. Re-run with --apply to persist.")
            return

        with transaction.atomic():
            row.save(update_fields=[*changed_fields, "updated_at"])
        self.stdout.write(
            self.style.SUCCESS(f"Updated global ZERODHA catalog row (id={row.id}).")
        )
