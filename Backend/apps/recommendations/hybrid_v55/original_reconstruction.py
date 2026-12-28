"""Read-only causal reconstruction of the frozen original V55 priority.

This validates *supplied* evidence, not its market-provider provenance. It cannot
authorize live publication, place orders, or replace a verified live journal.
"""
from datetime import date, timedelta
from ..v55 import paper, rules
from ..weighted_risky.engine import valid_bar, finite


def _indexed_bars(bars, expected):
    if (not isinstance(bars, dict) or any(type(k) is not int for k in bars)
            or set(bars)!=expected or not all(valid_bar(v) for v in bars.values())):
        raise ValueError("Incomplete or invalid completed candles")


def reconstruct_original(day, symbols, supplied, expected_history_sessions, *, last_completed):
    """Return historical qualification independent of the Long process.

    expected_history_sessions is an independently supplied trading-session
    manifest per stock, restricted to the same 85-day lookback. Inputs are
    validated against it; absent dates and malformed prices fail closed.
    A proven common opening rejection needs neither previous-close nor
    historical data. All other stocks need enough evidence to apply the
    original screen unchanged. Minute inputs are used through minute 24 only.
    """
    result={"historical_only":True,"actionable":False,"qualified":[],"rejected":{},
            "unresolved":{},"status":"blocked"}
    if (type(day) is not date or type(last_completed) is not int
            or not 14<=last_completed<375 or not isinstance(symbols,(list,tuple))
            or not symbols or any(not isinstance(s,str) or not s or len(s)>50 for s in symbols)
            or len(set(symbols))!=len(symbols) or not isinstance(supplied,dict)
            or not isinstance(expected_history_sessions,dict) or set(supplied)!=set(symbols)):
        result["reason"]="Expected universe or observation boundary invalid"
        return result

    stop=min(last_completed,24)
    for symbol in sorted(symbols):
        try:
            source=supplied[symbol]
            opening=source["opening"]
            _indexed_bars(opening,{0,1,2})
            reason=paper.opening_bar_exclusion(opening)
            if reason:
                result["rejected"][symbol]=reason
                continue
            prev=source["previous_close"]
            if not finite(prev) or prev<=0:
                raise ValueError("Previous close unavailable")
            if not 1.04<=opening[2][3]/prev<=1.10:
                result["rejected"][symbol]="Opening gain outside 4-10%"
                continue
            expected=expected_history_sessions[symbol]
            if (not isinstance(expected,(list,tuple,set,frozenset))
                    or len(expected)<5 or len(expected)!=len(set(expected))
                    or any(type(d) is not date or not day-timedelta(days=85)<=d<day for d in expected)):
                raise ValueError("Independent prior-session manifest invalid")
            history=source["history"]
            if not isinstance(history,dict) or set(history)!=set(expected):
                raise ValueError("Prior-session candles do not match manifest")
            # More conservative than the original provider path: do not infer
            # a negative from missing historical candles, even when the frozen
            # strategy could internally forward-fill them.
            for bars in history.values():
                _indexed_bars(bars,set(range(75)))
            decisions={}
            event=paper.candidate(symbol,prev,day,[opening[k] for k in range(3)],history,
                                  decisions=decisions)
            if event is None:
                stage,reason=decisions[symbol]
                if stage=="Data gap":
                    raise ValueError(reason)
                result["rejected"][symbol]=reason
                continue
            raw=source["minutes"]
            if not isinstance(raw,dict) or any(type(k) is not int or not 15<=k<375 for k in raw):
                raise ValueError("Minute candle index invalid")
            prefix={k:bar for k,bar in raw.items() if k<=stop}
            _indexed_bars(prefix,set(range(15,stop+1)))
            event["bars"]={k:bar[:4] for k,bar in prefix.items()}
            signal=rules.signal(event,decisions=decisions)
            pattern=rules.classify(signal) if signal else None
            if pattern:
                result["qualified"].append({"symbol":symbol,"minute":signal["i"],"pattern":pattern[0]})
            elif signal:
                result["rejected"][symbol]="Breakout did not match a V55 entry pattern"
            elif decisions[symbol][0]=="Watching":
                result["unresolved"][symbol]="Original entry window still open"
            else:
                result["rejected"][symbol]=decisions[symbol][1]
        except (ValueError,KeyError,TypeError,IndexError,OverflowError,AttributeError):
            result["unresolved"][symbol]="Incomplete or invalid original evidence"
    result["qualified"].sort(key=lambda row:(row["minute"],row["symbol"]))
    # One genuine model qualification suppresses fallback independent of
    # allocation. Otherwise absence is only proven with complete coverage.
    if result["qualified"]:
        result["status"]="original_qualified"
    elif any(v!="Original entry window still open" for v in result["unresolved"].values()):
        result["status"]="blocked"
    elif stop<24:
        result["status"]="awaiting_original_window"
    elif result["unresolved"]:
        result["status"]="blocked"
    else:
        result["status"]="no_original_qualification"
    return result
