"""Private local Hybrid market-data observations. No publication or order APIs.

Complete scoped causal inputs are required. Historical archive parity and
original-priority evidence fail closed; no missing inputs are inferred.
"""
import csv
import datetime as dt
import io
import json
import math
import os
from pathlib import Path
import threading
import time

import requests
from django.conf import settings
from django.db import close_old_connections
from apps.marketdata.local_kite_quotes import active_local_kite_session
from apps.organizations.risk_controls import blocked_scopes
from ..scanner_journal import owner_gone
from ..v55 import paper
from ..v55.scheduler import trading_day
from .forward_decisions import inspect_prefix


class Blocked(Exception):
    pass


class OriginalQualified(Exception):
    pass


class Stopped(Exception):
    pass


_commit_transition=threading.Lock()


def root():
    return Path(os.environ.get("LOCALAPPDATA",Path.home())) / "WiseInvestor" / "HybridPaper"


def path(org_id, day):
    return root()/str(int(org_id))/(str(day)+".json")


def read_state(org_id, day):
    p=path(org_id,day)
    try:
        state=json.loads(p.read_text(encoding="utf8"))
        if (state.get("day")!=str(day) or state.get("organization")!=int(org_id)
                or not isinstance(state.get("entries"),list) or not isinstance(state.get("counts"),dict)
                or not isinstance(state.get("shortlist",[]),list)):
            raise ValueError("Journal identity invalid")
        locked=p.with_suffix(".lock").exists()
        state["retryable"]=bool(state.get("status")=="blocked" and not state["entries"] and not locked and not p.with_suffix(".stop").exists())
        if locked and state.get("worker_pid")!=os.getpid():
            retryable=(state.get("status") in ("running","blocked") and not state["entries"]
                       and not p.with_suffix(".stop").exists() and owner_gone(state.get("worker_pid")))
            state=dict(state,status="blocked",reason="Previous worker lock retained after server restart; review before retrying.",retryable=retryable)
        elif locked and p.with_suffix(".stop").exists():
            state=dict(state,status="stopping",reason="Stop requested; in-flight read may finish, but no new observations or later reads will be accepted.")
        elif state.get("status")=="running" and not locked:
            state=dict(state,status="blocked",reason="Worker interrupted; journal retained.",
                       retryable=not state["entries"] and owner_gone(state.get("worker_pid")) and not p.with_suffix(".stop").exists())
        return state
    except FileNotFoundError:
        if p.with_suffix(".lock").exists():
            return dict(status="blocked",reason="Start lock present but worker journal unconfirmed; local review required.",entries=[],counts={})
        return dict(status="not_started",reason="No Hybrid paper scan has been started today.",entries=[],counts={})
    except (OSError,ValueError,TypeError,AttributeError):
        return dict(status="blocked",reason="Invalid or unreadable Hybrid journal; retained for review.",entries=[],counts={})


def _save(p,state,*,best_effort=False):
    from ..scanner_journal import write_json
    return write_json(p,state,best_effort=best_effort,allow_nan=False)


def _guard(org,user,p):
    if p.with_suffix(".stop").exists():
        raise Stopped("Paper scan stopped by analyst.")
    from ..v55.portal import _analyst_kite_membership
    if not _analyst_kite_membership(user,org):
        raise Blocked("Active same-organization research analyst required.")
    if not settings.DEBUG or blocked_scopes(user.pk,(org.pk,),v55=True):
        raise Blocked("Local pilot unavailable or trading pause active.")
    session=active_local_kite_session()
    if not session or session[2]!=org.pk:
        raise Blocked("Connect the same organization's market data through Super Admin first.")


