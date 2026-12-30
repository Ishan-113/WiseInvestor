from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import resolve, reverse

from apps.accounts.models import Role
from apps.marketdata.local_kite_quotes import active_local_kite_session
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.v55 import paper
from apps.recommendations.v55.scheduler import trading_day
from apps.recommendations.v55_nifty.models import NiftyPaperSession
from apps.recommendations.v55_nifty.portal import NiftyPaperDesk


class Command(BaseCommand):
    help = "Read-only preflight for a local next-opening V55 Nifty PAPER capture."

    def add_arguments(self, parser):
        parser.add_argument("organization_slug")

    def handle(self, organization_slug, **options):
        now = paper.now()
        if not settings.DEBUG:
            raise CommandError("Refusing non-development settings; no live or production launch.")
        database = settings.DATABASES["default"]
        root = Path(settings.BASE_DIR).resolve()
        filename = database["NAME"]
        if database["ENGINE"] != "django.db.backends.sqlite3" or filename == ":memory:":
            raise CommandError("A persistent local SQLite database is required; shared database services are refused.")
        database_path = Path(filename)
        database_path = (database_path if database_path.is_absolute() else root / database_path).resolve()
        try:
            database_path.relative_to(root)
        except ValueError:
            raise CommandError("The local SQLite database must stay inside this Backend directory.") from None
        if not trading_day(now.date(), automatic=True) or paper.offset(now) >= 15:
            raise CommandError("Opening selection window has elapsed or is not an NSE session; use the next session.")
        organization = Organization.objects.filter(slug=organization_slug, is_active=True).first()
        if organization is None:
            raise CommandError("Active organization not found.")
        if not OrganizationMembership.objects.filter(
            organization=organization, is_active=True,
            role__role_name=Role.RoleName.RESEARCH_ANALYST,
            user__is_active=True, user__is_verified=True,
        ).exists():
            raise CommandError("No active verified research analyst membership exists for this organization.")
        login = active_local_kite_session()
        if login is None or login[2] != organization.pk:
            raise CommandError("A fresh local Kite market-data session scoped to this organization is required.")
        connection.ensure_connection()
        if MigrationExecutor(connection).migration_plan([("recommendations", "0014_nifty_paper_session")]):
            raise CommandError("The Nifty paper migration is pending; apply it in the local development database before opening.")
        if NiftyPaperSession.objects.filter(organization=organization, day=now.date(), active=True).exists():
            raise CommandError("An active Nifty paper session already exists; do not launch a duplicate.")
        path = reverse("org_portal:nifty_paper", kwargs={"organization_slug": organization_slug})
        if resolve(path).func.view_class is not NiftyPaperDesk:
            raise CommandError("Nifty workspace route did not resolve to the private paper desk.")
        if settings.FEATURE_FLAGS.get("AUTOMATED_EXECUTION_ENABLED", False):
            raise CommandError("Automated execution is enabled; paper-only preflight refused.")
        if getattr(settings, "V55_AUTO_SCAN_ENABLED", False):
            raise CommandError("The existing equity auto-scan must be disabled in this local process.")
        self.stdout.write(self.style.SUCCESS("V55 Nifty PAPER preflight passed."))
        self.stdout.write(f"Organization: {organization.slug} (local SQLite, scoped Kite login present; token not displayed)")
        self.stdout.write(f"Private desk: http://127.0.0.1:8767{path}")
        self.stdout.write("No provider request or database write made. At the open, the desk reads the current NFO master and selects six contracts from the first valid spot quote.")
        self.stdout.write("Existing equity auto-scan and automated execution are disabled; Nifty actions are Start, Observe and Stop only.")
        self.stdout.write("Keep the authenticated desk tab open for its 13-second paper polling cycle.")
