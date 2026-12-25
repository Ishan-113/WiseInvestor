"""Frozen balanced Risky V55 plus the selected 60/100 score filter.

Inputs are normalized, point-in-time stock-day snapshots, not a live feed.
No broker calls, recommendation creation, or order submission.
"""
from collections import defaultdict
from datetime import date
import math

from ..v55 import rules

VERSION = "weighted-risky-v55-1"
WEIGHTS = (30, 20, 20, 15, 15)
LABELS = ("resistance", "opening", "confirmation", "volume", "structure")
THRESHOLD = 60
RISK = .005
DAILY_CAP = 100000


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def valid_bar(bar):
    # Validation runs once for every minute of every stock-day.  Unpack the
    # five known fields so a generator and four-price slice are not allocated
    # for each bar.  Retain the same strict numeric and OHLC tolerance gates.
    if not isinstance(bar, (list, tuple)) or len(bar) != 5:
        return False
    o, h, l, c, v = bar
    return (finite(o) and finite(h) and finite(l) and finite(c) and finite(v)
            and min(o, h, l, c) > 0 and v >= 0
            and l <= min(o, c) + 1e-7 and h >= max(o, c) - 1e-7)


def normalized(raw):
    """Validate input shape; never treat a missing factor as a pass."""
    required = ("s", "d", "h", "l", "m", "c", "gain", "vol", "body", "wick",
                "strength", "base", "repeat", "ma", "major", "pivot", "bars",
                "hist", "ema9")
    if not isinstance(raw, dict) or not all(k in raw for k in required):
        raise ValueError("Missing required snapshot fields")
    x = dict(raw)
    if not isinstance(x["s"], str) or not 1 <= len(x["s"]) <= 50:
        raise ValueError("Invalid symbol")
    date.fromisoformat(x["d"])
    for k in ("h", "l", "m", "c", "gain", "vol", "body", "wick", "pivot", "ema9"):
        if not finite(x[k]):
            raise ValueError("Missing numeric factor")
    if not (x["h"] > x["l"] > 0 and x["l"] <= x["m"] <= x["h"]
            and x["l"] <= x["c"] <= x["h"] and x["vol"] >= 0
            and x["pivot"] >= 0 and x["ema9"] > 0
            and 0 <= x["body"] <= 1 and 0 <= x["wick"] <= 1):
        raise ValueError("Invalid opening snapshot")
    for k in ("strength", "base", "repeat", "ma"):
        if type(x[k]) not in (bool, int) or x[k] not in (0,1):
            raise ValueError("Missing boolean factor")
    if not isinstance(x["major"], list) or len(x["major"]) != 2:
        raise ValueError("Missing resistance evidence")
    for z in x["major"]:
        if z is not None and (not isinstance(z, (list, tuple)) or len(z) != 4
                or not all(finite(v) for v in z) or z[0] <= 0 or z[1] <= 0
                or z[2] < 2 or z[3] not in (0,1,2,3)):
            raise ValueError("Invalid resistance evidence")
    if x["major"][0] is not None and not x["major"][0][3]:
        raise ValueError("Strict resistance lacks EMA alignment")
    if not isinstance(x["hist"], list) or len(x["hist"]) < 9 or not all(finite(v) and v > 0 for v in x["hist"]):
        raise ValueError("Missing prior close history")
    if not isinstance(x["bars"], dict):
        raise ValueError("Missing minute bars")
    bars = {}
    for k, v in x["bars"].items():
        i = int(k)
        if not 15 <= i < 375 or i in bars or not valid_bar(v):
            raise ValueError("Invalid minute bar")
        bars[i] = v
    x["bars"] = bars
    return x