def kite_observations(org_id, start, progress, guard):
    """Read-only scoped provider adapter; validated archive inputs only.

    No fetch occurs merely by viewing the RA desk.
    """
    from ..v55.portal import _kite_transition
    pinned=active_local_kite_session()
    if not pinned or pinned[2]!=org_id:
        raise Blocked("Verified same-organization Kite session required.")
    def provider_guard():
        guard()
        now=paper.now()
        if now.date()!=start.date() or paper.offset(now)>=282:
            raise Blocked("Hybrid entry observation window expired; no later provider reads.")
        # Keep the identity in memory only. The read closure captures the token;
        # reconnecting even in the same org invalidates this worker's identity.
        if active_local_kite_session()!=pinned:
            raise Blocked("Scoped Kite session changed; restart readiness with the new session.")
    # The durable worker lock blocks reconnects. Keep provider I/O outside
    # the start/reconnect mutex and recheck identity at dispatch and return.
    with _kite_transition:
        provider_guard()
        broker_read=paper.connect(org_id,require_scoped=True)
        provider_guard()
    def read(which,**params):
        provider_guard()
        result=broker_read(which,_before_request=provider_guard,**params)
        provider_guard()
        return result
    read.opening_scope=getattr(broker_read,"opening_scope",None)
    read.opening_guard=provider_guard
    progress("Loading NSE equity universe")
    master=csv.DictReader(io.StringIO(read("instruments/NSE")))
    stocks=paper.equity_tokens(master)
    provider_guard()
    response=requests.get("https://archives.nseindia.com/content/equities/EQUITY_L.csv",timeout=15,allow_redirects=False)
    provider_guard()
    response.raise_for_status()
    if response.status_code!=200:raise Blocked("Official NSE equity universe unavailable.")
    expected={r["SYMBOL"].strip() for r in csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")),skipinitialspace=True)
              if r["SERIES"].strip()=="EQ"}
    symbols=sorted(stocks.keys() & expected)
    progress("Equity universe reconciled",universe=len(expected),mapped=len(symbols),unmapped=len(expected-set(symbols)))
    if len(expected)<1000 or len(symbols)<1000 or set(symbols)!=expected:
        raise Blocked("Incomplete NSE equity universe; original-signal priority cannot be established.")
    progress("Waiting for completed opening candle")
    heartbeat=time.monotonic()
    while paper.now()<start+dt.timedelta(minutes=15,seconds=4):
        provider_guard();time.sleep(1)
        if time.monotonic()-heartbeat>=30:
            progress("Waiting for completed opening candle");heartbeat=time.monotonic()
    def check(message,**counts):
        provider_guard()
        progress(message,**counts)
    check("Checking fresh opening quotes")
    quotes,gaps,diagnostics=paper.collect_shared_opening_quotes(read,symbols,start,check)
    check("Opening quote freshness checked",checked=len(symbols),fresh_quotes=len(quotes),quote_gaps=len(gaps),recovered_quotes=diagnostics["recovered_count"])
    # A later session high and cumulative volume are upper bounds only.
    # Never substitute them for a qualifying 09:15-09:30 candle.
    watch={s:q["ohlc"]["close"] for s,q in quotes.items()
           if q["ohlc"]["high"]>=max(100,(1.04-1e-9)*q["ohlc"]["close"]) and q["volume"]>100000}
    originals={}
    eligible=incomplete=checked=0
    shortlist=[]
    candidates={}
    check("Checking completed opening momentum",potential=len(watch),shortlist=shortlist)
    for s,prev in sorted(watch.items()):
        check("Checking completed opening momentum",opening_checked=checked,opening_eligible=eligible,opening_gaps=incomplete,shortlist=shortlist)
        d=paper.opening_bars(read,stocks[s],start)
        checked+=1
        if set(d)!={0,1,2}:
            incomplete+=1;outcome="Opening data incomplete"
        else:
            o,h,l,c,v=paper.bar([d[k] for k in range(3)])
            if not paper.opening_bar_exclusion(d) and 1.04<=c/prev<=1.10:
                originals[s]=(stocks[s],prev,d)
            if c>100 and v>100000 and 1.04-1e-9<=c/prev<=1.10+1e-9 and c>o and c>(h+l)/2 and h>l:
                eligible+=1;outcome="Opening momentum passed"
                if c*v>=75e7:
                    candidates[s]=(stocks[s],prev,d)
            else:outcome="Opening momentum rejected"
        shortlist.append(dict(symbol=s,outcome=outcome))
    check("Opening momentum readiness checked",opening_checked=checked,opening_eligible=eligible,opening_gaps=incomplete,shortlist=shortlist)
    if incomplete:
        raise Blocked("Incomplete opening candle data; no fallback permitted.")
    if gaps:
        unresolved=dict(gaps)
        paper.recover_opening_exclusions(read,stocks,start,unresolved,{},diagnostics,set(),
                                         start+dt.timedelta(minutes=282))
        check("Checking opening gaps against completed candles",opening_unresolved=len(unresolved),
              candle_exclusions=len(gaps)-len(unresolved))
        if unresolved:
            raise Blocked("Incomplete opening evidence for "+str(len(unresolved))+" equities; no fallback permitted.")
    from .live_fallback import observe
    yield from observe(org_id,start,symbols,candidates,read,progress,provider_guard,originals=originals)


