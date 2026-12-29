"""Private local Hybrid paper-readiness worker. No order APIs.

The installed Kite adapter currently verifies opening readiness, not complete
frozen snapshot provenance. A complete causal snapshot source may yield
observations to the exact offline decision adapter; no inferred missing inputs.
"""
import datetime as dt
import json
import logging
import os
from pathlib import Path
import threading
import time

from django.conf import settings
from django.db import close_old_connections
from apps.marketdata.local_kite_quotes import active_local_kite_session
from apps.organizations.risk_controls import blocked_scopes
from ..v55 import paper
from ..v55.scheduler import trading_day
from .forward_decisions import inspect_prefix


class Blocked(Exception):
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
            state=dict(state,status="blocked",reason="Previous worker lock retained after server restart; review before retrying.",retryable=False)
        elif locked and p.with_suffix(".stop").exists():
            state=dict(state,status="stopping",reason="Stop requested; in-flight read may finish, but no new observations or later reads will be accepted.")
        elif state.get("status")=="running" and not locked:
            state=dict(state,status="blocked",reason="Worker interrupted; journal retained.",retryable=False)
        return state
    except FileNotFoundError:
        if p.with_suffix(".lock").exists():
            return dict(status="blocked",reason="Start lock present but worker journal unconfirmed; local review required.",entries=[],counts={})
        return dict(status="not_started",reason="No Hybrid paper scan has been started today.",entries=[],counts={})
    except (OSError,ValueError,TypeError,AttributeError):
        return dict(status="blocked",reason="Invalid or unreadable Hybrid journal; retained for review.",entries=[],counts={})


def _save(p,state):
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state,allow_nan=False),encoding="utf8")
    tmp.replace(p)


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
        raise Blocked("Connect the same organization's Kite market-data session first.")