def get_entry(x, mode):
    """Exact frozen structural entry, before any score is computed."""
    strict = mode == "strict"
    if x["c"] <= 100 or x["gain"] < (.045 if strict else .05)-1e-9 or not x["strength"]:
        return None, "Opening price, gain or VWAP/MA20 strength failed"
    if x["vol"] <= 100000 or x["gain"] > .1+1e-9 or x["c"] <= x["m"] or x["body"] <= 0:
        return None, "Opening momentum or volume failed"
    z = x["major"][0] if strict else None
    t = z[0] if z else x["pivot"] if not strict else 0
    if not t or t <= x["h"]:
        return None, "No qualifying resistance above opening high"
    level = x["h"] - .118*(x["h"]-x["l"])
    b=x["bars"]; armed=False; prev=None
    window=195 if strict else 135
    for k in range(15, window-5, 5):
        end=k+5
        if any(j not in b for j in range(k,end)):
            return None, "Missing completed five-minute candle"
        o,h,l,p,v=rules.bar([b[j] for j in range(k,end)])
        if l<=x["m"]:
            return None, "Opening midpoint invalidated"
        if v<=0:
            continue
        if l<=level:
            armed=True
        if armed and prev and p>o and p>=level and p>prev[1] and (h-p)<=.25*(h-l):
            if end in b and b[end][4]>0:
                e=b[end][0]; stop=max(x["m"]*.999,l*.999)
                if e>=level and e<=p*1.006 and e>stop and t>e and (e-stop)/e>=.003:
                    if (t-e)/(e-stop)<1:
                        return None, "Planned clearance below 1R"
                    return dict(x,t=t,repeat=True if z else x["repeat"],
                                i=end,e=e,stop=stop,room=t/e-1,risk=1-stop/e,
                                qualified="confluence" if strict else "pivot recovery"), "Base qualified"
        prev=(h,l)
    return None, "No confirmed pullback before arm cutoff"


def components(raw, candidate):
    i=candidate["i"]; b=raw["bars"]
    if not all(k in b for k in range(i-10,i)):
        raise ValueError("Missing score candles")
    _,ph,pl,_,pv=rules.bar([b[k] for k in range(i-10,i-5)])
    o,h,l,c,v=rules.bar([b[k] for k in range(i-5,i)])
    rng=max(h-l,1e-9)
    z=raw["major"][0] if candidate["qualified"]=="confluence" else None
    r=min(1,.65+.1*z[3]+.05*(z[2]>=3)) if z else .3+.2*bool(raw["repeat"])
    m=.30*(raw["gain"]>=.05)+.20*(raw["gain"]>=.06)+.20*(raw["body"]>=.60)+.15*(raw["wick"]<=.25)+.15*bool(raw["strength"])
    cscore=.35*(c>pl)+.30*((h-c)<=.25*rng)+.20*(c>ph)+.15*((c-o)>=.5*rng)
    liq=.40*(raw["vol"]>=250000)+.35*(raw["vol"]>=500000)+.25*(v>=pv and pv>0)
    s=.40*bool(raw["base"])+.30*bool(raw["repeat"])+.30*bool(raw["ma"])
    values=(r,m,cscore,liq,s)
    return values, sum(a*b for a,b in zip(WEIGHTS,values))


def exit_plan(candidate):
    """Retain the frozen floor/pivot cap and midpoint/time exit."""
    x=candidate;e=x["e"];i=x["i"];b=x["bars"]
    stop=max(x["stop"],e*.975)
    t=max(x["t"],e*1.05)
    if x["qualified"]=="pivot recovery":
        t=min(t,e+8*(e-stop))
    reason=None;result=None
    for j in range(i,361):
        if j not in b:
            result=(j-1,stop,"pending");break
        a,h,l,z,v=b[j]
        if j==360:
            result=(j,a,"time") if v>0 else (j,stop,"pending");break
        if v>0:
            if reason:result=(j,a,reason);break
            if a>=t:result=(j,t,"target");break
            if l<=stop:result=(j,min(a,stop),"stop");break
            if h>=t:result=(j,t,"target");break
        if j%15==14 and z<x["m"]:
            reason="midpoint"
    return dict(x,stop=stop,t=t,exit=result or (360,stop,"pending"))


def prepare(rows, start, end):
    groups=defaultdict(list); diagnostics=[]; seen=set()
    for raw in rows:
        if not isinstance(raw,dict) or not isinstance(raw.get("d"),str):
            diagnostics.append({"status":"rejected","reason":"Missing stock-day identity"});continue
        if not start<=raw["d"]<=end:
            continue
        info={"date":raw["d"],"ticker":str(raw.get("s",""))[:50]}
        try:
            x=normalized(raw)
            identity=(x["d"],x["s"])
            if identity in seen:
                raise ValueError("Duplicate stock-day snapshot")
            seen.add(identity)
            candidates=[]
            reasons={}
            for mode in ("strict","pivot"):
                y,reason=get_entry(x,mode);reasons[mode]=reason
                if y:candidates.append(y)
            if not candidates:
                diagnostics.append(dict(info,status="rejected",reason="No frozen base signal",gates=reasons));continue
            # Earliest base candidate first; strict wins a simultaneous tie.
            # Do not select the other arm retrospectively if this score fails.
            y=min(candidates,key=lambda q:(q["i"],q["qualified"]!="confluence"))
            values,score=components(x,y)
            info.update(arm=y["qualified"],score=round(score,6),
                components={name:round(weight*v,6) for name,weight,v in zip(LABELS,WEIGHTS,values)},
                entry_time=rules.minute(y["i"]))
            if score+1e-8<THRESHOLD:
                diagnostics.append(dict(info,status="rejected",reason="Weighted score below 60"));continue
            plan=exit_plan(y)
            groups[x["d"]].append(dict(plan,score=score,components=info["components"]))
            diagnostics.append(dict(info,status="qualified",reason="Frozen base and weighted score passed"))
        except (ValueError,TypeError,KeyError,IndexError,OverflowError) as exc:
            diagnostics.append(dict(info,status="rejected",reason="Invalid or missing snapshot data"))
    for d,items in groups.items():
        items.sort(key=lambda x:(x["i"],x["qualified"]!="confluence",-x["base"],-x["repeat"],x["s"]))
    return dict(groups),diagnostics


