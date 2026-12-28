"""Pure Hybrid causal feature formulas ported from the frozen research cache.

Caller must attest complete authorized stock-specific PREV_CLOSE history
(archive starts 2021-12-22) and completed 5-minute sessions. This validates
inputs, not provider identity or archive selection parity. No provider/orders.
"""
from collections import defaultdict
from datetime import date, timedelta
from ..v55 import rules
from ..weighted_risky.engine import finite, normalized, valid_bar


def _ema(closes, n):
    if len(closes) < n:
        raise ValueError("Insufficient EMA warmup")
    value = sum(closes[:n]) / n
    for close in closes[n:]:
        value += (close-value)*2/201 if n==200 else (close-value)*.2
    return value


def _history_features(history, day):
    days,hours,closes = [],[],[]
    for d,current in sorted(history.items()):
        if not day-timedelta(days=85)<=d<day:
            continue
        if len(current)<60 or not all(i in current for i in range(3)):
            days,hours,closes=[],[],[]
            continue
        # Frozen structure forward-fills only within an observed prior day.
        b=[]
        for k in range(75):
            b.append(current[k] if k in current else [b[-1][3]]*4+[0])
        days.append(rules.bar(b))
        hours.extend(rules.bar(b[k:k+12]) for k in range(0,75,12))
        closes.extend(b[k][3] for k in range(2,75,3))
    return days,hours,closes


def _intraday_emas(history, day):
    samples={12:[],48:[]}
    for d,b in sorted(history.items()):
        if not day-timedelta(days=365)<=d<day or len(b)<60 or not all(i in b for i in range(3)):
            continue
        for step in samples:
            for k in range(0,75,step):
                closes=[b[j][3] for j in range(k,min(k+step,75)) if j in b]
                if closes:samples[step].append(closes[-1])
    return _ema(samples[48],200),_ema(samples[12],200)


def _rejection_zones(ds, emas):
    events=[]
    for i in range(1,len(ds)-5):
        o,h,_,c,_=ds[i]
        if h<max(ds[i-1][1],ds[i+1][1])*.99:continue
        after=min(b[3] for b in ds[i+1:i+6])
        for p in {h,max(o,c)}:
            if after<=p*.98:events.append((i,p))
    result=[]
    for _,anchor in events:
        matches=defaultdict(list)
        for i,p in events:
            if abs(p/anchor-1)<=.0125:matches[i].append(p)
        independent=[]
        for i in sorted(matches):
            if not independent or i-independent[-1][0]>=5:
                independent.append((i,min(matches[i],key=lambda p:abs(p-anchor))))
        if len(independent)<2:continue
        prices=sorted(x[1] for x in independent)
        m=len(prices)//2
        center=prices[m] if len(prices)%2 else sum(prices[m-1:m+1])/2
        alignment=max((rank for rank,value in emas if abs(value/center-1)<=.0125),default=0)
        # Frozen resistance-only source uses center, not earlier discount.
        result.append((center,center,len(independent),alignment))
    return result