def inherited_long_observations(org, clock, forward_state):
    """Hybrid's original arm uses the same verified, same-day Long observation.

    No independent fallback, actual fill, live sizing or publication is implied.
    Retain a recorded observation after the entry window with an expired badge.
    """
    from ..v55.portal import journal, snapshot, signals, _scanner_stamp
    if forward_state.get("status") not in {"running", "stopping", "complete", "blocked", "stopped"}:
        return []
    active = active_local_kite_session()
    if not active or active[2] != org.pk:
        return []
    folder = journal(org)
    if not (folder / f"{clock.date()}.started").is_file():
        return []
    state = snapshot(folder, clock.date())
    if (state.get("market_source")!=paper.SCOPED_SOURCE or state.get("organization")!=org.pk
            or state.get("day")!=str(clock.date()) or state.get("coverage_complete") is not True):
        return []
    if state.get("invalid") or any(state.get(k) for k in ("sample", "synthetic", "is_sample")):
        return []
    try:
        asof = _scanner_stamp(state.get("asof"))
        if asof.date() != clock.date() or asof > clock:
            return []
    except (ValueError, TypeError):
        return []
    out = []
    for trade in signals(state):
        evidence = trade.get("evidence")
        if trade.get("duplicate") or trade.get("historical_only") or not isinstance(evidence, dict) or evidence.get("source") != "kite_historical_candles" or not evidence.get("pattern"):
            continue
        try:
            beginning = dt.datetime.combine(clock.date(), dt.time.fromisoformat(trade["entry_time"]), paper.IST)
            closed = _scanner_stamp(evidence["signal_at"])
            observed = _scanner_stamp(evidence["observed_at"])
            prices = [trade[k] for k in ("stop", "entry", "target")]
            if not (15 <= paper.offset(beginning) < 25 and closed == beginning + dt.timedelta(minutes=1)
                    and closed <= asof <= clock and closed <= observed <= clock and (observed-closed).total_seconds() <= 90
                    and all(type(v) in (float, int) and math.isfinite(v) for v in prices) and 0 < prices[0] < prices[1] < prices[2]
                    and all(trade[k] == evidence[k] for k in ("stop", "entry", "target"))):
                continue
            out.append(dict(ticker=trade["ticker"], stop=prices[0], entry=prices[1], target=prices[2],
                observed_at=observed.strftime("%H:%M:%S IST"), signal_at=closed.strftime("%H:%M:%S IST"),
                expired=(clock-closed).total_seconds()>90 or trade.get("reason")!="pending" or paper.offset(clock)>=25))
        except (TypeError, ValueError, KeyError, OverflowError):
            continue
    return out


