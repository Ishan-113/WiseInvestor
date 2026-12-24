"""Import one private observer session; optional bounded read-only source watch."""
from datetime import date, time
from zoneinfo import ZoneInfo
from pathlib import Path
from time import sleep
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from apps.recommendations.strategy_models import StrategyDefinition
from apps.recommendations.options_radar.engine import CODE
from apps.recommendations.options_radar.paper_report import ingest

class Command(BaseCommand):
    help="Persist private local Radar research aggregates without publishing signals."
    def add_arguments(self, parser):
        parser.add_argument("--organization", required=True)
        parser.add_argument("--day", required=True)
        parser.add_argument("--summary", required=True)
        parser.add_argument("--log", required=True)
        parser.add_argument("--watch", action="store_true")
        parser.add_argument("--prior-summary")
        parser.add_argument("--prior-log")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Private paper reporting is local development only.")
        day=date.fromisoformat(options["day"])
        summary=Path(options["summary"]).resolve()
        log=Path(options["log"]).resolve()
        if summary.parent!=log.parent or summary.suffix!=".json" or log.suffix!=".jsonl":
            raise CommandError("Provide the matching observer summary and ledger.")
        prior_files = None
        if options["prior_summary"] or options["prior_log"]:
            if not options["prior_summary"] or not options["prior_log"]:
                raise CommandError("Both prior files are required.")
            prior_files = (Path(options["prior_summary"]).resolve(), Path(options["prior_log"]).resolve())
            if prior_files[0].parent != prior_files[1].parent or prior_files[0].suffix != ".json" or prior_files[1].suffix != ".jsonl":
                raise CommandError("Provide the matching prior observer files.")
        strategy=StrategyDefinition.objects.filter(organization__slug=options["organization"],code=CODE).first()
        if not strategy:
            raise CommandError("Radar is not registered in this organization.")
        while True:
            try:
                row,changed=ingest(strategy,day,summary,log,prior_files=prior_files)
                if changed:
                    self.stdout.write(f"Imported {row.observed_at.isoformat()} scans={row.summary['scans']} entries={row.summary['simulated_entries']}")
                if not options["watch"] or row.summary["status"] in ("finished","unresolved_paper_position","error","blocked"):
                    return
            except (OSError, ValueError) as exc:
                if not options["watch"]:
                    raise CommandError("Observer report could not be read.") from exc
                self.stderr.write("Observer summary unavailable; retrying.")
            current=timezone.localtime(timezone.now(), ZoneInfo("Asia/Kolkata"))
            if current.date()!=day or current.time()>=time(15,34):
                return
            sleep(30)
