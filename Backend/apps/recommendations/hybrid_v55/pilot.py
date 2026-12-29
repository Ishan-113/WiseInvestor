"""Isolated restricted-universe (907-stock) paper-only pilot for V55 Hybrid.

This module is strictly a paper/dry-run pilot on the validated 907-stock cohort.
It never creates Recommendation drafts, never publishes to Investor Signals,
never places broker orders, and never writes to production V55/Hybrid journals.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import features
from .forward_decisions import inspect_prefix


def load_pilot_manifest(manifest_path: Path | None = None) -> dict:
    path = manifest_path or (features.cache_root() / "pilot_907_2026-12-29.json")
    data = json.loads(Path(path).read_text(encoding="utf8"))
    if data.get("pilot_label") != "RESTRICTED_907_PILOT_PAPER_ONLY":
        raise ValueError("Invalid pilot manifest label")
    symbols = data.get("validated_symbols") or {}
    if not isinstance(symbols, dict) or not symbols:
        raise ValueError("Empty pilot cohort")
    return data


def run_restricted_pilot_dry_run(
    *,
    day: str,
    last_minute: int,
    manifest: dict,
    original_inputs: dict,
    fallback_inputs: dict,
    pilot_journal_dir: Path,
    capital: int = 100000,
) -> dict:
    """Run causal inspect_prefix strictly on the verified pilot cohort.

    No Recommendation drafts, Investor Signals publications, or broker orders
    are permitted from this entry point.
    """
    cohort = manifest["validated_symbols"]
    expected = sorted(cohort)
    if set(original_inputs) - set(expected) or set(fallback_inputs) - set(expected):
        raise ValueError("Unverified non-pilot symbol passed to restricted pilot")
    if set(original_inputs) != set(expected) or set(fallback_inputs) != set(expected):
        raise ValueError("Incomplete pilot universe inputs")

    # Enforce causal completed-bar boundary: no bar > last_minute may be present.
    for mapping in (original_inputs, fallback_inputs):
        for sym, snap in mapping.items():
            if snap is None:
                continue
            bars = snap.get("bars") or {}
            if any(type(k) is not int or k > last_minute for k in bars):
                raise ValueError(f"Future bar leakage detected for {sym} beyond minute {last_minute}")

    result = inspect_prefix(
        day,
        last_minute,
        expected,
        original_inputs,
        fallback_inputs,
        capital=capital,
    )
    pilot_journal_dir = Path(pilot_journal_dir)
    pilot_journal_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "pilot_label": manifest["pilot_label"],
        "validated_as_of": manifest["validated_as_of"],
        "total_mapped_universe": manifest["total_mapped_universe"],
        "pilot_cohort_size": len(expected),
        "sparse_372_enabled": False,
        "day": day,
        "observed_through_minute": last_minute,
        "publication_capable": False,
        "order_capable": False,
        "result": result,
    }
    features._atomic_write_json(pilot_journal_dir / f"pilot_{day}_m{last_minute}.json", record)
    return record


def run_restricted_pilot_session(
    *,
    read,
    day: dt.date,
    last_minute: int,
    pilot_journal_dir: Path,
    manifest_path: Path | None = None,
    capital: int = 100000,
) -> dict:
    """Evaluate the restricted 907-stock pilot using the shared market-data reader.

    Consumes shared opening quotes & completed 1m bars without restricting Hybrid
    to V55 Long's shortlist. Fails closed on incomplete quotes, unverified cache,
    or missing completed bars. Never publishes recommendations or places orders.
    """
    from ..v55 import paper

    manifest = load_pilot_manifest(manifest_path)
    cohort = manifest["validated_symbols"]
    symbols = sorted(cohort)
    start = dt.datetime.combine(day, dt.time(9, 15), tzinfo=paper.IST)

    quotes, gaps, _diag = paper.collect_opening_quotes(read, symbols, start, lambda *a, **k: None)
    if gaps:
        return {
            "pilot_label": manifest["pilot_label"],
            "status": "blocked",
            "reason": f"Missing or stale quotes in pilot cohort ({len(gaps)} gaps)",
            "publication_capable": False,
            "order_capable": False,
        }

    watch = {
        s: q["ohlc"]["close"]
        for s, q in quotes.items()
        if q["ohlc"]["high"] >= max(100, 1.04 * q["ohlc"]["close"]) and q["volume"] > 100000
    }
    original_inputs = {s: None for s in symbols}
    fallback_inputs = {s: None for s in symbols}

    for sym in sorted(watch):
        tok = cohort[sym]
        m1 = paper.candles(read, tok, start, last_minute + 1, 1).get(day, {})
        if set(range(15)) - m1.keys() or set(range(15, last_minute + 1)) - m1.keys():
            return {
                "pilot_label": manifest["pilot_label"],
                "status": "blocked",
                "reason": f"Incomplete completed 1-minute bars through minute {last_minute} for {sym}",
                "publication_capable": False,
                "order_capable": False,
            }
        opening = {k: m1[k] for k in range(15)}
        completed = {k: m1[k] for k in range(15, last_minute + 1)}
        daily, hist = features._load_symbol_cache(tok)
        prev_close = quotes[sym]["ohlc"]["close"]
        original_inputs[sym] = features.build_original_snapshot(
            sym, day, prev_close, opening, hist, daily, completed, token=tok
        )
        fallback_inputs[sym] = features.build_fallback_snapshot(
            sym, day, prev_close, opening, hist, daily, completed
        )

    return run_restricted_pilot_dry_run(
        day=day.isoformat(),
        last_minute=last_minute,
        manifest=manifest,
        original_inputs=original_inputs,
        fallback_inputs=fallback_inputs,
        pilot_journal_dir=pilot_journal_dir,
        capital=capital,
    )


if __name__ == "__main__":
    import argparse
    import os
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    import django

    django.setup()
    from ..v55 import paper

    parser = argparse.ArgumentParser(description="Run restricted 907-stock V55 Hybrid paper-only pilot.")
    parser.add_argument("--org-id", type=int, default=8)
    parser.add_argument("--day", required=True, help="YYYY-MM-DD")
    parser.add_argument("--last-minute", type=int, default=25)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--journal-dir", type=Path, required=True)
    args = parser.parse_args()

    day_val = dt.date.fromisoformat(args.day)
    reader = paper.connect(args.org_id, require_scoped=True)
    out = run_restricted_pilot_session(
        read=reader,
        day=day_val,
        last_minute=args.last_minute,
        pilot_journal_dir=args.journal_dir,
        manifest_path=args.manifest,
    )
    print(json.dumps(out, indent=2))
