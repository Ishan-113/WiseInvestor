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
        state["retryable"]=bool(state.get("status") in ("blocked","stopped") and not state["entries"] and not locked and not p.with_suffix(".stop").exists())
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


def diagnostic_path(org_id, day):
    return root()/str(int(org_id))/"diagnostic_report"/(str(day)+".json")


def read_diagnostic_report(org_id, day):
    p=diagnostic_path(org_id,day)
    try:
        data=json.loads(p.read_text(encoding="utf8"))
        if (not isinstance(data,dict) or data.get("organization")!=int(org_id)
                or data.get("day")!=str(day) or not isinstance(data.get("counts"),dict)
                or not isinstance(data.get("records"),list)):
            return None
        return data
    except (OSError,ValueError,TypeError,AttributeError):
        return None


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
    def phase_completed():
        nonlocal opening_phase
        opening_phase = False

    def provider_guard():
        guard()
        now=paper.now()
        if now.date()!=start.date() or paper.offset(now)>=(25 if opening_phase else 360):
            raise Blocked("Opening readiness window expired; no later provider reads.")
        # Keep the identity in memory only. The read closure captures the token;
        # reconnecting even in the same org invalidates this worker's identity.
        if active_local_kite_session()!=pinned:
            raise Blocked("Scoped Kite session changed; restart readiness with the new session.")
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
    universe = features.reconcile_nse_eq_universe(guarded_read, as_of=start.date())
    provider_guard()
    stocks = universe["mapped"]
    symbols = sorted(stocks)
    progress("Equity universe reconciled", universe=universe["nse_eq_count"],
             official_nse_eq_count=universe["official_nse_eq_count"],
             future_listing_excluded_count=universe["future_listing_excluded_count"], mapped=len(symbols),
             unmapped=len(universe["missing_from_kite"]))
    if universe["missing_from_kite"]:
        raise Blocked("Incomplete NSE equity universe; original-signal priority cannot be established.")
    with paper.opening_stream(broker_read, start, [stocks[s] for s in symbols]) as stream:
        yield from _opening_observations(
            org_id, start, progress, guard, provider_guard, broker_read, read, stocks, symbols,
            universe, paper_monitoring_active, phase_completed, stream,
        )


def _owner_preview_mode() -> bool:
    return bool(
        getattr(settings, "HYBRID_OWNER_PREVIEW_ENABLED", False)
        and not getattr(settings, "HYBRID_KITE_PIPELINE_ENABLED", False)
        and not getattr(settings, "HYBRID_TRADE_REVIEW_ENABLED", False)
    )