def fees(e,n,exits):
    buy=e*n;sell=sum(q*p for q,p in exits);turn=buy+sell
    brokerage=min(20,.0003*buy)+sum(min(20,.0003*q*p) for q,p in exits if q)
    exchange=turn*.0000307;sebi=turn*.000001
    stt=math.floor(.00025*turn/2+.5)
    return brokerage+exchange+sebi+.18*(brokerage+exchange+sebi)+stt+buy*.00003


def replay(groups, capital=100000, slippage=.0005, daily_cap=DAILY_CAP, max_quantity=None):
    """One isolated virtual wallet. No recycling of same-day sale proceeds."""
    if not finite(capital) or capital<=0 or not finite(slippage) or not 0<=slippage<=.01:
        raise ValueError("Invalid scenario")
    bal=peak=capital;dd=0;ledger=[];skipped=[];years=defaultdict(float)
    for d,items in sorted(groups.items()):
        cash=bal;pnl=0;slot=0;day_trades=[];used=0
        for x in items:
            if slot>=3:
                skipped.append((d,x["s"],"Three entries already selected"));continue
            if slot and not rules.filters[("second35","third36")[slot-1]](x):
                skipped.append((d,x["s"],"Additional entry criteria failed"));continue
            e=x["e"]*(1+slippage);stop=x["stop"]*(1-slippage)
            cap_remaining=daily_cap-used if daily_cap is not None else cash
            hi=max(0,math.floor(min(cash/e,bal*RISK/(e-stop),cap_remaining/e)))
            if max_quantity is not None:hi=min(hi,max_quantity)
            lo=0
            while lo<hi:
                n=(lo+hi+1)//2;f=fees(e,n,[(n,stop)])
                if n*e+f<=cash and n*(e-stop)+f<=bal*RISK:lo=n
                else:hi=n-1
            n=lo
            if not n:
                skipped.append((d,x["s"],"Available cash, risk or turnover below one share"));continue
            j,px,reason=x["exit"];out=px*(1-slippage);f=fees(e,n,[(n,out)])
            gross=n*(out-e);net=gross-f
            cash-=n*e+fees(e,n,[(n,stop)]);used+=n*e;pnl+=net;slot+=1
            day_trades.append(dict(date=d,ticker=x["s"],slot=slot,entry_time=rules.minute(x["i"]),exit_time=rules.minute(j),
                entry=e,stop=stop,target=x["t"],exit=out,shares=n,gross=gross,fee=f,net=net,reason=reason,score=x["score"],components=x["components"],arm=x["qualified"]))
        bal+=pnl;years[d[:4]]+=pnl;eq=bal-pnl
        for x in sorted(day_trades,key=lambda z:z["exit_time"]):
            eq+=x["net"];peak=max(peak,eq);dd=max(dd,peak-eq)
        ledger.extend(day_trades)
    summary=dict(capital=capital,slippage=slippage,daily_cap=daily_cap,max_quantity=max_quantity,
        net=round(bal-capital,2),gross=round(sum(t["gross"] for t in ledger),2),fees=round(sum(t["fee"] for t in ledger),2),
        trades=len(ledger),days=len({t["date"] for t in ledger}),wins=sum(t["net"]>0 and t["reason"]!="pending" for t in ledger),
        losses=sum(t["net"]<0 and t["reason"]!="pending" for t in ledger),pending=sum(t["reason"]=="pending" for t in ledger),
        dd=round(dd,2),skips=len(skipped),years={k:round(v,2) for k,v in sorted(years.items())})
    return summary,ledger,skipped