def kite_observations(org_id, start, progress, guard):
    """Authorized read-only readiness adapter; no source parity is assumed.

    Reuses V55's quote freshness and 5m candle parser. Report exact actual data
    counts but do not construct fake EMA200/prior-close features. No fetch is
    performed merely by viewing the RA desk.
    """
    from ..v55.portal import _kite_transition, paper_monitoring_active
    pinned=active_local_kite_session()
    if not pinned or pinned[2]!=org_id:
        raise Blocked("Verified same-organization Kite session required.")
    opening_phase = True
    def provider_guard():
        guard()
        now=paper.now()
        if now.date()!=start.date() or paper.offset(now)>=(25 if opening_phase else 360):
            raise Blocked("Opening readiness window expired; no later provider reads.")
        # Keep the identity in memory only. The read closure captures the token;
        # reconnecting even in the same org invalidates this worker's identity.
        if active_local_kite_session()!=pinned:
            raise Blocked("Scoped Kite session changed; restart readiness with the new session.")
        if paper_monitoring_active():
            raise Blocked("Original V55 is using the scoped market-data reader; independent Hybrid readiness is paused to avoid competing requests.")
    # A single request shares the existing V55 start transition. Do not own
    # this lock across waits or a complete scan: the original scanner wins.
    with _kite_transition:
        provider_guard()
        broker_read=paper.connect(org_id,require_scoped=True)
        provider_guard()
    def read(which,**params):
        with _kite_transition:
            provider_guard()
            return broker_read(which,**params)
    progress("Loading NSE equity universe")
    from . import features
    def guarded_read(path):
        data = read(path)
        provider_guard()
        return data
    universe = features.reconcile_nse_eq_universe(guarded_read)
    provider_guard()
    stocks = universe["mapped"]
    symbols = sorted(stocks)
    progress("Equity universe reconciled", universe=universe["nse_eq_count"], mapped=len(symbols),
             unmapped=len(universe["missing_from_kite"]))
    if universe["missing_from_kite"]:
        raise Blocked("Incomplete NSE equity universe; original-signal priority cannot be established.")
    progress("Waiting for completed opening candle")
    heartbeat=time.monotonic()
    while paper.now()<start+dt.timedelta(minutes=15,seconds=4):
        provider_guard();time.sleep(1)
        if time.monotonic()-heartbeat>=30:
            progress("Waiting for completed opening candle");heartbeat=time.monotonic()
    def check(message,**counts):
        provider_guard()
        if paper.offset(paper.now())>=25:
            raise Blocked("Opening readiness ran past 09:40; no complete original window evidence.")
        progress(message,**counts)
    check("Checking fresh opening quotes")
    quotes,gaps,diagnostics=paper.collect_opening_quotes(read,symbols,start,check)
    check("Opening quote freshness checked",fresh_quotes=len(quotes),quote_gaps=len(gaps),recovered_quotes=diagnostics["recovered_count"])
    if gaps:
        raise Blocked("Missing or stale quotes in original universe; fallback not permitted.")
    watch={s:q["ohlc"]["close"] for s,q in quotes.items()
           if q["ohlc"]["high"]>=max(100,1.04*q["ohlc"]["close"]) and q["volume"]>100000}
    eligible=incomplete=checked=0
    shortlist=[]
    check("Checking completed opening momentum",potential=len(watch),shortlist=shortlist)
    for s,prev in sorted(watch.items()):
        check("Checking completed opening momentum",opening_checked=checked,opening_eligible=eligible,opening_gaps=incomplete,shortlist=shortlist)
        d=paper.candles(read,stocks[s],start,15,5).get(start.date(),{})
        checked+=1
        if set(d)!={0,1,2}:
            incomplete+=1;outcome="Opening data incomplete"
        else:
            o,h,l,c,v=paper.bar([d[k] for k in range(3)])
            if c>100 and v>100000 and 1.04-1e-9<=c/prev<=1.10+1e-9 and c>o and c>(h+l)/2 and h>l:
                eligible+=1;outcome="Opening momentum passed"
            else:outcome="Opening momentum rejected"
        shortlist.append(dict(symbol=s,outcome=outcome))
    check("Opening momentum readiness checked",opening_checked=checked,opening_eligible=eligible,opening_gaps=incomplete,shortlist=shortlist)
    if incomplete:
        raise Blocked("Incomplete opening candle data; no fallback permitted.")
    if not getattr(settings, "HYBRID_KITE_PIPELINE_ENABLED", False):
        raise Blocked("Frozen snapshot source unverified: prior-close EMA200 seed, historical resistance and archive selection parity are missing. No Hybrid trade inferred.")
    provider_guard()
    opening_phase = False
    yield from _kite_feature_observations(org_id, start, progress, guard, read, stocks, symbols, quotes, watch,
                                          features.cache_checker(universe, start.date()), universe["listing_dates"])