def _opening_observations(org_id, start, progress, guard, provider_guard, broker_read, read,
                          stocks, symbols, universe, paper_monitoring_active, phase_completed, stream):
    from . import features

    progress("Waiting for opening data (coordinated with V55 Long)" if paper_monitoring_active() else "Waiting for completed opening candle")
    heartbeat=time.monotonic()
    while paper.now()<start+dt.timedelta(minutes=15,seconds=4):
        provider_guard();time.sleep(1)
        if time.monotonic()-heartbeat>=30:
            progress("Waiting for opening data (coordinated with V55 Long)" if paper_monitoring_active() else "Waiting for completed opening candle")
            heartbeat=time.monotonic()
    def check(message,**counts):
        provider_guard()
        if stream is not None and paper.now() >= start + dt.timedelta(minutes=16, seconds=30):
            raise Blocked("Kite streaming opening readiness exceeded 90 seconds.")
        if paper.offset(paper.now())>=25:
            raise Blocked("Opening readiness ran past 09:40; no complete original window evidence.")
        progress(message,**counts)
    hub = getattr(broker_read, "_shared_hub", None)
    sess_fp = getattr(broker_read, "_shared_session_fp", None)
    shared_snap = None
    if hub is not None and sess_fp is not None:
        shared_snap = hub.get_opening_snapshot(org_id, sess_fp, start.date())
        if shared_snap is None and paper_monitoring_active():
            wait_until = min(start + dt.timedelta(minutes=15, seconds=20), start + dt.timedelta(minutes=24))
            check("Awaiting shared opening snapshot from V55 Long")
            while shared_snap is None and paper_monitoring_active() and paper.now() < wait_until:
                time.sleep(1)
                provider_guard()
                shared_snap = hub.get_opening_snapshot(org_id, sess_fp, start.date())
    if paper_monitoring_active() and (
        shared_snap is None
        or set(shared_snap.get("quotes", {})) | set(shared_snap.get("gaps", {})) < set(symbols)
    ):
        raise Blocked("V55 Long opening snapshot is missing or incomplete; Hybrid deferred to preserve original priority.")
    if shared_snap is not None and set(shared_snap.get("quotes", {})) | set(shared_snap.get("gaps", {})) >= set(symbols):
        quotes = {s: shared_snap["quotes"][s] for s in symbols if s in shared_snap["quotes"]}
        gaps = {s: shared_snap["gaps"][s] for s in symbols if s in shared_snap["gaps"]}
        diagnostics = dict(shared_snap.get("diagnostics") or {}, recovered_count=shared_snap.get("recovered", 0), shared_snapshot_reused=True)
    else:
        check("Checking fresh opening quotes")
        quotes,gaps,diagnostics=paper.collect_opening_quotes(read,symbols,start,check)
    check("Opening quote freshness checked",fresh_quotes=len(quotes),quote_gaps=len(gaps),recovered_quotes=diagnostics["recovered_count"])
    from .watch_prefilter import conservative_quote_filter, order_with_advisory_ws
    pf = conservative_quote_filter(quotes, gaps, opening_end=start + dt.timedelta(minutes=15))
    excluded_symbols = set(pf["missing_or_stale"])
    preview_mode = _owner_preview_mode()
    if excluded_symbols:
        if not preview_mode or not pf["watch"] and not pf["rejected"]:
            raise Blocked("Missing or stale quotes in original universe; fallback not permitted.")
        progress(
            "Opening quote freshness checked (incomplete universe preview)",
            fresh_quotes=len(quotes),
            quote_gaps=len(gaps),
            missing_or_stale=len(excluded_symbols),
            recovered_quotes=diagnostics["recovered_count"],
            incomplete_coverage=True,
            coverage_note=(
                f"Incomplete universe coverage: {len(excluded_symbols)} missing or stale symbol(s) "
                "excluded; not a verified full-universe portfolio result."
            ),
        )
    ordered_watch = order_with_advisory_ws(pf["watch"], quotes)
    watch = {s: quotes[s]["ohlc"]["close"] for s in ordered_watch}
    eligible=incomplete=checked=0
    shortlist=[]
    check("Checking completed opening momentum",potential=len(watch),shortlist=shortlist)
    confirmed_opening = None
    if stream is None and ordered_watch and isinstance(org_id, int) and org_id > 0 and isinstance(sess_fp, str) and sess_fp:
        from .watch_prefilter import shared_confirmation_queue
        # Opening confirmation deadline is 09:31:30 IST (distinct from the 09:40 entry cutoff).
        opening_deadline = start + dt.timedelta(minutes=16, seconds=30)
        q_res = shared_confirmation_queue().confirm_opening(
            read,
            ordered_watch,
            stocks,
            start,
            org_id=org_id,
            session_fp=sess_fp,
            limit=15,
            step=5,
            deadline=opening_deadline,
        )
        confirmed_opening = q_res["confirmed"]
    for s in ordered_watch:
        prev = watch[s]
        check("Checking completed opening momentum",opening_checked=checked,opening_eligible=eligible,opening_gaps=incomplete,shortlist=shortlist)
        if confirmed_opening is not None:
            d = confirmed_opening.get(s, {})
        else:
            d = paper.scan_candles(read,stocks[s],start,15,5,stream).get(start.date(),{})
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
        if not preview_mode:
            raise Blocked("Incomplete opening candle data; no fallback permitted.")
        for row in shortlist:
            if row["outcome"] == "Opening data incomplete":
                watch.pop(row["symbol"], None)
                excluded_symbols.add(row["symbol"])
        progress(
            "Opening momentum readiness checked (incomplete symbols excluded)",
            missing_or_stale=len(excluded_symbols),
            incomplete_coverage=True,
            coverage_note=(
                f"Incomplete universe coverage: {len(excluded_symbols)} missing or stale symbol(s) "
                "excluded; not a verified full-universe portfolio result."
            ),
        )
    if not (getattr(settings, "HYBRID_KITE_PIPELINE_ENABLED", False)
            or getattr(settings, "HYBRID_OWNER_PREVIEW_ENABLED", False)):
        raise Blocked("Frozen snapshot source unverified: prior-close EMA200 seed, historical resistance and archive selection parity are missing. No Hybrid trade inferred.")
    provider_guard()
    phase_completed()
    yield from _kite_feature_observations(org_id, start, progress, guard, read, stocks, symbols, quotes, watch,
                                          features.cache_checker(universe, start.date()) if stream is None else None,
                                          universe["listing_dates"],
                                          excluded_symbols=excluded_symbols,
                                          **({"stream": stream} if stream is not None else {}))


