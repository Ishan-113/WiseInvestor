"""V55 adapters for the shared performance format; no price fetch/order logic."""
import json
import logging
import os
from datetime import date, datetime, timedelta, time
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from ..models import PaperFill
from .schema import IST, dec, money
from .storage import LOCK, folder, write_day, write_backtest, rebuild, read_days, _rebuild_from_validated_days
from .summary import summarize
from . import matched_report

STRATEGY = "v55_long"
ARCHIVE = Path(__file__).resolve().parent.parent/"v55"/"v55_sma9_backtest.json"
WALLETS = (20000,100000,300000,500000)
LOG = logging.getLogger(__name__)


def root():
    return Path(getattr(settings,"STRATEGY_PERFORMANCE_ROOT",
            Path(os.environ.get("LOCALAPPDATA",Path.home()))/"WiseInvestor"/"performance"))


def archive_base():
    return folder(root(),"backtest",STRATEGY)


def forward_base(org_id,user_id,wallet):
    if int(wallet) not in WALLETS or min(int(org_id),int(user_id)) <= 0:
        raise ValueError("Invalid forward-test scope")
    # Private per-subscriber/wallet roots prevent combining four virtual accounts.
    return folder(root()/"private"/str(int(org_id))/str(int(user_id))/str(int(wallet)),"forward",STRATEGY)


def timestamp(day, clock):
    t = datetime.fromisoformat(f"{day}T{clock}")
    return t.replace(tzinfo=IST).isoformat()


def normalized(*,trade_id,day,symbol,entry_time,entry,stop,target,exit_time,exit_price,qty,partial_qty=0,
               partial_time=None,partial_price=None,gross=None,charges=None,net=None,source,client_id=None,wallet=None,reason=None):
    e, x = dec(entry),dec(exit_price)
    qty,partial_qty=int(qty),int(partial_qty or 0)
    entry_stamp=timestamp(day,entry_time)
    exit_stamp=timestamp(day,exit_time)
    source_exit_stamp=exit_stamp
    def simulated_boundary(stamp_value):
        if source!="forward_simulation":
            return stamp_value
        t=datetime.fromisoformat(stamp_value)
        if t<datetime.fromisoformat(entry_stamp) and stamp_value[:16]==entry_stamp[:16]:
            # The recorded label names a completed minute interval. Preserve
            # source label and use its endpoint if the entry was inside it.
            return (t+timedelta(minutes=1)).isoformat()
        return stamp_value
    exit_stamp=simulated_boundary(exit_stamp)
    legs=[]
    if partial_qty:
        legs.append(dict(qty=partial_qty,price=str(dec(partial_price)),time=simulated_boundary(timestamp(day,partial_time))))
    legs.append(dict(qty=qty-partial_qty,price=str(x),time=exit_stamp))
    proceeds=sum(dec(l["price"])*l["qty"] for l in legs)
    raw_gross=proceeds-e*qty
    holding=(datetime.fromisoformat(exit_stamp)-datetime.fromisoformat(entry_stamp)).total_seconds()/60
    return dict(trade_id=str(trade_id),entry_time=entry_stamp,tradingsymbol=symbol,underlying=symbol,
        expiry=None,strike=None,option_type=None,side="BUY",group_service=None,client_id=client_id,
        qty=qty,entry_price=money(e),exit_time=exit_stamp,exit_qty=qty,exit_price=money(proceeds/qty),
        gross_pnl=money(raw_gross if gross is None else gross),charges=money(charges),net_pnl=money(net),
        broker=None,strategy=STRATEGY,execution_source=source,holding_minutes=money(holding),order_ids=[],
        stop=money(stop),target=money(target),exit_reason=reason,wallet=wallet,
        source_entry_price=str(e),exit_legs=legs,final_exit_price=money(x),source_exit_time=source_exit_stamp,
        exit_time_precision="simulated_minute_boundary")


