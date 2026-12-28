"""Private local NIFTY Options Radar quote-paper observer.
GET-only Kite market data through the existing scoped dev session. No orders,
no investor feed publication. No raw quote redistribution. Stores only private
strategy decisions, modeled fills, and diagnostics from observations after start.
"""
import os, csv, io, json, math, time
from datetime import datetime,timedelta,time as hm
from pathlib import Path
import requests

from django.conf import settings
from apps.marketdata.local_kite_quotes import active_local_kite_session
from apps.marketdata.kite_read_limits import paced_read, record_read, scope_id, shared_master
from .observer_policy import session_open, scan_window, entry_window, retry_read, select_expiries, monthly_iv_issue
from .engine import analyze, IST, stamp

# Initialized once by the local, tenant-scoped management command.
DATE=LOG=SUMMARY=LOCK=SCOPE=None
SYMBOL="NIFTY"
FEE=20.0
FEE_BPS=12.0
SLIPPAGE=.05
DAILY_CAP=10000

def execution_quotes(snap, legs, lot, closing=False):
    observed=stamp(snap["observed_at"])
    chain={q["contract"]:(q,typ,row["strike"]) for row in snap["chain"] for typ,q in (("CE",row["CE"]),("PE",row["PE"]))}
    prices=[]
    for leg in legs:
        if leg["contract"] not in chain:
            return None
        q,typ,strike=chain[leg["contract"]]
        if typ!=leg["type"] or strike!=leg["strike"]:
            return None
        side=leg["side"]
        if closing: side="SELL" if side=="BUY" else "BUY"
        try:
            bid,ask=float(q["bid"]),float(q["ask"])
            age=(observed-stamp(q["observed_at"])).total_seconds()
            qty=int(q["ask_qty"] if side=="BUY" else q["bid_qty"])
            if not all(math.isfinite(x) for x in (bid,ask)) or not 0<bid<=ask or not 0<=age<=90 or qty<lot:
                return None
        except (KeyError,TypeError,ValueError,OverflowError):
            return None
        prices.append(ask if side=="BUY" else bid)
    return prices


def cashflow(legs, prices, closing=False):
    return sum(p*(1 if (l["side"]=="SELL")!=closing else -1) for l,p in zip(legs,prices))


def max_width(legs):
    widths=[]
    for typ in ("PE","CE"):
        buys=[l["strike"] for l in legs if l["type"]==typ and l["side"]=="BUY"]
        sells=[l["strike"] for l in legs if l["type"]==typ and l["side"]=="SELL"]
        if not buys and not sells: continue
        if len(buys)!=1 or len(sells)!=1:
            raise ValueError("Not a paired spread")
        width=(sells[0]-buys[0]) if typ=="PE" else (buys[0]-sells[0])
        if width<=0: raise ValueError("Unhedged structure")
        widths.append(width)
    return max(widths)


def now():return datetime.now(IST)
def log(event,**v):
    with LOG.open("a",encoding="utf-8") as f:
        f.write(json.dumps(dict(at=now().isoformat(),event=event,**v),allow_nan=False)+"\n")
def save(obj):
    from ..scanner_journal import write_json
    write_json(SUMMARY, obj, allow_nan=False, indent=2)


def dt(s):
    x=datetime.fromisoformat(s)
    return x.replace(tzinfo=IST) if x.tzinfo is None else x.astimezone(IST)

