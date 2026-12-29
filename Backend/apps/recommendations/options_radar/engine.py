"""Pure, deterministic adaptation of the supplied Options Strategy Radar.

Only same-expiry, defined-risk net-credit structures are constructed. Inputs are
normalized snapshots from an authorized source, not scraped or fabricated quotes.
Expected payoff is an expiry-model estimate, NOT validated intraday profitability.
"""
import math
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from statistics import mean

IST = timezone(timedelta(hours=5, minutes=30))
VERSION = "radar-selling-1"
CODE = "options-radar"
MIN_CONFIDENCE = 45
MIN_EDGE = .02
MAX_AGE = 90
SCAN_START = time(9,30)
ENTRY_END = time(14,30)
SCAN_END = time(15,30)
ALLOWED = {"bull_put_spread", "bear_call_spread", "iron_condor", "iron_butterfly"}


def number(value, *, positive=False):
    if isinstance(value, bool):
        raise ValueError("Invalid number")
    n = float(value)
    if not math.isfinite(n) or (positive and n <= 0):
        raise ValueError("Missing or invalid numeric input")
    return n


def stamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include timezone")
    return dt.astimezone(IST)


def ema(values, n):
    if len(values) < n:
        raise ValueError("Insufficient trend history")
    v = mean(values[:n])
    for x in values[n:]:
        v += (x-v)*2/(n+1)
    return v


def rsi(values, n=14):
    delta = [b-a for a,b in zip(values, values[1:])]
    if len(delta) < n:
        raise ValueError("Insufficient RSI history")
    g = mean(max(d,0) for d in delta[:n])
    l = mean(max(-d,0) for d in delta[:n])
    for d in delta[n:]:
        g = (g*(n-1)+max(d,0))/n
        l = (l*(n-1)+max(-d,0))/n
    return 50 if not g and not l else (100 if not l else 100-100/(1+g/l))


def percentile(x):
    return round(max(0,min(100,x)))


def cdf(x):
    return (1+math.erf(x/math.sqrt(2)))/2


def expected_pnl(legs, spot, move, direction, neutral):
    # Same expiry payoff integral and directional tilt as original; estimate only.
    sigma = max(move/.8,.002) * (.9 if neutral else 1)
    mu = .3 * max(-1,min(1,direction/4.5)) * sigma
    credit = sum(l["premium"]*(1 if l["side"]=="SELL" else -1) for l in legs)
    ev=weight=0.
    for i in range(401):
        z=-4+i/50
        w=math.exp(-z*z/2)
        px=spot*math.exp(mu+sigma*z-sigma*sigma/2)
        payoff=credit
        for l in legs:
            intr=max(px-l["strike"],0) if l["type"]=="CE" else max(l["strike"]-px,0)
            payoff+=intr*(1 if l["side"]=="BUY" else -1)
        ev+=w*payoff
        weight+=w
    return ev/weight-.01*sum(l["premium"] for l in legs)


def analyze(snapshot, now, *, analysis_only=False):
    """Return an explainable result or a fail-closed rejection. Never submits trades."""
    try:
        return _analyze(snapshot, now, analysis_only=analysis_only)
    except (ValueError, TypeError, KeyError, OverflowError, ArithmeticError) as e:
        return {"eligible":False,"reason":f"Invalid or incomplete snapshot: {e.__class__.__name__}","factors":[]}