def _kite_feature_observations(org_id, start, progress, guard, read, stocks, symbols, quotes, watch, valid, listing_dates,
                               *, excluded_symbols=None, stream=None):
    """Yield verified point-in-time Kite observations after opening quote & candle checks pass."""
    from . import features
    from .sessions import historical_sessions

    day = start.date()
    sessions = historical_sessions(day)
    if stream is not None:
        opening, original, fallback = _mtf_opening_features(
            start, progress, guard, read, stocks, symbols, quotes, watch, listing_dates, sessions, stream
        )
        yield from _kite_prefixes(start, guard, read, stocks, symbols, opening, original, fallback, stream)
        return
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

    progress(
        "Loading incremental Hybrid history for shortlist",
        shortlist_count=len(watch),
        eligible=len(validated_symbols),
        ineligible=len(ineligible_symbols),
        missing_data=len(missing_data_symbols),
        recovered_to_eligible=recovered_count,
    )
    preview_mode = _owner_preview_mode()
    excluded = set(excluded_symbols or ())
    if missing_data_symbols.intersection(watch) and not preview_mode:
        raise Blocked("Missing watched history prevents Long priority verification.")
    features.update_strict_eligible_manifest(day, len(symbols), validated_symbols)
    if preview_mode and (excluded or missing_data_symbols):
        all_missing = excluded | missing_data_symbols
        progress(
            "Loaded incremental Hybrid history (incomplete universe preview)",
            missing_or_stale=len(all_missing),
            incomplete_coverage=True,
            coverage_note=(
                f"Incomplete universe coverage: {len(all_missing)} missing or stale symbol(s) "
                "excluded; not a verified full-universe portfolio result."
            ),
        )
    original_inputs = {s: None for s in symbols}
    fallback_inputs = {s: None for s in symbols}
    opening_bars = {}
    for sym in sorted(watch):
        guard()
        if sym not in validated_symbols and sym not in ineligible_symbols:
            continue
        tok = stocks[sym]
        m1_open = paper.scan_candles(read, tok, start, 15, 1, stream).get(day, {})
        if set(m1_open) != set(range(15)):
            if not preview_mode:
                progress("Incomplete watched opening", missing_data=len(missing_data_symbols) + 1)
                raise Blocked(f"Incomplete opening minute bars for {sym}.")
            excluded.add(sym)
            progress(
                "Excluded watched symbol with incomplete opening bars",
                missing_or_stale=len(excluded | missing_data_symbols),
                incomplete_coverage=True,
            )
            continue
        prev = quotes[sym]["ohlc"]["close"]
        listing = listing_dates.get(sym)
        if sym in validated_symbols:
            opening_bars[sym] = m1_open
            daily, history = features.listed_history(tok, listing)
            original_inputs[sym] = features.build_original_snapshot(sym, day, prev, m1_open, history, daily, {}, token=tok)
            fallback_inputs[sym] = features.build_fallback_snapshot(sym, day, prev, m1_open, history, daily, {})
        elif type(listing) is dt.date and listing <= day:
            # Short listings (<200 sessions) are excluded from Hybrid fallback, but Long still screens its own history.
            expected = {d for d in sessions if max(listing, day - dt.timedelta(days=85)) <= d < day}
            if expected:
                daily, five = features.listed_history(tok, listing)
                if not expected <= daily.keys() or not expected <= five.keys():
                    if not preview_mode:
                        raise Blocked(f"Long history incomplete for watched short listing {sym}.")
                    excluded.add(sym)
                    progress(
                        "Excluded watched short listing with incomplete Long history",
                        missing_or_stale=len(excluded | missing_data_symbols),
                        incomplete_coverage=True,
                    )
                    continue
                original_inputs[sym] = features.build_original_snapshot(
                    sym, day, prev, m1_open, {d: five[d] for d in expected},
                    {d: daily[d] for d in expected}, {}, token=tok,
                )
                if original_inputs[sym] is not None:
                    opening_bars[sym] = m1_open
    yield from _kite_prefixes(
        start, guard, read, stocks, symbols, opening_bars, original_inputs, fallback_inputs, stream
    )