def worker(org,user,p,capital,source=None):
    try:
        state=json.loads(p.read_text(encoding="utf8"))
        if state.get("organization")!=org.pk or state.get("day")!=str(paper.now().date()):raise ValueError()
    except (OSError,ValueError,TypeError,AttributeError):
        p.with_suffix(".lock").unlink(missing_ok=True)
        close_old_connections()
        return
    launched=paper.now()
    start=launched.replace(hour=9,minute=15,second=0,microsecond=0)
    pinned=active_local_kite_session()
    seen={}
    def guard():
        clock=paper.now()
        if clock.date()!=start.date() or clock.hour<6 or paper.offset(clock)>375:
            raise Blocked("Paper session date or market-time boundary crossed.")
        _guard(org,user,p)
        if active_local_kite_session()!=pinned:
            raise Blocked("Scoped Kite session changed; restart readiness with the new session.")
    def progress(reason,**counts):
        guard()
        state.update(reason=reason,updated_at=paper.now().isoformat())
        # Never store raw quotes, error bodies, session details or credentials.
        state["counts"].update({k:v for k,v in counts.items() if type(v) is int and 0<=v<=1000000})
        if "shortlist" in counts:
            rows=counts["shortlist"]
            allowed={"Opening data incomplete","Opening momentum passed","Opening momentum rejected"}
            if (not isinstance(rows,list) or len(rows)>10000 or any(not isinstance(row,dict) or set(row)!={"symbol","outcome"}
                    or not isinstance(row["symbol"],str) or not 1<=len(row["symbol"])<=50 or row["outcome"] not in allowed for row in rows)
                    or len({row["symbol"] for row in rows})!=len(rows)):
                raise Blocked("Invalid readiness shortlist evidence.")
            state["shortlist"]=[dict(row) for row in rows]
        _save(p,state,best_effort=True)
    try:
        guard()
        source=source or kite_observations
        for observation in source(org.pk,start,progress,guard):
            guard()
            day=observation["day"];last=observation["last"]
            now=paper.now();closed=start+dt.timedelta(minutes=last+1)
            age=(now-closed).total_seconds()
            if day!=str(start.date()) or now.date()!=start.date() or not 0<=age<=90:
                raise Blocked("Completed-minute observation stale, future-dated or wrong session.")
            if last<=state.get("last_completed",14):
                raise Blocked("Duplicate or non-monotonic minute observation.")
            result=inspect_prefix(day,last,observation["symbols"],observation["original"],observation["fallback"],capital=capital)
            if result["status"]=="blocked":
                raise Blocked(result["reason"])
            selected={(t["ticker"],t["minute"]):t for t in result["entries"]}
            if any(selected.get(key)!=value for key,value in seen.items()):
                raise Blocked("Prior theoretical entry no longer matches; journal retained without rewrite.")
            # Stop request and immutable observation commit are serialized in
            # the single local debug worker process. In-flight calculations
            # cannot commit a new observation after stop is accepted.
            with _commit_transition:
                guard()
                now=paper.now()
                if now.date()!=start.date() or not 0 <= (now-closed).total_seconds() <= 90:
                    raise Blocked("Completed-minute observation expired before commit.")
                market_source=source is kite_observations and observation.get("verified_source")=="kite-hybrid-verified-prefix"
                if market_source: state["market_source"]=observation["verified_source"]
                new_entries = False
                closed_keys=set(result["closed"])
                for row in state["entries"]:
                    if row["kind"]=="market-derived entry observation" and (row["ticker"],row["minute"]) in closed_keys:
                        row["kind"]="closed observation"
                for key,t in selected.items():
                    if key not in seen:
                        seen[key]=t
                        kind="theoretical paper entry"
                        if market_source:
                            if t["minute"]<last or launched>closed or paper.offset(now)>last+1:
                                kind="historical only"
                                state["counts"]["missed_entries"]=state["counts"].get("missed_entries",0)+1
                            elif key in closed_keys:
                                kind="closed observation"
                            else:
                                kind="market-derived entry observation"
                                new_entries=True
                        state["entries"].append(dict(t,observed_at=now.isoformat(),kind=kind))
                state["last_completed"]=last
                state.update(reason="Completed-minute paper entry projections",updated_at=now.isoformat())
                state["counts"].update(observations=state["counts"].get("observations",0)+1,projected_entries=len(seen))
                _save(p,state)
                if market_source and new_entries:
                    from .publication import auto_publish
                    auto_publish(org,user,now)
        guard()
        if not state["counts"].get("observations"):
            raise Blocked("Paper source ended without a complete observation.")
        state.update(status="complete",reason="Market observation source completed; no fills or P&L inferred." if state.get("market_source") else "Paper observation source completed; no fills or P&L inferred.")
    except OriginalQualified as exc:
        state.update(status="complete",reason=str(exc))
    except Stopped as exc:
        state.update(status="stopped",reason=str(exc))
    except Blocked as exc:
        state.update(status="blocked",reason=str(exc))
    except paper.ProviderHTTPError as exc:
        state.update(status="blocked",reason=f"Kite HTTP {exc.status} during {state['reason']}")
    except Exception as exc:
        # Exception type only: provider error body could contain secrets.
        state.update(status="blocked",reason="Paper readiness failed: "+type(exc).__name__+" during "+state["reason"])
    finally:
        state["updated_at"]=paper.now().isoformat()
        try:
            with _commit_transition:
                if p.with_suffix(".stop").exists() and state["status"]=="complete":
                    state.update(status="stopped",reason="Paper scan stopped by analyst.")
                try:_save(p,state)
                finally:p.with_suffix(".lock").unlink(missing_ok=True)
        finally:close_old_connections()