def _kite_feature_observations(org_id, start, progress, guard, read, stocks, symbols, quotes, watch, valid, listing_dates):
    """Yield verified point-in-time Kite observations after opening quote & candle checks pass."""
    from . import features
    from .sessions import historical_sessions

    day = start.date()
    sessions = historical_sessions(day)
    validated_symbols = {}
    ineligible_symbols = set()
    missing_data_symbols = set()
    recovered_count = 0
    for sym in symbols:
        guard()
        is_elig, bucket, hist, was_recovered = features.validate_and_recover_symbol(
            read,
            sym,
            stocks[sym],
            day,
            listing_dates.get(sym),
            sessions,
            recover=(sym in watch),
        )
        if was_recovered:
            recovered_count += 1
        if is_elig:
            validated_symbols[sym] = stocks[sym]
        elif bucket == "ineligible":
            ineligible_symbols.add(sym)
        else:
            missing_data_symbols.add(sym)

    features.update_strict_eligible_manifest(day, len(symbols), validated_symbols)
    progress(
        "Loading incremental Hybrid history for shortlist",
        shortlist_count=len(watch),
        eligible=len(validated_symbols),
        ineligible=len(ineligible_symbols),
        missing_data=len(missing_data_symbols),
        recovered_to_eligible=recovered_count,
    )
    if missing_data_symbols.intersection(watch):
        raise Blocked("Missing watched history prevents Long priority verification.")
    original_inputs = {s: None for s in symbols}
    fallback_inputs = {s: None for s in symbols}
    opening_bars = {}
    history_cache = {}
    daily_cache = {}

    for sym in sorted(watch):
        guard()
        if sym not in validated_symbols:
            continue
        tok = stocks[sym]
        m1_open = paper.candles(read, tok, start, 15, 1).get(day, {})
        if set(m1_open) != set(range(15)):
            progress("Incomplete watched opening", missing_data=len(missing_data_symbols) + 1)
            raise Blocked(f"Incomplete opening minute bars for {sym}.")
        opening_bars[sym] = m1_open
        daily_cache[sym], history_cache[sym] = features.listed_history(tok, listing_dates[sym])

    last_yielded = 14
    while True:
        guard()
        now = paper.now()
        if now.date() != day or paper.offset(now) >= 360:
            break
        last = min(359, paper.offset(now) - 1)
        if last <= last_yielded:
            time.sleep(1)
            continue
        for sym in sorted(watch):
            guard()
            if sym not in opening_bars:
                continue
            m1_day = {}
            completed = {}
            retry_until = min(start + dt.timedelta(minutes=last + 1, seconds=12), paper.now() + dt.timedelta(seconds=6))
            for attempt in range(4):
                m1_day = paper.candles(read, stocks[sym], start, last + 1, 1).get(day, {})
                if any(m1_day.get(k) != opening_bars[sym][k] for k in range(15)):
                    raise Blocked(f"Opening minute history changed for {sym}.")
                completed = {k: m1_day[k] for k in range(15, last + 1) if k in m1_day}
                if set(completed) == set(range(15, last + 1)):
                    break
                missing = set(range(15, last + 1)) - completed.keys()
                if missing != {last} or attempt == 3 or paper.now() >= retry_until:
                    raise Blocked(f"Incomplete 1-minute bars through minute {last} for {sym}.")
                time.sleep(1.5)
                guard()
            prev_close = quotes[sym]["ohlc"]["close"]
            original_inputs[sym] = features.build_original_snapshot(
                sym, day, prev_close, opening_bars[sym], history_cache[sym],
                daily_cache[sym], completed, token=stocks[sym]
            )
            snap = features.build_fallback_snapshot(
                sym, day, prev_close, opening_bars[sym], history_cache[sym], daily_cache[sym], completed
            )
            fallback_inputs[sym] = snap
        last_yielded = last
        yield {
            "day": str(day),
            "last": last,
            "symbols": symbols,
            "original": original_inputs,
            "fallback": fallback_inputs,
        }
        if not watch and last >= 25:
            break


