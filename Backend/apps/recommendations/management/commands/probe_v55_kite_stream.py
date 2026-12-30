"""Bounded Kite stream verification using the existing organization's local session."""
import datetime as dt
import json
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ...v55 import paper


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--org-id", type=int, required=True)
        parser.add_argument("--token", type=int, required=True, action="append")
        parser.add_argument("--seconds", type=int, default=15)
        parser.add_argument("--compare-last-minute", type=int)

    def handle(self, *, org_id, token, seconds, compare_last_minute, **options):
        if not settings.DEBUG or not 1 <= len(set(token)) <= 5 or not 1 <= seconds <= 90:
            raise CommandError("Probe requires a local development session, up to five tokens and 1–90 seconds")
        if compare_last_minute is not None and not 0 <= compare_last_minute <= 359:
            raise CommandError("Comparison minute must be between 0 and 359")
        start = paper.now().replace(hour=9, minute=15, second=0, microsecond=0)
        if compare_last_minute is not None:
            close_at = start + dt.timedelta(minutes=compare_last_minute + 1)
            if not paper.now() <= close_at <= paper.now() + dt.timedelta(seconds=seconds):
                raise CommandError("Comparison minute must close during the bounded probe")
        try:
            read = paper.connect(org_id, require_scoped=True)
            with read._opening_stream(start, token) as stream:
                began = time.monotonic()
                while time.monotonic() - began < seconds and not stream.stop.is_set():
                    if compare_last_minute is None and stream.connected_once and stream.received_frames:
                        break
                    time.sleep(.1)
                result = {
                    "at": paper.now().isoformat(), "requested_instruments": len(set(token)),
                    "connected": stream.connected_once, "status": stream.status, "error_type": stream.failure_code,
                    "binary_frames": stream.received_frames, "full_ticks": stream.received_ticks,
                    "elapsed_seconds": round(time.monotonic() - began, 3), "comparisons": [],
                }
                if compare_last_minute is not None:
                    for instrument in sorted(set(token)):
                        observed, issue = stream.bars.completed_bars(instrument, compare_last_minute, paper.now())
                        official = paper.candles(read, instrument, start, compare_last_minute + 1).get(start.date(), {})
                        count = compare_last_minute + 1
                        result["comparisons"].append({
                            "instrument": instrument, "stream_minutes": len(observed), "official_minutes": len(official),
                            "exact_match": len(observed) == len(official) == count and observed == official,
                            "stream_issue": issue,
                        })
        except (OSError, RuntimeError, ValueError) as exc:
            raise CommandError("Kite stream probe blocked: " + type(exc).__name__) from None
        self.stdout.write(json.dumps(result, sort_keys=True))
        if not result["connected"] or any(not row["exact_match"] for row in result["comparisons"]):
            raise CommandError("Kite stream verification did not pass")