def normalize_backtest_rows(raw_rows):
    return [normalized(trade_id=f"v55-archive-{r['date']}-{r['ticker']}-{r['slot']}",day=r["date"],
        symbol=r["ticker"],entry_time=r["entry_time"],entry=r["entry"],stop=r["stop"],target=r["target"],
        exit_time=r["exit_time"],exit_price=r["exit"],qty=r["shares"],partial_qty=r["partial_qty"],
        partial_time=r["partial_time"],partial_price=r["partial_price"],charges=dec(r["entry"])*r["shares"]*Decimal(".002"),
        net=r["net"],source="historical_simulation",reason=r["reason"]) for r in raw_rows]


def archive_rows():
    return normalize_backtest_rows(json.loads(ARCHIVE.read_text(encoding="utf-8"))["trades"])


def export_archive(start=None,end=None,base=None):
    rows=archive_rows()
    if start: rows=[r for r in rows if r["entry_time"][:10]>=str(start)]
    if end: rows=[r for r in rows if r["entry_time"][:10]<=str(end)]
    # Full historical exchange coverage is not established by a trade ledger.
    # Do not imply every absent date was an eligible no-trade date.
    return write_backtest(base or archive_base(),STRATEGY,rows,starting_capital=100000)


def db_rows(org_id,user_id,wallet,day=None,start=None,end=None):
    q=PaperFill.objects.filter(call__organization_id=org_id,user_id=user_id,wallet=wallet).select_related("call")
    if day is not None:
        q=q.filter(call__day=day)
    if start: q=q.filter(call__day__gte=start)
    if end: q=q.filter(call__day__lte=end)
    rows=[]
    for f in q.order_by("placed_at","pk"):
        r=f.settlement
        if r.get("remaining")!=0 or not r.get("exit_time") or r.get("exit_price") is None:
            continue
        rows.append(normalized(trade_id=f"paper-fill-{f.pk}",day=str(f.call.day),
            symbol=f.call.symbol,entry_time=f.placed_at.astimezone(IST).strftime("%H:%M:%S"),
            entry=f.price,stop=f.call.stop,target=f.call.target,exit_time=r["exit_time"],exit_price=r["exit_price"],
            qty=f.quantity,partial_qty=r.get("partial_qty",0),partial_time=r.get("partial_time"),
            partial_price=r.get("partial_price"),gross=r.get("gross"),charges=r.get("costs"),net=r.get("net"),
            source="forward_simulation",client_id=str(f.user_id),wallet=f.wallet,reason=r.get("reason")))
    return rows


def coverage(org_id, docs, start=None, end=None, db_dates=()):
    """Use known NSE calendar and actual journal evidence, not inferred zeroes."""
    from ..v55 import portal, scheduler
    from types import SimpleNamespace
    folder_path=portal.journal(SimpleNamespace(pk=org_id))
    observed=set()
    for suffix in (".json",".started",".error"):
        for f in folder_path.glob("*"+suffix):
            try: observed.add(date.fromisoformat(f.stem))
            except ValueError: continue
    if not observed:
        return dict(missing_days=None,known_no_trade=[],coverage="No scanner coverage established")
    now=datetime.now(IST)
    first=max(min(observed),date.fromisoformat(start)) if start else min(observed)
    last=now.date() if now.time()>=time(15,30) else now.date()-timedelta(days=1)
    if end: last=min(last,date.fromisoformat(end))
    expected=set()
    for i in range(max(0,(last-first).days+1)):
        day=first+timedelta(days=i)
        if scheduler.trading_day(day,automatic=True): expected.add(day.isoformat())
    filed={d["date"] for d in docs}
    no_trade=set()
    for text in expected-filed:
        day=date.fromisoformat(text)
        state=portal.snapshot(folder_path,day)
        if state.get("complete") is True and not state.get("invalid") and text not in db_dates:
            no_trade.add(text)
    return dict(missing_days=sorted(expected-filed-no_trade),known_no_trade=sorted(no_trade),
                coverage="Known NSE calendar since first scan; no-trade means complete journal and no exported closed fills in this wallet.")


