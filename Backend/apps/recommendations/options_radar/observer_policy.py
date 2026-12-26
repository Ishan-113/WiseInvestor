"""GET-only observer timing and bounded transient market-data retry policy."""
from datetime import date, time as hm
from .engine import SCAN_START, ENTRY_END, SCAN_END
import time
import re
import requests

def session_open(clock):
    return hm(9,15)<=clock.time()<SCAN_END

def scan_window(clock):
    return SCAN_START<=clock.time()<SCAN_END

def entry_window(clock):
    return SCAN_START<=clock.time()<ENTRY_END

def retry_read(fetch, *, sleep=time.sleep, allow_retry=lambda: True):
    """Three attempts maximum; never retry authentication or other permanent failures."""
    for attempt in range(3):
        try:
            response=fetch()
        except (requests.Timeout,requests.ConnectionError):
            if attempt==2 or not allow_retry(): raise
        else:
            if response.status_code not in (500,502,503,504) or attempt==2 or not allow_retry():
                return response,attempt
        sleep(1+attempt)
def select_expiries(expiries, trading_day, *, contracts=()):
    """Use dated master; compare front expiry only to a distinct later monthly maturity."""
    future=sorted({date.fromisoformat(e) for e in expiries if date.fromisoformat(e)>trading_day})
    if not future:
        raise RuntimeError("No verified future option expiry")
    near=future[0]
    monthly={}
    for e in future:
        monthly[(e.year,e.month)]=e
    far=next((e for e in sorted(monthly.values()) if e>near and (e-trading_day).days>=6),None)
    if far is None:
        raise RuntimeError("Distinct later monthly expiry unavailable")
    # A truncated master can end on a weekly. Require the Kite monthly YYMMM
    # contract code and a call/put pair at the same strike before reading quotes.
    month = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()[far.month - 1]
    prefix = f"NIFTY{far.year % 100:02d}{month}"
    pairs = {}
    for row in contracts:
        if row.get("expiry") != far.isoformat():
            continue
        side = row.get("instrument_type")
        match = re.fullmatch(r"([1-9][0-9]*)(?:\.0+)?", str(row.get("strike", "")))
        if (not match or side not in ("CE", "PE")
                or row.get("tradingsymbol") != prefix + match[1] + side):
            raise RuntimeError("Unverified monthly expiry: expected matching NIFTY monthly contracts")
        sides = pairs.setdefault(match[1], set())
        if side in sides:
            raise RuntimeError("Unverified monthly expiry: duplicate strike and option type")
        sides.add(side)
    if not any(sides == {"CE", "PE"} for sides in pairs.values()):
        raise RuntimeError("Unverified monthly expiry: missing monthly call/put pair")
    return near.isoformat(),far.isoformat()

def monthly_iv_issue(quote, normalized, clock, *, max_age=90):
    """Name the actual missing input; never substitute a synthetic IV."""
    if not quote or not quote.get("timestamp") or normalized is None:
        return "missing quote or timestamp"
    try:
        from .engine import stamp
        age=(clock-stamp(normalized["observed_at"])).total_seconds()
        if not 0<=age<=max_age:
            return "stale or future quote"
        if not 0<normalized["bid"]<=normalized["ask"]:
            return "missing or crossed bid/ask"
        if not 0<normalized["iv"]:
            return "implied volatility unavailable from price"
    except (ValueError,TypeError,KeyError,ArithmeticError):
        return "invalid quote"
    return None