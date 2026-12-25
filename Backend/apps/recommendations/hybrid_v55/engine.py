"""Frozen V55-first hybrid. Offline causal replay only; never creates orders or signals."""
from collections import defaultdict
import math
from ..v55 import rules
from ..weighted_risky import engine as weighted

VERSION = "v55-hybrid-75cr-4r-v1"
CAP = 100000
RISK = .005


def compression_entry(x):
    """First qualifying 5-minute breakout; later OHLC affects the exit only."""
    if not (x["c"] > 100 and .04-1e-9 <= x["gain"] <= .10+1e-9
            and x["vol"] > 100000 and x["body"] > 0 and x["c"] > x["m"]):
        return None, "Opening momentum failed"
    turn = x["c"] * x["vol"]
    if turn < 75e7:
        return None, "Opening turnover below 75 crore"
    bars = x["bars"]
    history = []
    levels = [v for v in [x["pivot"], *(z[0] for z in x["major"] if z)] if v > 0]
    for k in range(15, 280, 5):
        i = k + 5
        if any(j not in bars for j in range(k, i)):
            return None, "Incomplete confirmation candles"
        o,h,l,c,v = rules.bar([bars[j] for j in range(k,i)])
        if v <= 0:
            continue
        if l <= x["m"]:
            return None, "Opening midpoint invalidated"
        last = history[-3:]
        if i >= 25 and len(last) == 3 and h > l and c > o and c >= l + .6*(h-l):
            ceiling = max(a[1] for a in last)
            floor = min(a[2] for a in last)
            if (ceiling-floor)/ceiling <= .012 and c > ceiling and c >= x["c"] and i in bars and bars[i][4]>0:
                e=bars[i][0]; stop=min(l,floor)*.999
                if c*.998 <= e <= c*1.006 and .003 <= (e-stop)/e <= .025:
                    risk=e-stop
                    t=min([e+4*risk]+[z for z in levels if z>e])
                    if (t-e)/risk >= 1.25:
                        result=None
                        for j in range(i,360):
                            if j not in bars:
                                result=(j-1,stop,"pending");break
                            a,hi,lo,_,volume=bars[j]
                            if j==359:
                                result=(j,a,"time") if volume>0 else (j,stop,"pending");break
                            if volume>0:
                                if a>=t:result=(j,t,"target");break
                                if lo<=stop:result=(j,min(a,stop),"stop");break
                                if hi>=t:result=(j,t,"target");break
                        return dict(x,i=i,e=e,stop=stop,t=t,room=t/e-1,risk=risk/e,
                            arm="new compression",qualified="new compression",
                            turn=turn/1e7,confirmation_strength=(c-l)/(h-l),
                            exit=result or (359,stop,"pending")), "Compression qualified"
        history.append((o,h,l,c,v))
    return None, "No qualified compression breakout"


def prepare_compression(rows,start,end):
    grouped=defaultdict(list); diagnostics=[];seen=set()
    for raw in rows:
        if not isinstance(raw,dict) or not isinstance(raw.get("d"),str) or not start<=raw["d"]<=end:
            continue
        try:
            x=weighted.normalized(raw); key=(x["d"],x["s"])
            if key in seen:raise ValueError("Duplicate stock-day")
            seen.add(key)
            y,reason=compression_entry(x)
            diagnostics.append(dict(date=x["d"],ticker=x["s"],reason=reason,status="qualified" if y else "rejected"))
            if y:grouped[x["d"]].append(y)
        except (ValueError,TypeError,KeyError,IndexError,OverflowError):
            diagnostics.append(dict(date=raw["d"],ticker=str(raw.get("s",""))[:50],status="rejected",reason="Invalid snapshot"))
    for d,xs in grouped.items():
        xs.sort(key=lambda x:(x["i"],-x["turn"],-x["confirmation_strength"],x["s"]))
    return dict(grouped),diagnostics


def route(original, risky, compression, symbols=None):
    """Original signals win every day; no decision depends on an exit or P&L.
    The archived matched-cohort comparator conservatively blocks Risky on any
    original qualified day even if that original symbol is outside the cohort.
    """
    def scoped(g):
        return {d:[x for x in xs if symbols is None or x["s"] in symbols]
            for d,xs in g.items() if any(symbols is None or x["s"] in symbols for x in xs)}
    early=scoped(original);result=dict(early)
    for d,xs in scoped(risky).items():
        if original.get(d):continue
        seq=[x for x in xs if x["i"]>=25 and x["c"]*x["vol"]>=100e7]
        if seq:result[d]=seq[:3]
    for d,xs in scoped(compression).items():
        if early.get(d):continue
        late=result.get(d,[]);x=xs[0]
        if late and late[0]["i"]<=x["i"]:continue
        result[d]=sorted([x]+[q for q in late if q["s"]!=x["s"]],key=lambda q:q["i"])
    return result


def replay(groups,capital=100000,slippage=.0005):
    """Exact historical allocator including original V55 partial exits."""
    if capital not in (20000,100000) or slippage not in (.0005,.001):
        raise ValueError("Unsupported research scenario")
    bal=peak=capital; dd=0; ledger=[];years=defaultdict(float);days=set()
    for d,items in sorted(groups.items()):
        cash=bal;used=slot=0;pnl=0;trades=[]
        for x in items:
            if slot>=3 or (slot and not rules.filters[("second35","third36")[slot-1]](x)):continue
            e=x["e"]*(1+slippage);stop=x["stop"]*(1-slippage)
            if stop>=e:continue
            hi=max(0,math.floor(min(cash/e,bal*RISK/(e-stop),(CAP-used)/e)));lo=0
            while lo<hi:
                n=(lo+hi+1)//2;f=weighted.fees(e,n,[(n,stop)])
                if n*e+f<=cash and n*(e-stop)+f<=bal*RISK:lo=n
                else:hi=n-1
            n=lo
            if not n:continue
            q=(n*4//5 if x.get("eighty") else n//2) if "partial" in x else 0
            j,px,reason=x["rest"] if q else x["exit"]
            legs=[(n-q,px*(1-slippage))]+([(q,x["e"]*1.03*(1-slippage))] if q else [])
            fee=weighted.fees(e,n,legs);gross=sum(q*px for q,px in legs)-e*n;net=gross-fee
            cash-=n*e+weighted.fees(e,n,[(n,stop)]);used+=n*e;slot+=1;pnl+=net
            trades.append(dict(date=d,ticker=x["s"],minute=x["i"],exit_minute=j,entry=e,stop=stop,target=x["t"],
                shares=n,gross=gross,fee=fee,net=net,reason=reason,arm=x.get("arm",x.get("qualified","V55"))))
        if slot:days.add(d)
        bal+=pnl;years[d[:4]]+=pnl;eq=bal-pnl
        for t in sorted(trades,key=lambda z:z["exit_minute"]):
            eq+=t["net"];peak=max(peak,eq);dd=max(dd,peak-eq)
        ledger.extend(trades)
    closed=[t for t in ledger if t["reason"]!="pending"];wins=sum(t["net"]>0 for t in closed)
    return dict(capital=capital,slippage=slippage,daily_cap=CAP,net=round(bal-capital,2),trades=len(ledger),days=len(days),
        win_rate=round(100*wins/max(1,len(closed)),2),wins=wins,losses=sum(t["net"]<0 for t in closed),
        pending=len(ledger)-len(closed),dd=round(dd,2),fees=round(sum(t["fee"] for t in ledger),2),
        years={k:round(v,2) for k,v in sorted(years.items())}),ledger

