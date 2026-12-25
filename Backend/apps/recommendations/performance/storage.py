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


def _encode_json(payload):
    # Generated reports are machine-read JSON; retain exact values and UTF-8.
    return json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def atomic_json(path, payload):
    _atomic_json_bytes(path, _encode_json(payload))


def _atomic_json_bytes(path, encoded):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = None
    try:
        with NamedTemporaryFile(mode="wb", dir=path.parent, suffix=".tmp", delete=False) as f:
            tmp = Path(f.name)
            f.write(encoded)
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


def _prepare_day(strategy,mode,day,rows):
    day = date.fromisoformat(str(day)).isoformat()
    if mode not in MODES or not STRATEGY.fullmatch(strategy):
        raise ValueError("Invalid mode/strategy")
    rows = list(rows)
    # Validate every supplied row, even if it could be discarded as a duplicate.
    for row in rows:
        validate_trade(row,strategy,day)
    rows,duplicates = deduplicate(rows)
    if not rows:
        return None
    payload=dict(schema_version=1,strategy=strategy,mode=mode,date=day,
                 generated_at=datetime.now(IST).isoformat(),summary=daily_summary(rows),
                 trades=rows,duplicate_trade_ids=duplicates)
    return validate_daily(payload)


def _commit_day(base,day,encoded):
    path=base/"daily"/f"{day}.json"
    if encoded is None:
        # Empty authoritative re-export invalidates an obsolete trade file.
        # Preserve it outside daily/ for audit rather than counting stale trades.
        if path.exists():
            old=base/"superseded"/f"{day}-{datetime.now(IST).strftime('%Y%m%dT%H%M%S%f')}.json"
            old.parent.mkdir(parents=True,exist_ok=True)
            os.replace(path,old)
    else:
        _atomic_json_bytes(path,encoded)


def write_day(base,strategy,mode,day,rows):
    day = date.fromisoformat(str(day)).isoformat()
    with LOCK:
        payload=_prepare_day(strategy,mode,day,rows)
        _commit_day(base,day,_encode_json(payload) if payload else None)
        return payload


def _read_day(path,strategy,mode):
    doc=validate_daily(json.loads(path.read_text(encoding="utf-8")))
    if doc["date"]!=path.stem or doc["strategy"]!=strategy or doc["mode"]!=mode:
        raise ValueError("Mismatched archive file: "+path.name)
    if doc["summary"] != daily_summary(doc["trades"]):
        raise ValueError("Daily summary mismatch: "+path.name)
    return doc


def read_days(base,strategy,mode,start=None,end=None):
    docs=[]
    for path in sorted((base/"daily").glob("*.json")):
        if (start and path.stem < start) or (end and path.stem > end):
            continue
        docs.append(_read_day(path,strategy,mode))
    return docs


def _snapshot_summary(strategy,mode,docs,starting_capital=None,expected_days=None,known_no_trade=()):
    all_rows=[row for doc in docs for row in doc["trades"]]
    summary=summarize(all_rows,starting_capital)
    summary.update(schema_version=1,strategy=strategy,mode=mode,
        generated_at=datetime.now(IST).isoformat(),daily_files=len(docs),
        missing_days=sorted(set(expected_days)-{d["date"] for d in docs}-set(known_no_trade)) if expected_days is not None else None,
        duplicate_trade_ids=summary["duplicate_trade_ids"]+[i for d in docs for i in d.get("duplicate_trade_ids",[])])
    return summary


def _rebuild_from_validated_days(base,strategy,mode,docs,starting_capital=None,expected_days=None,known_no_trade=()):
    """Write a summary from one already validated snapshot under LOCK."""
    summary=_snapshot_summary(strategy,mode,docs,starting_capital,expected_days,known_no_trade)
    atomic_json(base/"summary.json",summary)
    return summary


def rebuild(base,strategy,mode,starting_capital=None,expected_days=None,known_no_trade=()):
    with LOCK:
        docs=read_days(base,strategy,mode)
        return _rebuild_from_validated_days(base,strategy,mode,docs,starting_capital,expected_days,known_no_trade)


def write_backtest(base,strategy,rows,starting_capital=None,expected_days=None):
    """Replace represented dates only after validating the entire candidate snapshot.

    Invalid input leaves the previous archive untouched. Physical writes remain
    atomic per file, not a multi-file transaction if the process or disk fails.
    """
    groups=defaultdict(list)
    for row in rows:
        groups[row["entry_time"][:10]].append(row)
    expected_days=tuple(date.fromisoformat(str(day)).isoformat() for day in expected_days) if expected_days is not None else None
    days=set(groups) | set(expected_days or ())
    with LOCK:
        prepared={day:_prepare_day(strategy,"backtest",day,groups.get(day,[])) for day in sorted(days)}
        docs=[_read_day(path,strategy,"backtest") for path in (base/"daily").glob("*.json") if path.stem not in prepared]
        docs.extend(doc for doc in prepared.values() if doc is not None)
        docs.sort(key=lambda doc:doc["date"])
        summary=_snapshot_summary(strategy,"backtest",docs,starting_capital,expected_days,
                                  known_no_trade=days-set(groups))
        # Pre-encode all files so an unserializable payload cannot invalidate just
        # part of an existing export, including an authoritative no-trade replacement.
        encoded={day:_encode_json(doc) if doc is not None else None for day,doc in prepared.items()}
        encoded_summary=_encode_json(summary)
        for day,payload in encoded.items():
            _commit_day(base,day,payload)
        _atomic_json_bytes(base/"summary.json",encoded_summary)
        return summary
