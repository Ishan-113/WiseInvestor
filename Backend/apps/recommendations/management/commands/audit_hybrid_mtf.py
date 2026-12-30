"""Audit a mapped Hybrid universe or explicitly recover bounded after-hours gaps."""
from collections import Counter
from datetime import date, time
from hashlib import sha256
import json
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
import requests

from apps.recommendations.hybrid_v55 import features, mtf_cache, mtf_recovery
from apps.recommendations.hybrid_v55.sessions import historical_sessions
from apps.recommendations.v55 import paper


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--universe", type=Path, required=True)
        parser.add_argument("--day", type=date.fromisoformat, required=True)
        parser.add_argument("--symbol", action="append")
        parser.add_argument("--org-id", type=int)
        parser.add_argument("--recover-requests", type=int, default=0)

    def handle(self, *, universe, day, symbol, org_id, recover_requests, **options):
        try:
            blob = universe.read_bytes()
            master = json.loads(blob, object_pairs_hook=features._unique_keys)
            mapped = master["mapped"]
            listing = {s: date.fromisoformat(d) for s, d in master["listing_dates"].items()}
            sessions = historical_sessions(day)
        except (AttributeError, OSError, KeyError, TypeError, ValueError) as exc:
            raise CommandError("A verified dated NSE listing and Kite mapping input is required") from exc
        if (not isinstance(mapped, dict) or not mapped or mapped.keys() != listing.keys()
                or any(type(t) is not int or t <= 0 for t in mapped.values())
                or len(set(mapped.values())) != len(mapped) or master.get("missing_from_kite")):
            raise CommandError("Universe contains missing listing dates, mappings, or duplicate tokens")
        selected = sorted(set(symbol or mapped))
        if not set(selected) <= mapped.keys() or recover_requests < 0:
            raise CommandError("Specify mapped symbols and a nonnegative recovery request budget")
        pinned = None
        reader = None
        lock = None
        if recover_requests:
            from apps.marketdata.local_kite_quotes import active_local_kite_session
            from apps.recommendations.hybrid_v55.forward import root
            from apps.recommendations.v55.portal import paper_monitoring_active

            if not org_id or org_id <= 0:
                raise CommandError("After-hours recovery requires an explicit organization")
            pinned = active_local_kite_session()

            def guard():
                now = paper.now()
                if now.time() < time(16, 0) or paper_monitoring_active() or any(root().glob(f"*/{now.date()}.lock")):
                    raise CommandError("Recovery is deferred until after 16:00 IST and both scanners have released their locks")
                if not pinned or pinned[2] != org_id or pinned != active_local_kite_session():
                    raise CommandError("Recovery requires the same organization's current scoped Kite session")

            guard()
            reader = paper.connect(org_id, require_scoped=True)
            lock_path = features.cache_root() / ".mtf-recovery.lock"
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                lock = lock_path.open("x", encoding="ascii")
            except FileExistsError as exc:
                raise CommandError("Another MTF recovery owns the cache lock") from exc

        outcomes = Counter()
        requests_used = 0
        try:
            if lock:
                lock.write(str(os.getpid()))
                lock.flush()
            for name in selected:
                token = mapped[name]
                try:
                    history = mtf_cache._read_history(token, name, day, listing[name], sessions)
                    gaps, reason = mtf_cache._history_gaps(
                        token, day, history["daily_closes"], history["hourly_ohlcv"],
                        history["m15_closes"], sessions, listing[name]
                    )
                except ValueError:
                    reason, gaps = "mtf_cache_identity", {}
                if reader is not None and any(gaps.values()) and requests_used < recover_requests:
                    try:
                        recovered = mtf_recovery.recover_mtf_history(
                            reader, token, name, day, listing[name], sessions, guard=guard,
                            request_budget=min(4, recover_requests - requests_used),
                        )
                    except (requests.RequestException, RuntimeError, OSError, TypeError, ValueError) as exc:
                        # Do not dump provider exceptions. They may include authenticated request context.
                        raise CommandError(f"Recovery interrupted at {name}. Verified prior checkpoints retained.") from None
                    requests_used += recovered["requests"]
                    reason, gaps = recovered["reason"], recovered["remaining"]
                outcomes[reason] += 1
                self.stdout.write(json.dumps({
                    "symbol": name, "token": token, "listing_date": str(listing[name]),
                    "classification": reason,
                    "missing_slots": {interval: {str(d): sorted(slots) for d, slots in dates.items()}
                                      for interval, dates in gaps.items() if dates},
                }, separators=(",", ":")))
        finally:
            if lock is not None:
                lock.close()
                lock_path.unlink(missing_ok=True)
        self.stdout.write(json.dumps({
            "day": str(day), "mapped": len(mapped), "classified": len(selected),
            "counts": dict(outcomes), "recovery_requests": requests_used, "master_sha256": sha256(blob).hexdigest(),
        }, sort_keys=True))