def export_forward(org_id,user_id,wallet,day):
    base=forward_base(org_id,user_id,wallet)
    with LOCK:
        # Read the closed fills once, so today's rows and coverage use the same DB snapshot.
        all_rows=db_rows(org_id,user_id,wallet)
        rows=[r for r in all_rows if r["entry_time"][:10]==str(day)]
        doc=write_day(base,STRATEGY,"forward",day,rows)
        # Re-read and validate every saved document once. Reconciliation, coverage and
        # summary operate on that exact snapshot rather than racing separate reads.
        stored=read_days(base,STRATEGY,"forward")
        if doc:
            actual=next(d for d in stored if d["date"]==str(day))
            if actual["trades"]!=rows:
                raise ValueError("DB/JSON trade mismatch")
        checks=coverage(org_id,stored,db_dates={r["entry_time"][:10] for r in all_rows})
        expected=(set(checks["missing_days"])|set(checks["known_no_trade"])) if checks["missing_days"] is not None else None
        return _rebuild_from_validated_days(base,STRATEGY,"forward",stored,starting_capital=wallet,expected_days=expected,known_no_trade=checks["known_no_trade"])


def safe_export(org_id,user_id,wallet,day):
    try:
        export_forward(org_id,user_id,wallet,day)
    except Exception:
        # Reporting must never block a scanner or alter an execution/settlement.
        LOG.exception("V55 performance export failed (scope/date only)")


def export_all(day):
    """Final catch-up; all previous export scopes with rows or historical files."""
    q=PaperFill.objects.filter(call__day=day)
    scopes=set(q.values_list("call__organization_id","user_id","wallet"))
    completed,failed=0,0
    for org_id,user_id,wallet in sorted(scopes):
        try:
            export_forward(org_id,user_id,wallet,day)
            completed+=1
        except Exception:
            failed+=1
            LOG.exception("Forward-test export failed for one scope")
    if failed:
        raise RuntimeError(f"{failed} forward export scopes failed; {completed} succeeded")
    return completed


def comparison(org_id,user_id,wallet,start=None,end=None,*,matched=False):
    """Read persisted files, independently reconcile current DB rows to JSON."""
    sources={}
    if matched:
        corrected = matched_report.backtest_section(root(),start,end)
        if corrected is not None:
            sources["backtest"] = corrected
    for mode,base,capital in (("backtest",archive_base(),100000),
            ("forward",forward_base(org_id,user_id,wallet),wallet)):
        if mode in sources:
            continue
        docs=read_days(base,STRATEGY,mode,start,end)
        rows=[r for doc in docs for r in doc["trades"]]
        summary=summarize(rows,capital)
        summary_mismatch=False
        stored_path=base/"summary.json"
        if not start and not end and stored_path.is_file():
            stored=json.loads(stored_path.read_text(encoding="utf-8"))
            summary_mismatch=any(stored.get(key)!=summary.get(key) for key in ("total_trades","wins","losses","net_pnl","gross_pnl","max_drawdown","drawdown_curve"))
            if not summary_mismatch:
                summary=stored
        running=Decimal(0)
        for doc in docs:
            metric=doc["summary"]["net_pnl"] if summary["pnl_basis"]=="net" else doc["summary"]["gross_pnl"]
            running+=dec(metric)
            doc["running_total"]=money(running)
        sources[mode]=dict(summary=summary,days=docs,export_ready=(base/"summary.json").is_file(),summary_mismatch=summary_mismatch)
    db=db_rows(org_id,user_id,wallet,start=start,end=end)
    by_id={r["trade_id"]:r for r in db}
    saved={r["trade_id"]:r for doc in sources["forward"]["days"] for r in doc["trades"]}
    mismatches=sorted({(by_id.get(i) or saved[i])["entry_time"][:10] for i in set(by_id)|set(saved) if by_id.get(i)!=saved.get(i)})
    sources["forward"]["checks"]=dict(db_trades=len(db),json_trades=len(saved),mismatched_days=mismatches,**coverage(org_id,sources["forward"]["days"],start,end,{r["entry_time"][:10] for r in db}))
    if "checks" not in sources["backtest"]:
        sources["backtest"].update(
            checks=dict(coverage="Trade dates only; unclassified archive days are not treated as no-trade days."),
            report_version=matched_report.LEGACY_VERSION, cost_model=matched_report.LEGACY_COST_MODEL,
            reference_capital=100000)
    return dict(strategy=STRATEGY,wallet=wallet,from_date=start,to_date=end,**sources)