def start_scan(org,user,capital):
    from ..v55.portal import _kite_transition
    with _kite_transition:
        return _start_scan(org,user,capital)


def _start_scan(org,user,capital):
    clock=paper.now();day=clock.date();p=path(org.pk,day)
    if capital not in (20000,100000):return "Choose a valid paper reference capital."
    if not settings.DEBUG or not trading_day(day,automatic=True):return "NSE is closed or its calendar is unverified."
    if clock.hour<6 or paper.offset(clock)>=282:return "Start paper readiness from 06:00 to before 13:57 IST."
    try:_guard(org,user,p)
    except (Blocked,Stopped) as exc:return str(exc)
    claim=p.with_suffix(".claim")
    lock=p.with_suffix(".lock")
    try:
        p.parent.mkdir(parents=True,exist_ok=True)
        claim.touch(exist_ok=False)
    except OSError:return "A Hybrid paper scan has already been launched today or the journal is unavailable."
    owned=False
    try:
        # Every launcher must hold this claim before rechecking a dead owner.
        # Reuse the stale lock in place, never race another claimant to unlink it.
        if (p.exists() or lock.exists()) and not read_state(org.pk,day).get("retryable"):
            return "A Hybrid paper scan has already been launched today; its journal is retained."
        attempt=1
        if p.exists():
            old_text=p.read_text(encoding="utf8");old=json.loads(old_text)
            if ((old.get("status") not in ("running","blocked"))
                    or ((lock.exists() or old["status"]=="running") and not owner_gone(old.get("worker_pid")))
                    or old.get("entries")!=[] or old.get("organization")!=org.pk
                    or old.get("day")!=str(day) or type(old.get("attempt")) is not int or old["attempt"]<1
                    or p.with_suffix(".stop").exists()):
                raise Blocked("Today's existing journal is retained.")
            with p.with_suffix(f".attempt-{old['attempt']}.json").open("x",encoding="utf8") as archived:
                archived.write(old_text)
                archived.flush()
                os.fsync(archived.fileno())
            attempt=old["attempt"]+1
        if not lock.exists():
            lock.touch(exist_ok=False)
        owned=True
        _save(p,dict(day=str(day),organization=org.pk,capital=capital,status="running",reason="Preparing private paper readiness",counts={},entries=[],shortlist=[],attempt=attempt,worker_pid=os.getpid(),updated_at=clock.isoformat()))
        threading.Thread(target=worker,args=(org,user,p,capital),daemon=True,name="hybrid-paper-readiness").start()
    except (RuntimeError,OSError,Blocked,ValueError,TypeError,AttributeError):
        if owned:lock.unlink(missing_ok=True)
        return "Hybrid paper worker could not start; journal retained for review."
    finally:
        claim.unlink(missing_ok=True)
    return None


def stop_scan(org):
    p=path(org.pk,paper.now().date())
    with _commit_transition:
        if not p.with_suffix(".lock").exists():return "No running Hybrid paper scan."
        if read_state(org.pk,paper.now().date()).get("status")=="blocked":return "Worker lock requires local review; no active scan confirmed."
        try:p.with_suffix(".stop").touch(exist_ok=True)
        except OSError:return "Paper stop could not be recorded; check journal permissions."
    return None
