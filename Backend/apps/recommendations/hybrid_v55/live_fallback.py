"""Private, market-derived Hybrid fallback observations; never publishes orders."""
import datetime as dt
import os
from pathlib import Path
import time

import requests
from ..v55 import paper
from .live_features import build_snapshot

SOURCE = "kite-hybrid-verified-prefix"


def original_gate(folder, symbols, start, clock, *, required_exclusions=(), org_id=None):
    """True: Long qualifies; False: complete no-signal evidence; None: wait.

    Missing/gapped data can never be evidence that Long did not qualify.
    """
    from ..v55.portal import snapshot, _scanner_stamp
    from .forward import Blocked
    day = start.date()
    if not (folder / f"{day}.started").is_file():
        return None
    if (folder / f"{day}.error").exists():
        raise Blocked("Original V55 stopped with an error; fallback cannot establish priority.")
    state = snapshot(folder, day)
    if org_id is not None and (state.get("organization")!=org_id or state.get("day")!=str(day)
                               or state.get("market_source")!=paper.SCOPED_SOURCE or state.get("coverage_complete") is not True):
        return None
    if state.get("invalid") or any(state.get(k) for k in ("sample", "synthetic", "is_sample")):
        raise Blocked("Original V55 journal is invalid or synthetic.")
    scan = state.get("scanner")
    if not scan:
        return None
    try:
        asof = _scanner_stamp(state["asof"])
        if not start + dt.timedelta(minutes=15) <= asof <= clock:
            raise ValueError("Stale original snapshot")
        if _scanner_stamp(scan["quote_diagnostics"]["completed_opening_cutoff"]) != start+dt.timedelta(minutes=15):
            raise ValueError("Completed-opening quote coverage unverified")
        groups = scan["groups"]
        shortlisted=scan["shortlisted_symbols"]
        if (not isinstance(shortlisted,list) or len(shortlisted)!=len(set(shortlisted)) or not set(shortlisted).issubset(symbols)
                or scan["counts"]["Shortlisted"] != len(shortlisted)):
            raise ValueError("Original shortlist evidence invalid")
        names = [name for stage, reason, stocks in groups for name in stocks]
        if (len(names) != len(set(names)) or set(names) != set(symbols)
                or scan["counts"]["Scanned"] != len(symbols)):
            raise ValueError("Original universe mismatch")
        if any(stage in ("Entered", "Capacity") or (stage == "Setup" and reason.startswith("Additional criteria for entry"))
               for stage, reason, stocks in groups if stocks):
            return True
        if state.get("trades"):
            raise ValueError("Trade evidence inconsistent with scan")
        if state.get("complete") is not True:
            return None
        if state.get("missing_quotes") != 0 or any(stage == "Data gap" for stage, _, _ in groups):
            raise ValueError("Original data gap")
        exclusions=scan["quote_diagnostics"].get("candle_exclusions",{})
        accepted={"Opening close at or below INR 100","Opening volume at or below 1 lakh shares",
                  "Opening candle did not close above its open","Opening close below range midpoint"}
        decisions={name:(stage,reason) for stage,reason,stocks in groups for name in stocks}
        if any(exclusions.get(name) not in accepted or decisions.get(name)!=("Opening range",exclusions.get(name))
               for name in required_exclusions):
            raise ValueError("Hybrid opening quote gaps lack verified exclusion")
        if shortlisted and asof < start+dt.timedelta(minutes=25):
            return None
        if any(stage == "Watching" for stage, _, stocks in groups if stocks):
            raise ValueError("Original shortlist unresolved")
        if any(stage not in {"Price", "Volume", "Opening range", "Breakout", "Setup", "Watching", "Capacity", "Entered", "Data gap"} for stage, _, _ in groups):
            raise ValueError("Unknown original decision")
        return False
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Blocked("Complete current original V55 universe and decision evidence unavailable; fallback withheld.") from None


def independent_priority(start, originals, read, progress, guard):
    """All other symbols already have a price, volume or exact opening rejection."""
    from .forward import Blocked, OriginalQualified
    from .original_reconstruction import reconstruct_original
    day=start.date()
    expected=paper.history_sessions(day) if originals else set()
    supplied={}
    for symbol,(token,prev,opening) in sorted(originals.items()):
        guard()
        supplied[symbol]=dict(previous_close=prev,opening=opening,history=paper.candles(read,token,start,0,5))
    progress("Waiting for complete original V55 decisions", original_candidates=len(originals))
    while paper.now()<start+dt.timedelta(minutes=25,seconds=4):
        guard()
        time.sleep(1)
    if not originals:
        return {}
    for symbol,(token,_,_) in sorted(originals.items()):
        guard()
        minutes=paper.candles(read,token,start,25).get(day,{})
        supplied[symbol]["minutes"]={k:v for k,v in minutes.items() if k>=15}
    result=reconstruct_original(day,sorted(originals),supplied,dict.fromkeys(originals,expected),last_completed=24)
    progress("Reconstructed original V55 decisions", original_qualified=len(result["qualified"]),
             original_rejected=len(result["rejected"]), original_unresolved=len(result["unresolved"]))
    if result["unresolved"]:
        raise Blocked("Incomplete original V55 candle history; no fallback permitted.")
    if result["status"]=="original_qualified":
        raise OriginalQualified("V55-first arm verified from completed candles. No retroactive entry or fallback.")
    if result["status"]!="no_original_qualification":
        raise Blocked("Incomplete original V55 evidence; no fallback permitted.")
    return {s:row['minutes'] for s,row in supplied.items()}


