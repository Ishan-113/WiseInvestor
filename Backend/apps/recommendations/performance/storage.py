"""Atomic date-keyed JSON exports; database adapters own source truth."""
import json
import os
import threading
import hashlib
import logging
from collections import OrderedDict, defaultdict
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..scanner_journal import replace_with_retry
from .schema import IST, MODES, STRATEGY, validate_daily, validate_trade
from .summary import daily_summary, deduplicate, summarize

LOCK = threading.RLock()
_CACHE_LOCK = threading.RLock()
LOG = logging.getLogger(__name__)
_BACKTEST_CACHE = OrderedDict()
_BACKTEST_CACHE_MAX = 4
_PACK_NAME = "validated_days_cache.json"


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
        replace_with_retry(tmp,path)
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
            replace_with_retry(path,old)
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


def _read_days_strict(base,strategy,mode,start=None,end=None):
    docs=[]
    for path in sorted((base/"daily").glob("*.json")):
        if (start and path.stem < start) or (end and path.stem > end):
            continue
        docs.append(_read_day(path,strategy,mode))
    return docs


def _daily_manifest(base):
    """Fingerprint the current date-file inventory without opening every file.

    The archive writer replaces date files atomically. Size, mtime and ctime
    invalidate normal replacement/edit/add/remove operations. This cache is an
    optimization, not a cryptographic attestation of the underlying filesystem.
    """
    try:
        with os.scandir(base/"daily") as entries:
            result=[]
            for entry in entries:
                if not (entry.name.lower() if os.name=="nt" else entry.name).endswith(".json"):
                    continue
                stat=entry.stat()
                result.append([entry.name,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns])
            return sorted(result)
    except FileNotFoundError:
        return []


def _cache_key(base,strategy):
    return (str(base.resolve()),strategy)


def _remember_backtest(key,manifest,docs):
    _BACKTEST_CACHE[key]=(manifest,deepcopy(docs))
    _BACKTEST_CACHE.move_to_end(key)
    while len(_BACKTEST_CACHE)>_BACKTEST_CACHE_MAX:
        _BACKTEST_CACHE.popitem(last=False)


def _validate_pack(base,strategy,manifest):
    pack=json.loads((base/_PACK_NAME).read_text(encoding="utf-8"))
    if pack.get("version")!=1 or pack.get("strategy")!=strategy or pack.get("manifest")!=manifest:
        return None
    docs=pack["docs"]
    if pack.get("digest")!=hashlib.sha256(_encode_json(docs)).hexdigest():
        return None
    if [f"{doc['date']}.json" for doc in docs]!=[item[0] for item in manifest]:
        return None
    for doc in docs:
        validate_daily(doc)
        if doc["strategy"]!=strategy or doc["mode"]!="backtest" or doc["summary"]!=daily_summary(doc["trades"]):
            return None
    return docs


def _write_backtest_cache(base,strategy,manifest,docs):
    # The cache is expendable. The daily files and summary remain the authority.
    # Do not make a successful export/read fail because a cache cannot be written.
    if not manifest or [f"{doc['date']}.json" for doc in docs]!=[item[0] for item in manifest]:
        return
    try:
        atomic_json(base/_PACK_NAME,dict(version=1,strategy=strategy,manifest=manifest,
            digest=hashlib.sha256(_encode_json(docs)).hexdigest(),docs=docs))
    except (OSError,TypeError,ValueError):
        LOG.warning("Historical performance cache could not be saved")


def read_days(base,strategy,mode,start=None,end=None):
    if mode!="backtest":
        # Forward records are private and reconciled on every read.
        return _read_days_strict(base,strategy,mode,start,end)
    with _CACHE_LOCK:
        try:
            manifest=_daily_manifest(base)
            key=_cache_key(base,strategy)
            cached=_BACKTEST_CACHE.get(key)
            if cached and cached[0]==manifest:
                _BACKTEST_CACHE.move_to_end(key)
                docs=cached[1]
            else:
                _BACKTEST_CACHE.pop(key,None)
                try:
                    docs=_validate_pack(base,strategy,manifest)
                except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
                    docs=None
                if docs is not None and _daily_manifest(base)==manifest:
                    _remember_backtest(key,manifest,docs)
                else:
                    # A range request continues to validate only its selected
                    # dates, as before, when no complete cache exists.
                    docs=_read_days_strict(base,strategy,mode,start,end)
                    if start or end or _daily_manifest(base)!=manifest:
                        return docs
                    _remember_backtest(key,manifest,docs)
                    _write_backtest_cache(base,strategy,manifest,docs)
                    return docs
            # Never expose cached mutable docs to callers; comparison adds a
            # date-range-dependent running_total to them on every request.
            return deepcopy([doc for doc in docs if not ((start and doc["date"]<start) or (end and doc["date"]>end))])
        except OSError:
            return _read_days_strict(base,strategy,mode,start,end)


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
        try:
            # Re-read the actual written files with a stable inventory before
            # associating a packed copy with their metadata. Export is an
            # explicit, infrequent operation; GET remains fast afterwards.
            manifest=_daily_manifest(base)
            verified=_read_days_strict(base,strategy,"backtest")
            if _daily_manifest(base)==manifest:
                _write_backtest_cache(base,strategy,manifest,verified)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,ArithmeticError):
            LOG.warning("Historical performance cache could not be prepared")
        return summary