def worker(org,user,p,capital,source=None):
    try:
        state=json.loads(p.read_text(encoding="utf8"))
        if state.get("organization")!=org.pk or state.get("day")!=str(paper.now().date()):raise ValueError()
    except (OSError,ValueError,TypeError,AttributeError):
        p.with_suffix(".lock").unlink(missing_ok=True)
        close_old_connections()
        return
    start=paper.now().replace(hour=9,minute=15,second=0,microsecond=0)
    seen={}
    def guard():
        clock=paper.now()
        if clock.date()!=start.date() or clock.hour<6 or paper.offset(clock)>375:
            raise Blocked("Paper session date or market-time boundary crossed.")
        _guard(org,user,p)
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
        _save(p,state)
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
            if any(key not in seen and key[1] != last for key in selected):
                raise Blocked("Late entry first observed after its completed minute; no backdating.")
            if any(selected.get(key)!=value for key,value in seen.items()):
                raise Blocked("Prior theoretical entry no longer matches; journal retained without rewrite.")
            # Stop request and immutable observation commit are serialized in
            # the single local debug worker process. In-flight calculations
            # cannot commit a new observation after stop is accepted.
            with _commit_transition:
                guard()
                for key,t in selected.items():
                    if key not in seen:
                        seen[key]=t
                        entry_record=dict(t,observed_at=now.isoformat(),kind="theoretical paper entry")
                        state["entries"].append(entry_record)
                        if t.get("arm")!="baseline":
                            try:
                                from .review import prepare_hybrid_draft
                                prepare_hybrid_draft(org,user,entry_record,now)
                            except Exception as exc:
                                logging.getLogger(__name__).warning(
                                    "Hybrid recommendation draft/publication failed for %s: %s",
                                    t.get("ticker"),
                                    type(exc).__name__,
                                )
                                state.setdefault("publication_errors",[]).append(
                                    {"ticker":t.get("ticker"),"reason":type(exc).__name__,"at":now.isoformat()}
                                )
                state["last_completed"]=last
                state.update(reason="Completed-minute paper entry projections",updated_at=now.isoformat())
                state["counts"].update(observations=state["counts"].get("observations",0)+1,projected_entries=len(seen))
                if "eligible" in state["counts"]:
                    state["counts"]["no_signal"]=max(0,state["counts"]["eligible"]-len(seen))
                _save(p,state)
        guard()
        if not state["counts"].get("observations"):
            raise Blocked("Paper source ended without a complete observation.")
        state.update(status="complete",reason="Paper observation source completed; no fills or P&L inferred.")
    except Stopped as exc:
        state.update(status="stopped",reason=str(exc))
    except Blocked as exc:
        state.update(status="blocked",reason=str(exc))
    except Exception as exc:
        # Exception type only: provider error body could contain secrets.
        state.update(status="blocked",reason="Paper readiness failed: "+type(exc).__name__)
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
    clock=paper.now();day=clock.date();p=path(org.pk,day)
    if capital not in (20000,100000):return "Choose a valid paper reference capital."
    if not settings.DEBUG or not trading_day(day,automatic=True):return "NSE is closed or its calendar is unverified."
    if clock.hour<6 or paper.offset(clock)>=25:return "Start paper readiness from 06:00 to before 09:40 IST."
    try:_guard(org,user,p)
    except (Blocked,Stopped) as exc:return str(exc)
    if p.with_suffix(".lock").exists() or (p.exists() and not read_state(org.pk,day).get("retryable")):
        return "A Hybrid paper scan has already been launched today; its journal is retained."
    try:
        p.parent.mkdir(parents=True,exist_ok=True)
        p.with_suffix(".lock").touch(exist_ok=False)
    except OSError:return "Hybrid paper journal is unavailable or already running."
    try:
        attempt=1
        if p.exists():
            # Permit retry only after an empty, terminal blocked readiness run;
            # archive that exact attempt first, never overwrite observations.
            old_text=p.read_text(encoding="utf8");old=json.loads(old_text)
            if (old.get("status")!="blocked" or old.get("entries")!=[] or old.get("organization")!=org.pk
                    or old.get("day")!=str(day) or type(old.get("attempt")) is not int or old["attempt"]<1
                    or p.with_suffix(".stop").exists()):
                raise Blocked("Today's existing journal is retained.")
            with p.with_suffix(f".attempt-{old['attempt']}.json").open("x",encoding="utf8") as archived:
                archived.write(old_text)
            attempt=old["attempt"]+1
        _save(p,dict(day=str(day),organization=org.pk,capital=capital,status="running",reason="Preparing private paper readiness",counts={},entries=[],shortlist=[],attempt=attempt,worker_pid=os.getpid(),updated_at=clock.isoformat()))
        threading.Thread(target=worker,args=(org,user,p,capital),daemon=True,name="hybrid-paper-readiness").start()
    except (RuntimeError,OSError,Blocked,ValueError,TypeError,AttributeError):
        p.with_suffix(".lock").unlink(missing_ok=True)
        return "Hybrid paper worker could not start; journal retained for review."
    return None


def stop_scan(org):
    p=path(org.pk,paper.now().date())
    with _commit_transition:
        if not p.with_suffix(".lock").exists():return "No running Hybrid paper scan."
        if read_state(org.pk,paper.now().date()).get("status")=="blocked":return "Worker lock requires local review; no active scan confirmed."
        try:p.with_suffix(".stop").touch(exist_ok=True)
        except OSError:return "Paper stop could not be recorded; check journal permissions."
    return None
