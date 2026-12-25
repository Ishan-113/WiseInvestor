"""Atomic date-keyed JSON exports; database adapters own source truth."""
import json
import os
import threading
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .schema import IST, MODES, STRATEGY, validate_daily, validate_trade
from .summary import daily_summary, deduplicate, summarize

LOCK = threading.RLock()


def atomic_json(path, payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False) as f:
            tmp = Path(f.name)
            # Generated reports are machine-read JSON: omit indentation while
            # retaining the same values, UTF-8 encoding and durable fsync/replace.
            json.dump(payload,f,ensure_ascii=False,allow_nan=False,separators=(",",":"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def folder(root,mode,strategy):
    if mode not in MODES or not STRATEGY.fullmatch(strategy):
        raise ValueError("Invalid mode/strategy")
    return root/mode/strategy


def write_day(base,strategy,mode,day,rows):
    day = date.fromisoformat(str(day)).isoformat()
    if mode not in MODES or not STRATEGY.fullmatch(strategy):
        raise ValueError("Invalid mode/strategy")
    rows,duplicates = deduplicate(rows)
    for row in rows:
        validate_trade(row,strategy,day)
    path=base/"daily"/f"{day}.json"
    with LOCK:
        if not rows:
            # Empty authoritative re-export invalidates an obsolete trade file.
            # Preserve it outside daily/ for audit rather than counting stale trades.
            if path.exists():
                old=base/"superseded"/f"{day}-{datetime.now(IST).strftime('%Y%m%dT%H%M%S%f')}.json"
                old.parent.mkdir(parents=True,exist_ok=True)
                os.replace(path,old)
            return None
        payload=dict(schema_version=1,strategy=strategy,mode=mode,date=day,
                     generated_at=datetime.now(IST).isoformat(),summary=daily_summary(rows),
                     trades=rows,duplicate_trade_ids=duplicates)
        validate_daily(payload)
        atomic_json(path,payload)
        return payload


def read_days(base,strategy,mode,start=None,end=None):
    docs=[]
    for path in sorted((base/"daily").glob("*.json")):
        if (start and path.stem < start) or (end and path.stem > end):
            continue
        doc=validate_daily(json.loads(path.read_text(encoding="utf-8")))
        if doc["date"]!=path.stem or doc["strategy"]!=strategy or doc["mode"]!=mode:
            raise ValueError("Mismatched archive file: "+path.name)
        if doc["summary"] != daily_summary(doc["trades"]):
            raise ValueError("Daily summary mismatch: "+path.name)
        docs.append(doc)
    return docs


def _rebuild_from_validated_days(base,strategy,mode,docs,starting_capital=None,expected_days=None,known_no_trade=()):
    """Write a summary from one already validated snapshot under LOCK."""
    all_rows=[row for doc in docs for row in doc["trades"]]
    summary=summarize(all_rows,starting_capital)
    summary.update(schema_version=1,strategy=strategy,mode=mode,
        generated_at=datetime.now(IST).isoformat(),daily_files=len(docs),
        missing_days=sorted(set(expected_days)-{d["date"] for d in docs}-set(known_no_trade)) if expected_days is not None else None,
        duplicate_trade_ids=summary["duplicate_trade_ids"]+[i for d in docs for i in d.get("duplicate_trade_ids",[])])
    atomic_json(base/"summary.json",summary)
    return summary


def rebuild(base,strategy,mode,starting_capital=None,expected_days=None,known_no_trade=()):
    with LOCK:
        docs=read_days(base,strategy,mode)
        return _rebuild_from_validated_days(base,strategy,mode,docs,starting_capital,expected_days,known_no_trade)


def write_backtest(base,strategy,rows,starting_capital=None,expected_days=None):
    """Replace each represented day; expected_days limits rerun scope to actual tested days."""
    groups=defaultdict(list)
    for row in rows:
        groups[row["entry_time"][:10]].append(row)
    days=set(groups) | set(expected_days or ())
    with LOCK:
        for day in sorted(days):
            write_day(base,strategy,"backtest",day,groups[day])
        return rebuild(base,strategy,"backtest",starting_capital,expected_days,
                       known_no_trade=days-set(groups))