def _mtf_opening_features(start, progress, guard, read, stocks, symbols, quotes, watch, listing_dates,
                          sessions, stream):
    from . import features, mtf_cache

    day = start.date()
    opening = {}
    original = dict.fromkeys(symbols)
    fallback = dict.fromkeys(symbols)
    counts = {"watched_mtf_eligible": 0, "watched_short_history": 0}
    for symbol in sorted(watch):
        guard()
        if paper.now() >= start + dt.timedelta(minutes=16, seconds=30):
            raise Blocked("Kite opening features exceeded 90 seconds.")
        token, listing = stocks[symbol], listing_dates.get(symbol)
        bars = paper.scan_candles(read, token, start, 15, 1, stream).get(day, {})
        if set(bars) != set(range(15)):
            raise Blocked(f"Incomplete streaming opening minute bars for {symbol}.")
        previous = quotes[symbol]["ohlc"]["close"]
        if type(listing) is dt.date and listing <= day and sum(d >= listing for d in sessions) < 200:
            history, reason = None, "ineligible"
        else:
            history, reason = mtf_cache.load_validated_mtf_history(token, symbol, day, listing, sessions)
        if history is not None:
            original[symbol] = mtf_cache.build_mtf_original_snapshot(
                symbol, day, previous, bars, {}, token=token, history=history
            )
            fallback[symbol] = mtf_cache.build_validated_mtf_fallback_snapshot(
                symbol, day, previous, bars, {}, token=token, history=history
            )
            counts["watched_mtf_eligible"] += 1
        elif reason == "ineligible" and type(listing) is dt.date and listing <= day:
            counts["watched_short_history"] += 1
            # Short listings are excluded from Hybrid. Long still screens its own history.
            expected = {d for d in sessions if max(listing, day - dt.timedelta(days=85)) <= d < day}
            if expected:
                daily, five = features.listed_history(token, listing)
                if not expected <= daily.keys() or not expected <= five.keys():
                    raise Blocked(f"Long history incomplete for watched short listing {symbol}.")
                original[symbol] = features.build_original_snapshot(
                    symbol, day, previous, bars, {d: five[d] for d in expected},
                    {d: daily[d] for d in expected}, {}, token=token,
                )
        else:
            raise Blocked(f"Watched MTF inputs unavailable for {symbol}: {reason}.")
        if original[symbol] is not None or fallback[symbol] is not None:
            opening[symbol] = bars
    if paper.now() >= start + dt.timedelta(minutes=16, seconds=30):
        raise Blocked("Kite opening features exceeded 90 seconds.")
    progress("Verified watched histories using the shared Kite stream", **counts)
    return opening, original, fallback


