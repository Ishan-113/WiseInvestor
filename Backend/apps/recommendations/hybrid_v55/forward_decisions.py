"""Synthetic-only causal prefix experiment, not a live or paper worker.

Pre-screen resolution is an external prerequisite; None means a fixture-proven
rejection, not missing data. No provider, storage, web, execution or signal APIs.
"""
from datetime import date
from . import engine as hybrid
from ..weighted_risky import engine as weighted
from ..v55 import rules


def _prefix(bars, last):
    if not isinstance(bars, dict):
        raise ValueError("Missing minute bars")
    selected = {}
    for k, bar in bars.items():
        if type(k) is not int or not 15 <= k < 375:
            raise ValueError("Invalid minute index")
        if k <= last:
            if not weighted.valid_bar(bar):
                raise ValueError("Invalid completed minute bar")
            selected[k] = bar
    if set(selected) != set(range(15, last+1)):
        raise ValueError("Incomplete completed-minute prefix")
    return selected


def _original(raw, symbol, day, last):
    if raw["s"] != symbol or raw["d"] != day:
        raise ValueError("Original identity mismatch")
    for field in ("h", "m", "t", "gain", "body", "wick", "vol"):
        if not weighted.finite(raw[field]):
            raise ValueError("Invalid original feature")
    if not (raw["h"] > raw["m"] > 0 and raw["t"] >= 0 and 0 <= raw["body"] <= 1 and 0 <= raw["wick"] <= 1 and raw["vol"] > 0):
        raise ValueError("Invalid original opening features")
    for field in ("base", "repeat", "ma"):
        if type(raw[field]) not in (bool,int) or raw[field] not in (0,1):
            raise ValueError("Missing original structure feature")
    hist = raw["hist"]
    if not isinstance(hist,list) or len(hist) < 9 or any(not weighted.finite(v) or v <= 0 for v in hist):
        raise ValueError("Missing original history")
    return dict(raw, bars={k:v[:4] for k,v in _prefix(raw["bars"],last).items()})


def inspect_prefix(day, last, expected_symbols, original_inputs, fallback_inputs, *, capital=100000, slippage=.0005):
    """Model theoretical entry plans visible by last *completed* minute.

    A full screened universe manifest is required before use. Output is only
    an entry projection, not fill evidence; replay exit values are deliberately
    discarded. Missing data aborts this experiment rather than implying no
    original signal. Future bar values are not passed to the frozen engines.
    """
    try:
        date.fromisoformat(day)
        if type(last) is not int or not 15 <= last <= 360:
            raise ValueError("Invalid observation minute")
        universe = set(expected_symbols)
        if not universe or len(universe) != len(expected_symbols) or any(not isinstance(s,str) or not s or len(s)>50 for s in universe):
            raise ValueError("Invalid expected universe")
        if set(original_inputs) != universe or set(fallback_inputs) != universe:
            raise ValueError("Incomplete independently screened universe")
        orig=[]; fallback=[]
        for s in sorted(universe):
            raw=original_inputs[s]
            if raw is not None:
                x=_original(raw,s,day,last)
                x=rules.signal(x)
                if x and rules.classify(x):
                    orig.append(x)
            raw=fallback_inputs[s]
            if raw is not None:
                if raw["s"] != s or raw["d"] != day:
                    raise ValueError("Fallback identity mismatch")
                fallback.append(weighted.normalized(dict(raw,bars=_prefix(raw["bars"],last))))
        qualified=[]
        for x in sorted(orig,key=lambda x:(x["i"],-x["base"],-x["repeat"],x["s"])):
            qualified.append(dict(rules.manage(x,*rules.classify(x),not qualified),qualified="baseline"))
        original={day:qualified} if qualified else {}
        # Original signals can be assessed earlier; no fallback until original
        # window is complete (through minute 24). Weighted eligibility begins at 25.
        if original or last<25:
            selected=hybrid.route(original,{}, {})
        else:
            risky,diag=weighted.prepare(fallback,day,day)
            compression,diag2=hybrid.prepare_compression(fallback,day,day)
            if any(d["reason"] in ("Invalid or missing snapshot data","Invalid snapshot") for d in diag+diag2):
                raise ValueError("Frozen engine rejected malformed snapshot")
            selected=hybrid.route(original,risky,compression)
        # selected is exactly one stock-day. The frozen allocator reserves
        # cash/risk from immutable day-open capital, then applies net P&L only
        # after all entries. Do not carry the pending replay net into another
        # prefix, into paper funds, or into another day's sizing.
        _,ledger=hybrid.replay(selected,capital,slippage)
        entries=[{k:t[k] for k in ("date","ticker","minute","entry","stop","target","shares","arm")} for t in ledger]
        closed=[(t["ticker"],t["minute"]) for t in ledger if t["reason"]!="pending"]
        return {"closed":closed,"status":"awaiting_original_window" if last<25 else "theoretical_prefix", "entries":entries, "original_qualified":bool(qualified), "observed_through_minute":last}
    except (ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError) as exc:
        return {"status":"blocked", "entries":[], "reason":type(exc).__name__+": "+str(exc)}