class Data:
    @property
    def day(self):
        return getattr(self, "_day", DATE)

    def emit(self, *args, **kwargs):
        return (getattr(self, "_emit", None) or log)(*args, **kwargs)

    def __init__(self, *, scope=None, day=None, emit=None, guard=None):
        self.scope = SCOPE if scope is None else scope
        self._day = DATE if day is None else day
        self._emit = emit
        self.guard = (lambda: None) if guard is None else guard
        auth=active_local_kite_session()
        if not auth or auth[2]!=self.scope:raise RuntimeError("Scoped Kite market-data session unavailable")
        self._identity=auth
        self._headers={"X-Kite-Version":"3","Authorization":"token "+auth[0]+":"+auth[1]}
        self._scope_id=scope_id(self.scope,auth[:2])
        self.oi0={}
        self.daily=[]
    def get(self,path,params=None):
        self.guard()
        if active_local_kite_session()!=self._identity:
            raise RuntimeError("Scoped Kite session changed")
        if path not in ("instruments/NSE","instruments/NFO","quote") and not path.startswith("instruments/historical/"):
            raise ValueError("Read-only endpoint whitelist")
        kind="historical" if path.startswith("instruments/historical/") else path.split("/")[0]
        def guard():
            self.guard()
            if active_local_kite_session()!=self._identity:
                raise RuntimeError("Scoped Kite session changed")
        def fetch():
            with paced_read(kind,guard=guard):
                return requests.get("https://api.kite.trade/"+path,params=params,headers=self._headers,timeout=15,allow_redirects=False)
        def load():
            try:
                r,retries=retry_read(fetch,allow_retry=lambda: session_open(now()))
                guard()
                if retries and r.status_code==200:self.emit("data_recovered",attempts=retries+1)
                if r.status_code!=200:
                    record_read(self._scope_id,kind,r.status_code)
                    raise RuntimeError(f"Kite market-data HTTP {r.status_code}")
                data=r.content.decode("utf-8-sig") if kind=="instruments" else r.json()["data"]
            except (requests.RequestException,ValueError,KeyError,TypeError):
                record_read(self._scope_id,kind,None)
                raise
            record_read(self._scope_id,kind,200,data)
            return data
        return load() if params else shared_master(self._scope_id,path,guard,load)
    def init(self):
        rows=list(csv.DictReader(io.StringIO(self.get("instruments/NSE"))))
        self.index=next(x for x in rows if x["tradingsymbol"]=="NIFTY 50" and x["exchange"]=="NSE")
        chain=list(csv.DictReader(io.StringIO(self.get("instruments/NFO"))))
        self.contracts=[r for r in chain if r["name"]==SYMBOL and r["instrument_type"] in ("CE","PE") and r["expiry"] and datetime.fromisoformat(r["expiry"]).date()>self.day]
        if not self.contracts:raise RuntimeError("No verified NIFTY option contracts")
        self.near,self.monthly=select_expiries({r["expiry"] for r in self.contracts}, self.day, contracts=self.contracts)
        self.near_rows=[r for r in self.contracts if r["expiry"]==self.near]
        self.month_rows=[r for r in self.contracts if r["expiry"]==self.monthly]
        lots={int(r["lot_size"]) for r in self.near_rows}
        if len(lots)!=1:raise RuntimeError("Inconsistent lot sizes")
        self.lot=lots.pop()
        t=int(self.index["instrument_token"])
        q=self.get(f"instruments/historical/{t}/day",{"from":str(self.day-timedelta(days=150))+" 00:00:00","to":str(self.day-timedelta(days=1))+" 23:59:59"})["candles"]
        self.daily=[float(c[4]) for c in q if dt(c[0]).date()<self.day]
        if len(self.daily)<50:raise RuntimeError("Insufficient completed daily candles")
        self.emit("initialized",contracts=len(self.near_rows),daily_bars=len(self.daily),scope_confirmed=True,near_expiry=self.near,monthly_expiry=self.monthly)
    def quoted(self,contracts):
        keys=["NFO:"+x["tradingsymbol"] for x in contracts]
        data={}
        for i in range(0,len(keys),300):
            data.update(self.get("quote",[("i",k) for k in keys[i:i+300]]))
        return data
    def snapshot(self):
        history=self.get(f"instruments/historical/{int(self.index['instrument_token'])}/5minute",{"from":str(self.day)+" 09:15:00","to":now().strftime("%Y-%m-%d %H:%M:%S")})["candles"]
        spotq=self.get("quote",{"i":"NSE:NIFTY 50"}).get("NSE:NIFTY 50")
        if not spotq:raise RuntimeError("Missing underlying quote")
        spot=float(spotq["last_price"])
        spot_at=dt(spotq["timestamp"])
        atm_month=min({float(r["strike"]) for r in self.month_rows},key=lambda k:abs(k-spot))
        monthly=[r for r in self.month_rows if float(r["strike"])==atm_month]
        all_rows={r["tradingsymbol"]:r for r in self.near_rows+monthly}
        quotes=self.quoted(list(all_rows.values()))
        obs=now()
        if not 0<=(obs-spot_at).total_seconds()<=90:raise RuntimeError("Underlying quote stale")
        bars=[]
        for c in history:
            completed=dt(c[0])+timedelta(minutes=5)
            if completed<=obs and dt(c[0]).date()==self.day:
                bars.append({"close":float(c[4]),"completed_at":completed.isoformat()})
        if len(bars)<6:raise RuntimeError("Insufficient completed intraday candles")
        def monthly_values(quote_set, clock):
            vals=[]; issues=[]
            for r in monthly:
                q=quote_set.get("NFO:"+r["tradingsymbol"])
                try:
                    item=normalize(r,q,spot,clock,self.oi0) if q and q.get("timestamp") else None
                except (ValueError,TypeError,KeyError,ArithmeticError):
                    issues.append("invalid quote");continue
                issue=monthly_iv_issue(q,item,clock)
                if issue:issues.append(issue)
                else:vals.append(item["iv"])
            return vals,issues
        ivs,issues=monthly_values(quotes,obs)
        if len(ivs)!=2:
            # One bounded retry of the exact same pair, no other-strike or stale-IV substitution.
            fresh=self.quoted(monthly)
            obs=now()
            if not 0<=(obs-spot_at).total_seconds()<=90:
                raise RuntimeError("Underlying quote stale after monthly IV retry")
            ivs,issues=monthly_values(fresh,obs)
            if len(ivs)!=2:
                raise RuntimeError("Monthly ATM IV unavailable: "+(", ".join(sorted(set(issues))) or "missing paired contract"))
            self.emit("monthly_iv_recovered",attempts=2)
        # A monthly retry advances the snapshot clock. Validate ALL near OI at
        # this final clock before it can seed a baseline or influence direction.
        grid={}
        near_missing=0
        bad_iv=0
        for r in self.near_rows:
            q=quotes.get("NFO:"+r["tradingsymbol"])
            try:
                oi=q["oi"]
                if isinstance(oi,bool) or not math.isfinite(float(oi)) or float(oi)<0:
                    raise ValueError("Invalid OI")
                if not 0<=(obs-dt(q["timestamp"])).total_seconds()<=90:
                    raise ValueError("Stale or future OI")
            except (KeyError,TypeError,ValueError,OverflowError):
                near_missing+=1;continue
            item=normalize(r,q,spot,obs,self.oi0)
            if not item["iv"]:bad_iv+=1
            grid.setdefault(float(r["strike"]),{"strike":float(r["strike"])})[r["instrument_type"]]=item
        rows=[r for r in grid.values() if "CE" in r and "PE" in r]
        # Do not interpret incomplete OI walls as a complete chain.
        listed={}
        for r in self.near_rows:listed.setdefault(float(r["strike"]),set()).add(r["instrument_type"])
        expected={k for k,v in listed.items() if v=={"CE","PE"}}
        observed={r["strike"] for r in rows}
        missing=expected-observed
        near_gap=sum(abs(k-spot)<=spot*.02 for k in missing)
        coverage=len(observed)/len(expected) if expected else 0
        if missing:
            self.emit("chain_coverage",paired_observed=len(observed),paired_expected=len(expected),missing_near_atm=near_gap,unpaired_master=len(listed)-len(expected))
        if coverage<.95 or near_gap:
            raise RuntimeError(f"Incomplete chain ({len(observed)}/{len(expected)} pairs; {near_gap} near-ATM gaps); no signal")
        return dict(symbol=SYMBOL,observed_at=obs.isoformat(),expiry=self.near,spot=spot,lot_size=self.lot,
                    daily_closes=self.daily,intraday_open=float(history[0][1]),intraday_closes=bars,
                    monthly_atm_iv=sum(ivs)/2,monthly_expiry=self.monthly,chain=rows),dict(contracts=len(self.near_rows),quote_rows=len(rows)*2,
                    missing=near_missing,invalid_iv=bad_iv,paired_expected=len(expected),paired_observed=len(observed),partial_chain=bool(missing),oi_change_basis="since private observer start")

