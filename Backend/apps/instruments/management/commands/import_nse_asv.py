"""Management command to import NSE instruments from the supplied .asv file."""
from django.core.management.base import BaseCommand

from apps.instruments.asv_importer import import_nse_asv_file


class Command(BaseCommand):
    help = "Import NSE Index, Equity, and Futures contract metadata from the supplied .asv file."

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            type=str,
            default=None,
            help="Optional path to an .asv file (defaults to apps/instruments/data/nse_fo_mktlots.asv).",
        )

    def handle(self, *args, **options):
        stats = import_nse_asv_file(options.get("path"))
        self.stdout.write(
            self.style.SUCCESS(
                f"Imported {stats['total_rows']} underlyings "
                f"(created={stats['underlyings_created']}, updated={stats['underlyings_updated']}) "
                f"and {stats['futures_created'] + stats['futures_updated']} futures contracts "
                f"(created={stats['futures_created']}, updated={stats['futures_updated']})."
            )
        )
