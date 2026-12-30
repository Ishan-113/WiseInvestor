"""Reproducible offline opening rehearsal for V55 Long & V55 Hybrid.

Runs completely offline under `config.settings.test` using a read-only
captured opening snapshot (never pretending historical quotes were
refreshed live) or an explicit synthetic recovery scenario, and writes a
machine-readable JSON receipt.

Example:
    python tools/rehearse_opening.py \
        --snapshot "$env:LOCALAPPDATA/WiseInvestor/SharedMarketData/<captured-opening-snapshot.json>" \
        --receipt work/opening_rehearsal_receipt_2026-12-30.json
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path


def _build_synthetic_snapshot(day: dt.date, clock: dt.datetime, oe: dt.datetime) -> dict:
    quotes: dict[str, dict] = {}
    gaps: dict[str, str] = {}
    for i in range(19):
        quotes[f"W{i:03d}"] = {
            "timestamp": clock.isoformat(),
            "last_price": 106.0,
            "volume": 200000,
            "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0},
        }
    for i in range(1625):
        quotes[f"R{i:04d}"] = {
            "timestamp": clock.isoformat(),
            "last_price": 50.0,
            "volume": 50000,
            "ohlc": {"close": 100.0, "high": 55.0, "low": 49.0},
        }
    for i in range(650):
        quotes[f"P{i:03d}"] = {
            "timestamp": (oe - dt.timedelta(seconds=15)).isoformat(),
            "last_price": 102.0,
            "volume": 50000,
            "ohlc": {"close": 100.0, "high": 103.0, "low": 100.0},
        }
    for i in range(177):
        gaps[f"S{i:03d}"] = "Quote older than 90 seconds"
    for i in range(2):
        gaps[f"I{i:03d}"] = "invalid_quote_values"
    return {
        "org_id": 8,
        "session_fp": "synthetic-rehearsal",
        "day": day.isoformat(),
        "quotes": quotes,
        "gaps": gaps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline V55 Long + Hybrid opening rehearsal")
    parser.add_argument("--snapshot", type=Path, default=None, help="Captured opening snapshot JSON (read-only)")
    parser.add_argument("--receipt", type=Path, required=True, help="Output JSON receipt path")
    parser.add_argument("--synthetic-recover", type=int, default=0, help="Synthesize N recovered pre-09:30 quotes")
    parser.add_argument("--max-batches", type=int, default=2)
    parser.add_argument("--batch-size", type=int, default=300)
    args = parser.parse_args()

    # Read snapshot BEFORE config.settings.test redirects LOCALAPPDATA.
    raw_snap: dict | None = None
    snapshot_source = "synthetic_829_fixture"
    if args.snapshot is not None:
        raw_snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
        snapshot_source = str(args.snapshot)

    repo_root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(repo_root / "Backend"))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
    import django

    django.setup()
    from apps.recommendations.hybrid_v55 import sessions
    from apps.recommendations.hybrid_v55.watch_prefilter import (
        RestConfirmationQueue,
        bounded_post_opening_refresh,
        conservative_quote_filter,
        order_with_advisory_ws,
    )
    from apps.recommendations.v55 import paper

    day = dt.date.fromisoformat(raw_snap["day"]) if raw_snap and raw_snap.get("day") else dt.date(2026, 12, 30)
    start = dt.datetime.combine(day, dt.time(9, 15), tzinfo=paper.IST)
    opening_end = start + dt.timedelta(minutes=15)  # 09:30:00 IST
    clock = opening_end + dt.timedelta(seconds=20)  # 09:30:20 IST
    refresh_deadline = start + dt.timedelta(minutes=16)  # 09:31:00 IST
    confirm_deadline = start + dt.timedelta(minutes=16, seconds=30)  # 09:31:30 IST
    entry_cutoff = start + dt.timedelta(minutes=25)  # 09:40:00 IST

    snap = raw_snap if raw_snap is not None else _build_synthetic_snapshot(day, clock, opening_end)
    quotes = snap["quotes"]
    gaps = snap["gaps"]

    initial_pf = conservative_quote_filter(quotes, gaps, opening_end=opening_end)
    initial_reasons = dict(collections.Counter(initial_pf["missing_or_stale"].values()))

    pre_0930_syms = sorted(
        s for s, rsn in initial_pf["missing_or_stale"].items()
        if rsn == "quote_timestamp_before_opening_end"
    )
    synthetic_recover_set = set(pre_0930_syms[: max(0, int(args.synthetic_recover))])
    quote_calls = 0

    def offline_quote_read(which: str, i=None, **_kwargs):
        nonlocal quote_calls
        quote_calls += 1
        resp = {}
        for name in i:
            sym = name[4:]
            if sym in synthetic_recover_set:
                resp[name] = {
                    "timestamp": clock.isoformat(),
                    "last_price": 106.0,
                    "volume": 200000,
                    "ohlc": {"close": 100.0, "high": 107.0, "low": 100.0},
                }
            else:
                resp[name] = quotes.get(sym)
        return resp

    refresh = bounded_post_opening_refresh(
        offline_quote_read,
        quotes,
        gaps,
        opening_end,
        deadline=refresh_deadline,
        max_batches=args.max_batches,
        batch_size=args.batch_size,
        now_fn=lambda: clock,
    )

    ordered_watch = order_with_advisory_ws(refresh["prefilter"]["watch"], refresh["quotes"])
    tokens = {sym: idx + 1 for idx, sym in enumerate(ordered_watch)}
    hist_calls = 0

    def offline_hist_read(path: str, **_params):
        nonlocal hist_calls
        hist_calls += 1
        return {
            "candles": [
                [(start + dt.timedelta(minutes=5 * k)).isoformat(), 101.0, 107.0, 100.0, 106.0, 120000]
                for k in range(3)
            ]
        }

    queue = RestConfirmationQueue(now_fn=lambda: clock)
    org_id = int(snap.get("org_id") or 8)
    sess_fp = str(snap.get("session_fp") or "rehearsal")
    orig_now = paper.now
    paper.now = lambda: clock
    try:
        r_long = queue.confirm_opening(
            offline_hist_read, ordered_watch, tokens, start,
            org_id=org_id, session_fp=sess_fp, limit=15, step=5, deadline=confirm_deadline,
        )
        r_hybrid = queue.confirm_opening(
            offline_hist_read, ordered_watch, tokens, start,
            org_id=org_id, session_fp=sess_fp, limit=15, step=5, deadline=confirm_deadline,
        )
    finally:
        paper.now = orig_now

    dec31_sessions = sessions.historical_sessions(dt.date(2026, 12, 31))
    latest_before_dec31 = max(dec31_sessions) if dec31_sessions else None

    mode = "synthetic_recovery_rehearsal" if (raw_snap is None or args.synthetic_recover > 0) else "offline_captured_replay"
    receipt = {
        "mode": mode,
        "snapshot_source": snapshot_source,
        "trading_day": day.isoformat(),
        "live_broker_calls": 0,
        "dec31_calendar": {
            "sessions_count": len(dec31_sessions),
            "latest_completed_session": latest_before_dec31.isoformat() if latest_before_dec31 else None,
            "contains_2026_12_30": dt.date(2026, 12, 30) in dec31_sessions,
        },
        "input_counts": {
            "universe": len(initial_pf["watch"]) + len(initial_pf["rejected"]) + len(initial_pf["missing_or_stale"]),
            "watch": len(initial_pf["watch"]),
            "rejected": len(initial_pf["rejected"]),
            "missing_or_stale": len(initial_pf["missing_or_stale"]),
            "initial_reasons": initial_reasons,
        },
        "refresh_counts": {
            "attempted": len(refresh["attempted"]),
            "not_attempted": len(refresh["not_attempted"]),
            "recovered": len(refresh["recovered"]),
            "still_pre_0930_quiet": len(refresh["still_pre_0930_quiet"]),
            "still_stale_or_missing": len(refresh["still_stale_or_missing"]),
            "late_responses": len(refresh["late_responses"]),
            "final_watch": len(refresh["prefilter"]["watch"]),
            "final_rejected": len(refresh["prefilter"]["rejected"]),
            "final_missing_or_stale": len(refresh["prefilter"]["missing_or_stale"]),
        },
        "provider_calls": {
            "quote_refresh_batches": quote_calls,
            "historical_calls_long_plus_hybrid": hist_calls,
            "hybrid_queue_cache_hits": r_hybrid["cache_hits"],
            "hybrid_queue_coalesced_waits": r_hybrid["coalesced_waits"],
        },
        "deadlines": {
            "opening_end": opening_end.isoformat(),
            "refresh_deadline": refresh_deadline.isoformat(),
            "opening_confirmation_deadline": confirm_deadline.isoformat(),
            "long_entry_cutoff": entry_cutoff.isoformat(),
        },
        "late_or_missing_tokens": {
            "late_refresh_count": len(refresh["late_responses"]),
            "late_refresh_sample": refresh["late_responses"][:25],
            "missing_confirmation_count": len(r_long["missing_bars"]) + len(r_long["unresolved"]),
            "missing_confirmation_sample": (r_long["missing_bars"] + r_long["unresolved"])[:25],
            "not_attempted_count": len(refresh["not_attempted"]),
            "not_attempted_sample": refresh["not_attempted"][:25],
        },
    }

    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=str(args.receipt.parent)) as tmp:
        json.dump(receipt, tmp, indent=2, sort_keys=True)
        tmp_path = Path(tmp.name)
    tmp_path.replace(args.receipt)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