def cdf(x):return .5*(1+math.erf(x/math.sqrt(2)))
def price(s,k,t,iv,typ):
    rt=math.sqrt(t); d1=(math.log(s/k)+(.07+.5*iv*iv)*t)/(iv*rt); d2=d1-iv*rt
    if typ=="CE":return s*cdf(d1)-k*math.exp(-.07*t)*cdf(d2)
    return k*math.exp(-.07*t)*cdf(-d2)-s*cdf(-d1)
def implied(s,k,expiry,obs,mid,typ):
    t=(datetime.combine(datetime.fromisoformat(expiry).date(),hm(15,30),IST)-obs).total_seconds()/(365*86400)
    if t<=0 or mid<=0:return 0.0
    lo,hi=.0001,5.
    if not price(s,k,t,lo,typ)<mid<price(s,k,t,hi,typ):return 0.0
    for _ in range(38):
        v=(lo+hi)/2
        if price(s,k,t,v,typ)<mid:lo=v
        else:hi=v
    return (lo+hi)*50
def normalize(r,q,s,obs,base):
    depth=q.get("depth") or {}
    b=(depth.get("buy") or [{}])[0];a=(depth.get("sell") or [{}])[0]
    bid=float(b.get("price") or 0);ask=float(a.get("price") or 0)
    at=dt(q["timestamp"])
    oi=float(q.get("oi") or 0)
    key=r["tradingsymbol"]; initial=base.setdefault(key,oi)
    iv=implied(s,float(r["strike"]),r["expiry"],obs,(bid+ask)/2,r["instrument_type"]) if 0<bid<=ask and 0<=(obs-at).total_seconds()<=90 else 0.
    return dict(contract=key,bid=bid,ask=ask,bid_qty=int(b.get("quantity") or 0),ask_qty=int(a.get("quantity") or 0),
                observed_at=at.isoformat(),oi=oi,oi_change=oi-initial,iv=iv)