def _analyze(data, now, *, analysis_only=False):
    now=now.astimezone(IST)
    observed=stamp(data["observed_at"])
    result={"eligible":False,"factors":[],"view":"unknown","confidence":0}
    def reject(reason):
        return dict(result, reason=reason)
    if not 0 <= (now-observed).total_seconds() <= MAX_AGE:
        return reject("Snapshot missing, stale or from the future")
    if observed.weekday()>=5 or not SCAN_START<=observed.time()<SCAN_END:
        return reject("Outside analysis window")
    if (observed.time()>=ENTRY_END or now.time()>=ENTRY_END) and not analysis_only:
        return reject("Outside entry window")
    result["analysis_only"]=bool(analysis_only or observed.time()>=ENTRY_END)
    try:
        expiry=datetime.strptime(data["expiry"],"%Y-%m-%d").date()
        if expiry.isoformat()!=data["expiry"]:
            raise ValueError
    except (KeyError,TypeError,ValueError):
        return reject("Contract expiry required in YYYY-MM-DD format")
    if expiry<=observed.date():
        return reject("Expired or expiry-day contract")
    monthly_expiry=data.get("monthly_expiry")
    try:
        monthly=datetime.strptime(monthly_expiry,"%Y-%m-%d").date()
        if monthly.isoformat()!=monthly_expiry:
            raise ValueError
    except (TypeError,ValueError):
        return reject("Monthly expiry required in YYYY-MM-DD format")
    if monthly<=expiry:
        return reject("Distinct later monthly expiry required")
    spot=number(data["spot"],positive=True)
    lot=data["lot_size"]
    if type(lot) is not int or not 1<=lot<=100000:
        return reject("Verified contract lot size required")
    daily=[number(x,positive=True) for x in data["daily_closes"]]
    daily=daily+[spot]
    bars=data.get("intraday_closes")
    if not isinstance(bars,list) or not bars:
        return reject("Missing intraday candles")
    if len(bars)<6:
        return reject("Waiting for six completed five-minute candles")
    try:
        times=[stamp(x["completed_at"]) for x in bars]
    except (KeyError,TypeError,ValueError,OverflowError):
        return reject("Missing or invalid intraday completion timestamp")
    # The first complete bar of the 09:15 IST session closes at 09:20.
    if any(t.date()!=observed.date() or t.time()<time(9,20) for t in times):
        return reject("Intraday close outside the current trading session")
    if any(t>observed for t in times):
        return reject("Intraday candle not yet completed")
    if any(t.minute%5 or t.second or t.microsecond for t in times):
        return reject("Intraday close is not on a five-minute boundary")
    if any(b-a!=timedelta(minutes=5) for a,b in zip(times,times[1:])):
        return reject("Gap or duplicate in five-minute candles")
    if observed-times[-1]>=timedelta(minutes=5):
        return reject("Latest completed five-minute candle missing")
    try:
        cl=[number(x["close"],positive=True) for x in bars]
    except (KeyError,TypeError,ValueError,OverflowError):
        return reject("Missing or invalid intraday closing price")
    opening=number(data["intraday_open"],positive=True)
    path=sum(abs(b-a) for a,b in zip([opening]+cl,cl+[spot]))
    net=(spot/opening-1)*100
    sideways=(abs(spot-opening)/path if path else 0)<.30 and abs(net)<.40
    e20,e50,r=ema(daily,20),ema(daily,50),rsi(daily)
    grid={}
    contracts=set()
    for row in data["chain"]:
        k=number(row["strike"],positive=True)
        if k in grid:
            return reject("Duplicate strike")
        grid[k]={}
        for typ in ("CE","PE"):
            q=row[typ]
            contract=q["contract"]
            if not isinstance(contract,str) or not contract or contract!=contract.strip():
                return reject("Invalid option contract")
            if contract in contracts:
                return reject("Duplicate option contract")
            contracts.add(contract)
            grid[k][typ]=dict(oi=number(q["oi"]),change=number(q["oi_change"]),
                iv=number(q["iv"]),bid=number(q["bid"]),ask=number(q["ask"]),
                symbol=contract,at=stamp(q["observed_at"]))
            if grid[k][typ]["oi"]<0:
                return reject("Invalid open interest")
            if not 0 <= (observed-grid[k][typ]["at"]).total_seconds() <= MAX_AGE:
                return reject("Option chain contains stale or future OI")
    strikes=sorted(grid)
    if len(strikes)<5:
        return reject("Incomplete option chain")
    atm=min(strikes,key=lambda k:abs(k-spot))
    def liquid(k,typ):
        q=grid[k][typ]
        return (q["symbol"] and q["oi"]>0 and 0<q["bid"]<=q["ask"] and
                (q["ask"]-q["bid"])/((q["ask"]+q["bid"])/2)<=.15 and
                0<q["iv"] and 0<=(observed-q["at"]).total_seconds()<=MAX_AGE)
    if not liquid(atm,"CE") or not liquid(atm,"PE"):
        return reject("ATM bid/ask is stale, missing or illiquid")
    iv=mean(grid[atm][t]["iv"] for t in ("CE","PE"))
    term=number(data["monthly_atm_iv"],positive=True)
    move=sum(grid[atm][t]["ask"] for t in ("CE","PE"))/spot
    ce=sum(q["CE"]["oi"] for q in grid.values())
    pe=sum(q["PE"]["oi"] for q in grid.values())
    if not ce or not pe:
        return reject("Insufficient OI")
    pcr=pe/ce
    ce_change=sum(q["CE"]["change"] for q in grid.values())
    pe_change=sum(q["PE"]["change"] for q in grid.values())
    pcr_change=pe_change/ce_change if ce_change else None
    sup=max(strikes,key=lambda k:grid[k]["PE"]["oi"])
    res=max(strikes,key=lambda k:grid[k]["CE"]["oi"])
    direction=0.
    factors=result["factors"]
    def factor(name,points):
        nonlocal direction
        direction+=points
        factors.append({"name":name,"points":points})
    factor("Put/call ratio",2 if pcr>=1.3 else 1 if pcr>=1.1 else -2 if pcr<=.7 else -1 if pcr<=.9 else 0)
    if res>sup:
        pos=(spot-sup)/(res-sup)
        factor("OI wall proximity",-1 if pos>.82 else 1 if pos<.18 else 0)
    w=.5 if sideways else 1
    factor("20/50 EMA trend",w*(2 if spot>e20>e50 else -2 if spot<e20<e50 else 1 if spot>e50 else -1 if spot<e50 else 0))
    factor("RSI momentum",w*(-.5 if r>=68 else .5 if r>=55 or r<=32 else -.5 if r<=45 else 0))
    change=(spot/daily[-2]-1)*100
    factor("Change from previous close",1.5 if change>=1 else 1 if change>=.4 else -1.5 if change<=-1 else -1 if change<=-.4 else 0)
    iv_high=iv>16.5
    term_spike=iv>term*1.12
    expiry_near=(expiry-observed.date()).days<=1
    event=term_spike or expiry_near
    if iv<12.5 and abs(direction)<=1.5:
        view="volatile"
    elif direction>=1.8:
        view="bullish"
    elif direction<=-1.8:
        view="bearish"
    elif iv_high:
        view="neutral"
    elif direction>.4:
        view="bullish"
    elif direction<-.4:
        view="bearish"
    else:
        view="neutral"
    if view=="neutral":
        # Independent neutral evidence instead of the original abs(direction) bug.
        neutral_checks={"low_direction":abs(direction)<1.8,"sideways":sideways,
                        "rich_iv":iv_high,"inside_oi_walls":sup<spot<res}
        confidence=25*sum(neutral_checks.values())
        factors.append({"name":"Neutral agreement","checks":neutral_checks})
    elif view=="volatile":
        confidence=0
    else:
        confidence=percentile(abs(direction)/4.5*100)
    result.update(view=view,confidence=confidence,direction_score=round(direction,2),pcr=round(pcr,3),pcr_change=round(pcr_change,3) if pcr_change is not None else None,
                  atm_iv=round(iv,2),monthly_iv=term,event_risk=event,sideways=sideways,
                  spot=spot,expiry=str(expiry),lot_size=lot,support=sup,resistance=res,
                  expected_move=round(move*100,2),ema20=round(e20,2),ema50=round(e50,2),rsi=round(r,2))
    result["volatility_checks"]={"low_iv":iv<13.5,"term_spike":term_spike,"expiry_near":expiry_near,"volatile":view=="volatile"}
    result["calendar_dte"]=(expiry-observed.date()).days
    result["monthly_expiry"]=monthly_expiry
    if view=="volatile" or iv<13.5 or event:
        labels={"low_iv":"ATM IV below 13.5%","term_spike":"Near IV exceeds monthly IV by 12%","expiry_near":"Expiry within one calendar day","volatile":"Low IV and unclear direction"}
        return reject("; ".join(labels[k] for k,failed in result["volatility_checks"].items() if failed))
    if confidence<MIN_CONFIDENCE or (view=="neutral" and not sideways):
        return reject("Insufficient regime confidence")
    near=[k for k in strikes if abs(k-spot)<=spot*.02]
    step=min((b-a for a,b in zip(near,near[1:])),default=min(b-a for a,b in zip(strikes,strikes[1:])))
    off=max(step,round(spot*.0075/step)*step)
    wing=max(step,round(move*spot*.6/step)*step)
    def pick(target,typ,condition):
        pool=[k for k in strikes if condition(k) and liquid(k,typ)]
        return min(pool,key=lambda k:abs(k-target)) if pool else None
    def leg(k,typ,side):
        if k is None or not liquid(k,typ):
            raise ValueError("No liquid hedge")
        q=grid[k][typ]
        return dict(strike=k,type=typ,side=side,contract=q["symbol"],premium=q["bid"] if side=="SELL" else q["ask"])
    candidates=[]
    def add(key,name,spec,width,lower=None,upper=None):
        if width<=0:
            return
        legs=[leg(*l) for l in spec]
        credit=sum(l["premium"]*(1 if l["side"]=="SELL" else -1) for l in legs)
        loss=width-credit
        if credit<=0 or loss<=0 or len({l["contract"] for l in legs})!=len(legs):
            return
        ev=expected_pnl(legs,spot,move,direction,view=="neutral")
        # Expiry probability under the original rough distribution; not a calibrated win rate.
        be=[lower-credit] if lower is not None else []
        if upper is not None:
            be.append(upper+credit)
        sigma=max(move,.002)
        pop=((cdf(math.log(be[-1]/spot)/sigma) if upper is not None else 1)
             -(cdf(math.log(be[0]/spot)/sigma) if lower is not None else 0)) if all(x>0 for x in be) else None
        candidates.append(dict(key=key,name=name,legs=sorted(legs,key=lambda x:x["side"]!="BUY"),
            credit=round(credit,2),max_profit=round(credit*lot,2),max_loss=round(loss*lot,2),lot_size=lot,
            breakevens=[round(b,2) for b in be],expiry_pop=percentile(100*pop) if pop is not None else None,
            modeled_expiry_ev=round(ev*lot,2),edge=round(ev/loss,6),
            profit_target=round(credit*lot*.5,2),loss_alert=round(loss*lot*.5,2)))
    p=pick(spot-wing,"PE",lambda k:k<spot)
    c=pick(spot+wing,"CE",lambda k:k>spot)
    pw=pick(p-off,"PE",lambda k:k<p) if p is not None else None
    cw=pick(c+off,"CE",lambda k:k>c) if c is not None else None
    if view=="bullish" and p is not None and pw is not None:
        add("bull_put_spread","Bull Put Spread",[(pw,"PE","BUY"),(p,"PE","SELL")],p-pw,lower=p)
    if view=="bearish" and c is not None and cw is not None:
        add("bear_call_spread","Bear Call Spread",[(cw,"CE","BUY"),(c,"CE","SELL")],cw-c,upper=c)
    if view=="neutral":
        if None not in (p,c,pw,cw):
            add("iron_condor","Iron Condor",[(pw,"PE","BUY"),(p,"PE","SELL"),(c,"CE","SELL"),(cw,"CE","BUY")],max(p-pw,cw-c),lower=p,upper=c)
        bp=pick(atm-off,"PE",lambda k:k<atm)
        bc=pick(atm+off,"CE",lambda k:k>atm)
        if bp is not None and bc is not None:
            add("iron_butterfly","Iron Butterfly",[(bp,"PE","BUY"),(atm,"PE","SELL"),(atm,"CE","SELL"),(bc,"CE","BUY")],max(atm-bp,bc-atm),lower=atm,upper=atm)
    result["candidates"]=sorted(candidates,key=lambda x:-x["edge"])
    if not candidates:
        return reject("No liquid defined-risk credit structure")
    best=max(candidates,key=lambda x:x["edge"])
    result["best"]=best
    if best["edge"]<MIN_EDGE:
        return reject("Modeled expiry edge below threshold")
    if result["analysis_only"]:
        return dict(result,eligible=False,model_eligible=True,reason="Analysis-only: entry cutoff passed")
    return dict(result,eligible=True,model_eligible=True,reason="Eligible analytical candidate; requires confirmation and analyst review")
