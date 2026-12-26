"""Verified local-only matched V55 snapshot; no broker, order or publication logic.

The pinned artifact is generated from the sealed December 25 research simulation
and lives outside Git. Without it the explicitly labelled legacy archive remains.
Only direct-local development views may request this report.
"""
import hashlib
import json
from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path

from django.conf import settings

from .schema import dec, money
from .storage import _prepare_day
from .summary import summarize

VERSION = "v55-uncapped-cash-2026-12-27"
LEGACY_VERSION = "v55-legacy-flat-20bp"
REPORT_SHA256 = "8aa50ce77f449e78f76a2104148953e0d67d85bc9142797b0e208aab808a7595"
COST_MODEL = "Cash-backed MIS simulation; Zerodha tariff + 0.05% adverse slippage per side"
LIMITATIONS = ("Full starting capital and realized P&L compound under 0.5% modeled risk per trade; no customer allocation ceiling. "
               "No cumulative daily entry turnover cap; margin is conservatively modeled at 100% of entry value. "
               "Historical instrument-specific MIS eligibility and margins are unavailable; no actual leverage assumed. "
               "Fully closed trades release reserved margin before later minutes; market impact and partial fills are not modeled. "
               "Retrospective prefiltered 1,199-session archive; current tariff applied uniformly, per-trade STT rounded. "
               "Not an exhaustive market scan, verified broker charges, live return, or assurance of future results.")
LEGACY_COST_MODEL = "Legacy flat 0.20% of entry notional"


def report_path(root):
    return Path(root) / "private-research-reports" / VERSION / "matched-report.json"


@lru_cache(maxsize=2)
def _read_verified(path, identity, expected_digest):
    # Cache only the verified immutable file; never a subscriber's data.
    raw = Path(path).read_bytes()
    if len(raw) > 8_000_000 or hashlib.sha256(raw).hexdigest() != expected_digest:
        raise ValueError("Invalid matched report fingerprint")
    report = json.loads(raw)
    if report.get("version") != VERSION or report.get("schema_version") != 1:
        raise ValueError("Unsupported matched report version")
    return report


def _verified(root):
    if not settings.DEBUG or not getattr(settings,"V55_MATCHED_REPORT_LOCAL",False):
        return None
    path = report_path(root)
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    if not path.is_file() or stat.st_size > 8_000_000:
        raise ValueError("Invalid matched report file")
    identity = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
    return _read_verified(str(path), identity, REPORT_SHA256)


def original_archive(root):
    report = _verified(root)
    if report is None:
        return None
    result = report["scenarios"]["archive"]["100000"]["original"]
    trades = report["archive_trades"]
    return dict(
        schema_version=1, kind="historical_simulation", report_version=VERSION,
        strategy="Original V55 Long | 15-minute SMA9 exit",
        archive_start=report["start"], archive_end=report["end"],
        archive_sessions=report["archive_sessions"], traded_sessions=result["days"],
        first_trade=trades[0]["date"], last_trade=trades[-1]["date"],
        starting_capital_inr=result["capital"], cost_model=COST_MODEL,
        time_zone="Asia/Kolkata", source_sha256=report["source_sha256"],
        net_inr=result["net"], wins=result["wins"], losses=result["losses"],
        trade_count=result["trades"], limitations=LIMITATIONS,
        trades=deepcopy(trades), equity_points=deepcopy(result["equity_points"]),
        max_drawdown_inr=result["dd"], kite_comparison=None,
    )


@lru_cache(maxsize=2)
def _prepared(path, identity, expected_digest):
    report = _read_verified(path, identity, expected_digest)
    groups = defaultdict(list)
    for row in report["original_rows"]:
        groups[row["entry_time"][:10]].append(row)
    return tuple(_prepare_day("v55_long", "backtest", day, rows)
                 for day, rows in sorted(groups.items()))


def backtest_section(root, start=None, end=None):
    report = _verified(root)
    if report is None:
        return None
    path = report_path(root)
    stat = path.stat()
    identity = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
    docs = deepcopy([d for d in _prepared(str(path), identity, REPORT_SHA256)
                     if (not start or d["date"] >= start) and (not end or d["date"] <= end)])
    rows = [row for doc in docs for row in doc["trades"]]
    summary = summarize(rows, 100000)
    if not start and not end:
        expected = report["scenarios"]["archive"]["100000"]["original"]
        if (summary["total_trades"] != expected["trades"]
                or summary["net_pnl"] != expected["net"]
                or summary["trading_days"] != expected["days"]
                or summary["max_drawdown"] != -expected["dd"]):
            raise ValueError("Matched snapshot totals differ")
    # Accumulate unrounded trade outcomes to reconcile the final curve exactly.
    running = dec(0)
    for doc in docs:
        running += sum((dec(row["net_pnl"]) for row in doc["trades"]), dec(0))
        doc["running_total"] = money(running)
    return dict(summary=summary, days=docs, export_ready=True, summary_mismatch=False,
                report_version=VERSION, cost_model=COST_MODEL, reference_capital=100000,
                checks={"coverage":LIMITATIONS})


def ra_scenario(root, scope, wallet, *, include_ledger=False):
    report = _verified(root)
    if report is None:
        return None
    scenario = report["scenarios"][scope][str(wallet)]
    hybrid = deepcopy(scenario["hybrid"])
    hybrid["original_v55"] = deepcopy(scenario["original"])
    return dict(summary=hybrid,
                ledger=deepcopy(scenario["hybrid_ledger"]) if include_ledger else [],
                start=date.fromisoformat(report["start"]), end=date.fromisoformat(report["end"]),
                version=VERSION, created_at=datetime.fromtimestamp(report_path(root).stat().st_mtime,
                                                                  tz=timezone.utc))