def main():
    if now().date()!=DATE or now().weekday()>=5 or not session_open(now()):
        raise RuntimeError("Outside today's paper session")
    with LOCK.open("x") as f:f.write(str(os.getpid()))
    result=dict(status="starting",started_at=now().isoformat(),scans=0,eligible=0,confirmed=0,closed=[],errors=0,
                simulated_entries=0,late_scans=0,net_pnl=0,source="Kite private quote analysis",mode="one-lot research only; not account or margin verified")
    position=pending=prior=exit_reason=None
    prev_scan=None; last_sample=None
    data=None
    try:
        data=Data();data.init()
        while now().date()==DATE and session_open(now()):
            # One sample per completed minute. Avoid repeated quote calls.
            bucket=now().replace(second=0,microsecond=0)
            if bucket==last_sample:time.sleep(3);continue
            last_sample=bucket
            if bucket.time()<hm(9,45):
                # Six completed 5-minute bars are required by the model.
                # Warmup heartbeats are not successful scans or data failures.
                result["status"]="warming_up";result["last_observation"]=now().isoformat();save(result)
                continue
            try:
                snap,diag=data.snapshot()
                obs=stamp(snap["observed_at"])
                # A slow quote call can finish after the market closes. Do not
                # simulate an executable fill outside the observation session.
                if obs.date()!=DATE or not session_open(obs):
                    break
                result["last_observation"]=obs.isoformat()
                result["diagnostics"]=diag
                result["research_scope"]="partial-chain exploratory" if diag["partial_chain"] else "paired listed chain"
                result["status"]="monitoring"
                if position and exit_reason:
                    prices=execution_quotes(snap,position["legs"],position["lot"],closing=True)
                    if prices is not None and snap["expiry"]==position["expiry"]:
                        gross=position["credit"]+cashflow(position["legs"],prices,True)*position["lot"]
                        cost=FEE*len(prices)*2+FEE_BPS/10000*(sum(prices)+sum(position["prices"]))*position["lot"]+SLIPPAGE*2*len(prices)*position["lot"]
                        trade={"entry":position["at"],"exit":obs.isoformat(),"strategy":position["name"],"gross":round(gross,2),"modeled_cost":round(cost,2),"net":round(gross-cost,2),"reason":exit_reason}
                        result["closed"].append(trade);result["net_pnl"]=round(sum(t["net"] for t in result["closed"]),2)
                        log("paper_exit",trade=trade);position=None;exit_reason=None;prior=None
                if pending and not entry_window(obs):
                    log("entry_expired",reason="Entry cutoff");pending=None;prior=None
                if pending and not position:
                    if obs-pending["at"]>timedelta(seconds=90):
                        log("entry_expired");pending=None
                    elif bucket>pending["bucket"]:
                        legs=pending["best"]["legs"];lot=snap["lot_size"]
                        prices=execution_quotes(snap,legs,lot)
                        if prices is not None and snap["expiry"]==pending["expiry"]:
                            credit=cashflow(legs,prices);worst=(max_width(legs)-credit)*lot
                            if 0<credit and 0<worst<=DAILY_CAP+min(result["net_pnl"],0):
                                position=dict(at=obs.isoformat(),name=pending["best"]["name"],expiry=snap["expiry"],lot=lot,legs=legs,prices=prices,credit=credit*lot,worst=worst,view=pending["view"])
                                result["simulated_entries"]+=1;log("paper_entry",strategy=position["name"],mode="one-lot diagnostic")
                            else:log("paper_entry_blocked",reason="risk cap or invalid credit")
                        else:log("paper_entry_blocked",reason="missing executable simulated depth")
                        pending=None
                if position and not exit_reason:
                    marks=execution_quotes(snap,position["legs"],position["lot"],closing=True)
                    if marks is not None and snap["expiry"]==position["expiry"]:
                        pnl=position["credit"]+cashflow(position["legs"],marks,True)*position["lot"]
                        result["open_mark"]=round(pnl,2)
                        if pnl>=position["credit"]*.5:exit_reason="target"
                        elif pnl<=-position["worst"]*.5:exit_reason="stop"
                        elif result["net_pnl"]+pnl<=-DAILY_CAP:exit_reason="daily loss cap"
                    if obs.time()>=hm(15,10):exit_reason=exit_reason or "time exit"
                if scan_window(obs) and (prev_scan is None or (obs-prev_scan).total_seconds()>=175):
                    a=analyze(snap,obs,analysis_only=not entry_window(obs));prev_scan=obs;result["scans"]+=1
                    if not entry_window(obs):result["late_scans"]+=1
                    result["last_scan"]={"view":a.get("view"),"confidence":a.get("confidence"),"eligible":a.get("eligible"),"reason":a.get("reason"),"best":(a.get("best") or {}).get("name"),"analysis_only":not entry_window(obs),"volatility_checks":a.get("volatility_checks",{}),"expiry":snap["expiry"],"monthly_expiry":snap["monthly_expiry"],"calendar_dte":a.get("calendar_dte"),"atm_iv":a.get("atm_iv"),"monthly_iv":a.get("monthly_iv")}
                    log("scan",decision=result["last_scan"],coverage=diag)
                    if position and a.get("confidence",0)>=45 and (position["view"],a.get("view")) in {("bullish","bearish"),("bearish","bullish")}:exit_reason=exit_reason or "view reversal"
                    if entry_window(obs) and not position and not pending and result["simulated_entries"]<2:
                        if a.get("eligible"):
                            result["eligible"]+=1
                            key=(a["view"],a["best"]["key"],a["expiry"])
                            if prior and key==prior["key"] and 120<=(obs-prior["at"]).total_seconds()<=360:
                                pending=dict(at=obs,bucket=bucket,best=a["best"],view=a["view"],expiry=a["expiry"]);result["confirmed"]+=1
                            prior=dict(at=obs,key=key)
                        else:prior=None
                result["open"]=bool(position);save(result)
            except (RuntimeError,ValueError,KeyError,TypeError,requests.RequestException) as e:
                # Never print an exception message from a request that could include auth.
                err=str(e) if isinstance(e,RuntimeError) else type(e).__name__
                result["errors"]+=1;result["last_error"]=err;result["last_error_at"]=now().isoformat();log("data_error",reason=err);save(result)
                if isinstance(e,RuntimeError) and ("HTTP 403" in err or "HTTP 401" in err):
                    result["status"]="blocked"
                    break
            time.sleep(2)
        if position:
            result["status"]="unresolved_paper_position"
        elif result["status"] != "blocked":
            result["status"]="finished"
    except Exception as e:
        result["status"]="blocked";result["last_error"]=str(e) if isinstance(e,RuntimeError) else type(e).__name__
    finally:
        result["ended_at"]=now().isoformat();result["open"]=bool(position);save(result)
        LOCK.unlink(missing_ok=True)

def run_observer(org_id, output_directory):
    """Run only an explicitly selected local DEBUG research session."""
    global DATE, LOG, SUMMARY, LOCK, SCOPE
    if not settings.DEBUG:
        raise RuntimeError("Private observer requires local development settings.")
    SCOPE=org_id
    DATE=now().date()
    if now().weekday()>=5 or not session_open(now()):
        raise RuntimeError("Outside today's private observation session")
    out=Path(output_directory).resolve()
    out.mkdir(parents=True,exist_ok=True)
    LOG=out/f"private-paper-{DATE}.jsonl"
    SUMMARY=out/f"private-paper-{DATE}-summary.json"
    LOCK=out/f"private-paper-{DATE}.lock"
    if any(p.exists() for p in (LOG,SUMMARY,LOCK)):
        raise RuntimeError("Session files already exist; retain them and use a new observation directory for any explicit flat-session resume.")
    main()