def build_snapshot(symbol, day, prev, opening, history, prior_closes, minutes):
    """Return normalized causal fallback inputs or a known opening rejection.

    opening: completed 5m OHLCV map 0..2; history: prior session date -> 5m
    OHLCV map 0..74; prior_closes: official PREV_CLOSE mapped by session date,
    including today; minutes: completed current 1m OHLCV map (>=15).
    Missing historical evidence raises ValueError and is never a rejection.
    Caller separately verifies freshness, historical origin, and seed.
    """
    if type(day) is not date or not isinstance(symbol,str) or not 1<=len(symbol)<=50:
        raise ValueError("Invalid stock-day identity")
    if not finite(prev) or prev<=0:
        raise ValueError("Missing verified previous close")
    if not isinstance(opening,dict) or set(opening)!={0,1,2} or not all(valid_bar(b) for b in opening.values()):
        raise ValueError("Incomplete opening candles")
    opening=[opening[i] for i in range(3)]
    o,h,l,c,v=rules.bar(opening); m=(h+l)/2
    if not (c>100 and v>100000 and 1.04-1e-9<=c/prev<=1.10+1e-9 and c>o and c>m and h>l):
        return None
    if not isinstance(prior_closes,dict) or prior_closes.get(day)!=prev:
        raise ValueError("Official previous-close series missing or inconsistent")
    if any(type(d) is not date or not finite(p) or p<=0 for d,p in prior_closes.items()):
        raise ValueError("Invalid official prior-close series")
    if not isinstance(history,dict) or any(type(d) is not date for d in history):
        raise ValueError("Invalid historical session index")
    close_series=[p for d,p in sorted(prior_closes.items()) if d<=day]
    expected={d for d in prior_closes if day-timedelta(days=365)<=d<day}
    hist={d:b for d,b in history.items() if day-timedelta(days=365)<=d<day}
    # Archived exchange PREV_CLOSE omits certain special Budget sessions
    # present in sealed minute data. Preserve independently verified extra
    # historical sessions, but never accept missing expected sessions.
    if not expected.issubset(hist):
        raise ValueError("Missing expected completed historical sessions")
    for b in hist.values():
        if not isinstance(b,dict) or set(b)!=set(range(75)) or any(type(k) is not int or not 0<=k<75 or not valid_bar(x) for k,x in b.items()):
            raise ValueError("Invalid completed historical candles")
    ds,hs,cl=_history_features(hist,day)
    if len(hs)<35:
        raise ValueError("Insufficient historical structure")
    daily_ema=_ema(close_series,200)
    ema4,ema1=_intraday_emas(hist,day)
    daily=[rules.bar([bars[k] for k in sorted(bars)]) for d,bars in sorted(hist.items())
           if day-timedelta(days=180)<=d<day and len(bars)>=60 and all(i in bars for i in range(3))]
    zones=_rejection_zones(daily,[(3,daily_ema),(2,ema4),(1,ema1)])
    major=[]
    for strict in (True,False):
        choices=[z for z in zones if z[0]>h and (not strict or z[3]>0)]
        if choices:
            near=min(z[0] for z in choices)
            major.append(min((z for z in choices if z[0]<=near*1.0125),key=lambda z:(-z[3],-z[2],z[0])))
        else:major.append(None)
    piv=rules.piv(hs[-140:])+rules.piv(ds[-40:])
    lows=[x[2] for x in ds[-40:]]
    piv += [x for i,x in enumerate(lows) if 2<=i<len(lows)-2 and x==min(lows[i-2:i+3]) and x>prev]
    near=min((x for x in piv if x>h),default=0)
    samples=[]
    for d,b in sorted(hist.items()):
        if not day-timedelta(days=85)<=d<day:continue
        for k in range(0,75,3):
            if all(j in b for j in range(k,k+3)):samples.append(b[k+2][3])
    if len(samples)<9:
        raise ValueError("Insufficient historical EMA9 warmup")
    ema9=_ema(samples+[c],9)
    base=int(max(x[1] for x in hs[-35:-4])>=1.03*prev and max(x[1] for x in hs[-4:])<=1.05*min(x[2] for x in hs[-4:]))
    strength=c>=sum(sum(x[1:4])*x[4] for x in opening)/(3*v) and c>=(sum(x[3] for x in hs[-19:])+c)/20
    return normalized(dict(s=symbol,d=str(day),base=base,h=h,l=l,m=m,c=c,major=major,pivot=near,repeat=sum(abs(p-near)<=.005*near for p in piv)>=2,
        hist=cl[-19:]+[c],ema9=ema9,gain=c/prev-1,ma=len(cl)>=199 and c>sum(cl[-199:])/199,
        body=(c-o)/(h-l),wick=(h-c)/(h-l),vol=v,strength=strength,bars=minutes))