def _kite_prefixes(start, guard, read, stocks, symbols, opening_bars, original_inputs, fallback_inputs, stream):
    day = start.date()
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
        original = original_inputs.copy()
        fallback = fallback_inputs.copy()
        streamed_prefixes = {}
        for sym in sorted(opening_bars):
            guard()
            m1_day = {}
            completed = {}
            retry_until = min(start + dt.timedelta(minutes=last + 1, seconds=12), paper.now() + dt.timedelta(seconds=6))
            for attempt in range(4):
                m1_day = paper.scan_candles(read, stocks[sym], start, last + 1, 1, stream).get(day, {})
                if (m1_day or stream is None) and any(m1_day.get(k) != opening_bars[sym][k] for k in range(15)):
                    raise Blocked(f"Opening minute history changed for {sym}.")
                completed = {k: m1_day[k] for k in range(15, last + 1) if k in m1_day}
                if set(completed) == set(range(15, last + 1)):
                    break
                missing = set(range(15, last + 1)) - completed.keys()
                if (stream is None and missing != {last}) or attempt == 3 or paper.now() >= retry_until:
                    raise Blocked(f"Incomplete 1-minute bars through minute {last} for {sym}.")
                time.sleep(1.5)
                guard()
            if original[sym] is not None:
                original[sym] = dict(original[sym], bars=completed)
            if fallback[sym] is not None:
                fallback[sym] = dict(fallback[sym], bars=completed)
            if stream is not None:
                streamed_prefixes[sym] = m1_day
        last_yielded = last
        yield {
            "day": str(day),
            "last": last,
            "symbols": symbols,
            "original": original,
            "fallback": fallback,
            "check_stream_parity": (
                lambda symbol, limit=last + 1, prefixes=streamed_prefixes: paper.stream_matches_history(
                    read, stocks[symbol], start, limit, prefixes[symbol]
                )
            ) if stream is not None else None,
        }
        if not opening_bars and last >= 25:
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
        if "incomplete_coverage" in counts:
            state["incomplete_coverage"] = bool(counts["incomplete_coverage"])
        if isinstance(counts.get("coverage_note"), str):
            state["coverage_note"] = counts["coverage_note"][:240]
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
            late_keys={key for key in selected if key not in seen and key[1]!=last}
            if late_keys and not getattr(settings, "HYBRID_LATE_ENTRY_RESEARCH_ENABLED", False):
                raise Blocked("Late entry first observed after its completed minute; no backdating.")
            if any(selected.get(key)!=value for key,value in seen.items()):
                raise Blocked("Prior theoretical entry no longer matches; journal retained without rewrite.")
            parity = observation.get("check_stream_parity")
            confirmed = {key: parity(t["ticker"]) for key, t in selected.items()
                         if parity is not None and key not in seen and key not in late_keys and t.get("arm") != "baseline"}
            guard()
            # Stop request and immutable observation commit are serialized in
            # the single local debug worker process. In-flight calculations
            # cannot commit a new observation after stop is accepted.
            with _commit_transition:
                guard()
                for key,t in selected.items():
                    if key not in seen:
                        seen[key]=t
                        if key in late_keys:
                            state.setdefault("missed_entries",[]).append(
                                dict(t,observed_at=now.isoformat(),kind="missed late observation")
                            )
                            state["counts"]["missed_late"]=len(state["missed_entries"])
                            continue
                        entry_record=dict(t,observed_at=now.isoformat(),kind="theoretical paper entry")
                        state["entries"].append(entry_record)
                        if t.get("arm") != "baseline" and not confirmed.get(key, parity is None):
                            state.setdefault("publication_errors", []).append(
                                {"ticker": t["ticker"], "reason": "Official candle parity not verified", "at": now.isoformat()}
                            )
                        elif t.get("arm")!="baseline" and getattr(settings, "HYBRID_KITE_PIPELINE_ENABLED", False):
                            try:
                                from .review import prepare_hybrid_draft
                                prepare_hybrid_draft(org,user,entry_record,paper.now() if parity is not None else now)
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
                state["counts"].update(observations=state["counts"].get("observations",0)+1,projected_entries=len(state["entries"]))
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
            if (old.get("status") not in ("blocked","stopped") or old.get("entries")!=[] or old.get("organization")!=org.pk
                    or old.get("day")!=str(day) or type(old.get("attempt")) is not int or old["attempt"]<1
                    or p.with_suffix(".stop").exists()):
                raise Blocked("Today's existing journal is retained.")
            archive=p.with_suffix(f".attempt-{old['attempt']}.json")
            try:
                with archive.open("x",encoding="utf8") as archived:
                    archived.write(old_text)
            except FileExistsError:
                if archive.read_text(encoding="utf8")!=old_text:
                    raise Blocked("Prior attempt archive differs; today's journal is retained.")
            attempt=old["attempt"]+1
        state=dict(day=str(day),organization=org.pk,capital=capital,status="running",reason="Preparing private paper readiness",counts={},entries=[],shortlist=[],attempt=attempt,worker_pid=os.getpid(),updated_at=clock.isoformat())
        _save(p,state)
        try:
            threading.Thread(target=worker,args=(org,user,p,capital),daemon=True,name="hybrid-paper-readiness").start()
        except (RuntimeError,OSError):
            state.update(status="blocked",reason="Hybrid worker did not start; no observations were collected.",updated_at=clock.isoformat())
            _save(p,state)
            p.with_suffix(".lock").unlink(missing_ok=True)
            return "Hybrid paper worker could not start; the empty attempt is retryable."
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