def observe(org_id, start, symbols, candidates, read, progress, guard, *, originals=None, required_exclusions=()):
    from .forward import Blocked, OriginalQualified
    from ..v55.portal import journal_root
    from .live_archive import LiveArchive
    folder = journal_root() / str(org_id)
    archive_error = None
    bases = {}
    # Only these stocks can possibly qualify either frozen fallback arm.
    if candidates:
        root=os.environ.get("WISEINVESTOR_HYBRID_ARCHIVE_ROOT")
        if not root:
            archive_error="Frozen snapshot source unverified: historical archive not configured."
        else:
            archive=None
            try:
                archive = LiveArchive(Path(root), os.environ.get("WISEINVESTOR_HYBRID_CALENDAR_SHA256", ""),
                    os.environ.get("WISEINVESTOR_HYBRID_MANIFEST_SHA256", ""), start.date(), requests.get, guard)
                for s, (token, prev, opening) in sorted(candidates.items()):
                    guard()
                    progress("Validating fallback history", historical_ready=len(bases), historical_needed=len(candidates))
                    history, prior = archive.history(s, token, prev, read)
                    base = build_snapshot(s, start.date(), prev, opening, history, prior, {})
                    if base is None:
                        raise ValueError("Opening eligibility changed")
                    bases[s] = (token, base)
            except Exception as exc:
                # Provider errors may include sensitive request details. Only a type is public.
                archive_error="Frozen fallback history unavailable ("+type(exc).__name__+")."
            finally:
                if archive is not None: archive.close()
    # Original's current completed screening must be authoritative, not merely
    # the absence of an allocated trade. No parallel fallback orders are created.
    cutoff=start+dt.timedelta(minutes=26,seconds=15)
    previous={}
    if originals is not None:
        previous=independent_priority(start,originals,read,progress,guard)
    while originals is None:
        guard()
        clock=paper.now()
        decision=original_gate(folder,symbols,start,clock,required_exclusions=required_exclusions,org_id=org_id)
        if decision is True:
            raise OriginalQualified("V55-first arm selected from today's Long market observation. No fallback trade inferred.")
        if clock>=cutoff:
            raise Blocked("Original V55 complete no-signal evidence not available before the fallback start window.")
        if decision is False and clock>=start+dt.timedelta(minutes=25,seconds=4):
            break
        progress("Waiting for complete original V55 decisions")
        time.sleep(2)
    if archive_error:
        raise Blocked(archive_error)
    # Every minute prefix is based only on completed provider candles. The
    # original universe has been resolved independently or via a scoped journal.
    all_original=dict.fromkeys(symbols)
    last=24
    while True:
        guard()
        clock=paper.now()
        available=min(280,paper.offset(clock)-1)
        if available<=last:
            if last>=280: return
            time.sleep(1);continue
        # A complete reconstructed prefix retains earlier allocations. The
        # worker marks every missed entry historical, even within the 90s TTL.
        if originals is None and available!=last+1:
            raise Blocked("Missed a completed fallback observation; no backfilled live signal.")
        if clock < start+dt.timedelta(minutes=available+1,seconds=4):
            time.sleep(1);continue
        if originals is None and original_gate(folder,symbols,start,clock,required_exclusions=required_exclusions,org_id=org_id) is not False:
            raise Blocked("Original decision evidence changed; fallback withheld.")
        fallback=dict.fromkeys(symbols)
        for s,(token,base) in bases.items():
            guard()
            bars=paper.candles(read,token,start,available+1).get(start.date(),{})
            prefix={k:v for k,v in bars.items() if k>=15}
            if set(prefix)!=set(range(15,available+1)) or any(prefix.get(k)!=v for k,v in previous.get(s,{}).items()):
                raise Blocked("Incomplete or revised fallback candle history; journal retained.")
            previous[s]=prefix
            fallback[s]=dict(base,bars=prefix)
        if not bases:
            progress("No opening stock meets independent fallback turnover", historical_ready=0, historical_needed=0)
            yield dict(day=str(start.date()),last=available,symbols=symbols,original=all_original,fallback=fallback,verified_source=SOURCE)
            return
        yield dict(day=str(start.date()),last=available,symbols=symbols,original=all_original,fallback=fallback,verified_source=SOURCE)
        last=available
        if last==280:
            # Keep the last live observation reviewable until the session
            # boundary. The guard rejects provider reads at that boundary.
            while paper.now()<start+dt.timedelta(minutes=282):
                guard()
                time.sleep(1)
            return
