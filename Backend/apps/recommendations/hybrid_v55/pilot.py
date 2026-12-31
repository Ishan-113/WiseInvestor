"""Dynamically validated full-universe paper-only evaluation pipeline for V55 Hybrid.

Accounts for every mapped NSE equity symbol (e.g. 2,470/2,470), consumes shared
raw market data across the entire universe, incrementally recovers missing
legitimate history, updates strict_eligible_<day>.json whenever a symbol meets
the unchanged historical requirements, and independently runs Hybrid's strategy
on every eligible stock.

Publication and execution safeguards remain strictly enforced: this module never
creates Recommendation drafts, never publishes to Investor Signals, never places
broker orders, and never writes to production V55/Hybrid journals.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import requests

from . import features
from .forward_decisions import inspect_prefix


def run_full_universe_dry_run(
    *,
    day: str,
    last_minute: int,
    expected_symbols: list[str] | set[str],
    original_inputs: dict,
    fallback_inputs: dict,
    per_symbol_status: dict[str, str],
    pilot_journal_dir: Path,
    capital: int = 100000,
    recovered_count: int = 0,
    manifest_path: Path | None = None,
    observation_error: str | None = None,
) -> dict:
    """Run causal inspect_prefix across all dynamically validated eligible symbols.

    Accounts for 100% of expected_symbols with explicit per-symbol outcomes
    ('signal', 'no_signal', 'ineligible', 'missing_data') and explicit counts.
    No Recommendation drafts, Investor Signals publications, or broker orders
    are permitted from this entry point.
    """
    expected = sorted(expected_symbols)
    expected_set = set(expected)
    if not expected or len(expected) != len(expected_set):
        raise ValueError("Invalid expected universe")
    if set(per_symbol_status) != expected_set:
        raise ValueError("Incomplete per-symbol status accounting")
    allowed_pre = {"eligible", "ineligible", "missing_data"}
    if any(v not in allowed_pre for v in per_symbol_status.values()):
        raise ValueError("Invalid per-symbol pre-evaluation status")

    eligible_symbols = [s for s in expected if per_symbol_status[s] == "eligible"]
    eligible_set = set(eligible_symbols)
    if set(original_inputs) - eligible_set or set(fallback_inputs) - eligible_set:
        raise ValueError("Unexpected non-eligible symbol in strategy inputs")

    if set(original_inputs) != eligible_set or set(fallback_inputs) != eligible_set:
        raise ValueError("Incomplete eligible strategy inputs")

    # Enforce causal completed-bar boundary: no bar > last_minute may be present.
    for mapping in (original_inputs, fallback_inputs):
        for sym, snap in mapping.items():
            if snap is None:
                continue
            bars = snap.get("bars") or {}
            if any(type(k) is not int or k > last_minute for k in bars):
                raise ValueError(f"Future bar leakage detected for {sym} beyond minute {last_minute}")

    if observation_error:
        result = {"status": "blocked", "entries": [], "reason": observation_error}
    elif eligible_symbols:
        elig_orig = {s: original_inputs.get(s) for s in eligible_symbols}
        elig_fall = {s: fallback_inputs.get(s) for s in eligible_symbols}
        result = inspect_prefix(
            day,
            last_minute,
            eligible_symbols,
            elig_orig,
            elig_fall,
            capital=capital,
        )
    else:
        result = {"status": "ok", "day": day, "last_minute": last_minute, "entries": []}

    if result["status"] == "blocked":
        per_symbol_status = {s: "missing_data" if s in eligible_set else v for s, v in per_symbol_status.items()}
        eligible_symbols = []
    signal_tickers = {t["ticker"] for t in result.get("entries", [])}
    per_symbol_outcomes = {}
    for sym in expected:
        if sym in signal_tickers:
            per_symbol_outcomes[sym] = "signal"
        elif per_symbol_status[sym] == "eligible":
            per_symbol_outcomes[sym] = "no_signal"
        else:
            per_symbol_outcomes[sym] = per_symbol_status[sym]

    counts = {
        "mapped": len(expected),
        "evaluated": len(per_symbol_outcomes),
        "eligible": len(eligible_symbols),
        "ineligible": sum(1 for v in per_symbol_outcomes.values() if v == "ineligible"),
        "missing_data": sum(1 for v in per_symbol_outcomes.values() if v == "missing_data"),
        "no_signal": sum(1 for v in per_symbol_outcomes.values() if v == "no_signal"),
        "signals": sum(1 for v in per_symbol_outcomes.values() if v == "signal"),
        "recovered_to_eligible": int(recovered_count),
    }

    pilot_journal_dir = Path(pilot_journal_dir)
    pilot_journal_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "pipeline_label": "DYNAMIC_FULL_UNIVERSE_V55_HYBRID_PAPER",
        "day": day,
        "observed_through_minute": last_minute,
        "sparse_372_enabled": False,
        "evaluation_scope": "observed_subset" if counts["missing_data"] else "mapped_universe",
        "publication_capable": False,
        "order_capable": False,
        "manifest_path": str(manifest_path) if manifest_path is not None else None,
        "counts": counts,
        "per_symbol_outcomes": per_symbol_outcomes,
        "result": result,
    }
    features._atomic_write_json(pilot_journal_dir / f"full_universe_{day}_m{last_minute}.json", record)
    return record


def run_full_universe_session(
    *,
    read,
    day: dt.date,
    last_minute: int,
    pilot_journal_dir: Path,
    capital: int = 100000,
    recover_history: bool = True,
) -> dict:
    """Evaluate the full mapped NSE EQ universe using the shared market-data reader.

    Consumes shared opening quotes & completed 1m bars for the entire mapped
    universe, incrementally recovers missing legitimate history, updates
    strict_eligible_<day>.json, and runs Hybrid's strategy independently on every
    eligible stock while accounting for 100% of mapped symbols.
    """
    from ..v55 import paper
    from ..v55.scheduler import trading_day
    from .sessions import historical_sessions

    if day != paper.now().date() or not trading_day(day, automatic=True) or not 15 <= last_minute <= 360:
        raise ValueError("Invalid paper day or observation minute")
    universe = features.reconcile_nse_eq_universe(read, as_of=day)
    stocks = universe["mapped"]
    symbols = sorted(stocks)
    listings = universe["listing_dates"]
    sessions = historical_sessions(day)
    start = dt.datetime.combine(day, dt.time(9, 15), tzinfo=paper.IST)

    paper.wait(start, 15)
    if paper.offset(paper.now()) >= 25:
        raise ValueError("Opening quote window closed")
    quotes, gaps, _diag = paper.collect_opening_quotes(read, symbols, start, lambda *a, **k: None)

    if paper.offset(paper.now()) >= 25:
        raise ValueError("Opening quote window expired")
    per_symbol_status: dict[str, str] = {}
    validated_symbols: dict[str, int] = {}
    watch = {
        s
        for s, q in quotes.items()
        if s not in gaps
        and q["ohlc"]["high"] >= max(100, 1.04 * q["ohlc"]["close"])
        and q["volume"] > 100000
    }
    histories: dict[str, tuple] = {}
    recovered_count = 0

    for sym in symbols:
        tok = stocks[sym]
        is_elig, bucket, hist, was_recovered = features.validate_and_recover_symbol(
            read,
            sym,
            tok,
            day,
            listings.get(sym),
            sessions,
            recover=recover_history,
        )
        if was_recovered:
            recovered_count += 1
        if is_elig:
            validated_symbols[sym] = tok
            if sym in watch:
                histories[sym] = hist
            per_symbol_status[sym] = "missing_data" if sym in gaps or sym not in quotes else "eligible"
        else:
            per_symbol_status[sym] = bucket

    manifest_path = features.update_strict_eligible_manifest(day, len(symbols), validated_symbols)

    original_inputs = {s: None for s in validated_symbols if per_symbol_status[s] == "eligible"}
    fallback_inputs = {s: None for s in validated_symbols if per_symbol_status[s] == "eligible"}

    paper.wait(start, last_minute + 1)
    closed = start + dt.timedelta(minutes=last_minute + 1)
    for sym in sorted(histories):
        tok = stocks[sym]
        try:
            if not 0 <= (paper.now() - closed).total_seconds() <= 90:
                raise TimeoutError("Observation outside decision window")
            m1 = paper.candles(read, tok, start, last_minute + 1, 1).get(day, {})
            if set(m1) != set(range(last_minute + 1)):
                raise ValueError("Incomplete observation")
            opening = {k: m1[k] for k in range(15)}
            completed = {k: m1[k] for k in range(15, last_minute + 1)}
            daily, hist = histories[sym]
            prev_close = quotes[sym]["ohlc"]["close"]
            original_inputs[sym] = features.build_original_snapshot(
                sym, day, prev_close, opening, hist, daily, completed, token=tok
            )
            fallback_inputs[sym] = features.build_fallback_snapshot(
                sym, day, prev_close, opening, hist, daily, completed
            )
        except (requests.RequestException, RuntimeError, TimeoutError, ValueError, KeyError, TypeError, IndexError):
            per_symbol_status[sym] = "missing_data"
            original_inputs.pop(sym, None)
            fallback_inputs.pop(sym, None)

    age = (paper.now() - closed).total_seconds()
    return run_full_universe_dry_run(
        day=day.isoformat(),
        last_minute=last_minute,
        expected_symbols=symbols,
        original_inputs=original_inputs,
        fallback_inputs=fallback_inputs,
        per_symbol_status=per_symbol_status,
        pilot_journal_dir=pilot_journal_dir,
        capital=capital,
        recovered_count=recovered_count,
        manifest_path=manifest_path,
        observation_error=None if 0 <= age <= 90 else "Observation outside decision window",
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

    parser = argparse.ArgumentParser(description="Run dynamically validated full-universe V55 Hybrid paper evaluation.")
    parser.add_argument("--org-id", type=int, default=8)
    parser.add_argument("--day", required=True, help="YYYY-MM-DD")
    parser.add_argument("--last-minute", type=int, default=25)
    parser.add_argument("--journal-dir", type=Path, required=True)
    parser.add_argument("--no-recover", action="store_true")
    args = parser.parse_args()

    day_val = dt.date.fromisoformat(args.day)
    args.journal_dir.mkdir(parents=True, exist_ok=False)
    reader = paper.connect(args.org_id, require_scoped=True)
    out = run_full_universe_session(
        read=reader,
        day=day_val,
        last_minute=args.last_minute,
        pilot_journal_dir=args.journal_dir,
        recover_history=not args.no_recover,
    )
    print(json.dumps(out["counts"], indent=2))
