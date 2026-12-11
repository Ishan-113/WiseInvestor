"""Read-only diagnostics command verifying Zerodha live-connection readiness."""
from __future__ import annotations

from urllib.parse import urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse

from apps.brokers.models import Broker
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.brokers.rate_limit import describe_cache_enforcement
from integrations.brokers.zerodha import ZerodhaBrokerAdapter


class Command(BaseCommand):
    """Inspect settings, routes, rate-limiter backend, and catalog state."""

    help = (
        "Read-only check of WiseInvestor Zerodha Kite Connect v3 readiness "
        "(config, routes, shared rate limiter, capabilities, and catalog state)."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--strict",
            action="store_true",
            help="Exit with non-zero status if ZERODHA is not fully configured or catalog needs activation.",
        )

    def handle(self, *args, **options) -> None:
        strict = bool(options.get("strict"))
        config_valid, issues = ZerodhaBrokerAdapter.validate_configuration()
        resolved = ZerodhaBrokerAdapter._resolve_server_config()
        caps = ZerodhaBrokerAdapter.get_capabilities()
        cache_info = describe_cache_enforcement()

        callback_path = reverse("brokers:broker-callback")
        relay_path = reverse("brokers:broker-callback-relay")

        self.stdout.write("=== Zerodha Kite Connect v3 Readiness Report (Read-Only) ===")
        self.stdout.write("Credential mode: PER-USER (each user configures own Kite Connect API Key/Secret)")
        self.stdout.write(f"DEBUG mode: {bool(getattr(settings, 'DEBUG', False))}")
        self.stdout.write(f"API base URL: {resolved['api_base_url']}")
        self.stdout.write(f"Login URL: {resolved['login_url']}")
        self.stdout.write(f"Timeout seconds: {resolved['timeout_seconds']}")
        self.stdout.write(f"Rate limit RPS: {resolved['rate_limit_rps']}")
        configured_callback = resolved["redirect_url"] or (
            f"{resolved['public_base_url']}{relay_path}"
            if resolved["public_base_url"]
            else ""
        )
        self.stdout.write(
            f"Redirect URL configured: {'YES' if bool(configured_callback) else 'NO'}"
        )
        if configured_callback:
            parts = urlsplit(configured_callback)
            self.stdout.write(
                f"Redirect URL target: {parts.scheme}://{parts.netloc}{parts.path or ''}"
            )
        self.stdout.write(f"Authenticated callback route: POST/GET {callback_path}")
        self.stdout.write(f"Browser HTML relay route: GET {relay_path}")
        self.stdout.write(
            f"Cache backend: {cache_info['cache_backend']} "
            f"(distributed={cache_info['is_distributed']} — {cache_info['enforcement_scope']})"
        )
        self.stdout.write(
            "Capabilities: "
            f"auth={caps.authentication}, profile={caps.profile}, funds={caps.funds}, "
            f"holdings={caps.holdings}, positions={caps.positions}, "
            f"orders={caps.orders}, quotes={caps.quotes}, websocket={caps.websocket}"
        )

        if issues:
            self.stdout.write(self.style.WARNING("Configuration issues:"))
            for issue in issues:
                self.stdout.write(f"  - {issue}")
        else:
            self.stdout.write(self.style.SUCCESS("Configuration valid: YES (per-user credential model)"))

        zerodha_globals = Broker.objects.filter(
            broker_code__iexact="ZERODHA", organization__isnull=True
        ).order_by("id")
        zerodha_count = zerodha_globals.count()
        zerodha_row = zerodha_globals.first()
        mock_row = Broker.objects.filter(
            broker_code__iexact="MOCK", organization__isnull=True
        ).first()
        future_active = list(
            Broker.objects.filter(
                broker_code__in=["ANGELONE", "UPSTOX", "DHAN"], is_active=True
            ).values_list("broker_code", flat=True)
        )

        catalog_issues: list[str] = []
        if zerodha_count == 0:
            catalog_issues.append("No global ZERODHA catalog row found in database.")
        elif zerodha_count > 1:
            catalog_issues.append(
                f"Duplicate global ZERODHA catalog rows detected (count={zerodha_count})."
            )
        else:
            assert zerodha_row is not None
            self.stdout.write(
                f"DB ZERODHA row id={zerodha_row.id}: is_active={zerodha_row.is_active}, "
                f"is_public={zerodha_row.is_public}, supports_orders={zerodha_row.supports_orders}, "
                f"adapter_registered={BrokerAdapterFactory.is_registered('ZERODHA')}"
            )
            if not zerodha_row.is_active:
                catalog_issues.append(
                    "Global ZERODHA catalog row exists with is_active=False "
                    "(run `manage.py activate_zerodha_catalog --apply` when ready)."
                )
            if zerodha_row.supports_orders:
                catalog_issues.append(
                    "Global ZERODHA catalog row unexpectedly has supports_orders=True."
                )

        if mock_row is None or not mock_row.is_active:
            catalog_issues.append("Global MOCK sandbox broker row is missing or inactive.")
        else:
            self.stdout.write(
                f"DB MOCK row id={mock_row.id}: is_active={mock_row.is_active}, "
                f"supports_orders={mock_row.supports_orders}"
            )

        if future_active:
            catalog_issues.append(
                f"Unimplemented future brokers unexpectedly active: {', '.join(future_active)}"
            )

        if catalog_issues:
            self.stdout.write(self.style.WARNING("Catalog findings:"))
            for item in catalog_issues:
                self.stdout.write(f"  - {item}")
        else:
            self.stdout.write(self.style.SUCCESS("Catalog state: OK"))

        if strict and (issues or catalog_issues):
            raise CommandError(
                "Zerodha readiness check failed in --strict mode. Review warnings above."
            )
