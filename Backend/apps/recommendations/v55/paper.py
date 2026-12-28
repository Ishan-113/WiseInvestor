"""Local Kite market data only. V55 minute-close simulation."""
import collections, csv, datetime as dt, io, json, math, time, threading, copy
import requests
from weakref import WeakValueDictionary
from .rules import bar, screen, run, budget_replay, classify
from ..scanner_journal import write_json
from apps.marketdata.kite_read_limits import paced_read, record_read, scope_id, shared_master

IST=dt.timezone(dt.timedelta(hours=5,minutes=30))
SCOPED_SOURCE="kite-v55-verified-scoped"
def now():return dt.datetime.now(IST)
def offset(d):return d.hour*60+d.minute-555
def wait(start,k):
    deadline=start+dt.timedelta(minutes=k,seconds=4)
    while (remaining:=(deadline-now()).total_seconds())>0:
        time.sleep(min(remaining, 15))

class ProviderHTTPError(RuntimeError):
    def __init__(self,status):
        self.status=status
        super().__init__(f"Kite data HTTP {status}")


def connect(org_id, *, require_scoped=False):
    from apps.marketdata.local_kite_quotes import active_local_kite_session, read_local_kite_session
    if require_scoped:
        active = active_local_kite_session()
        auth = active[:2] if active and active[2] == org_id else None
    else:
        auth = read_local_kite_session(org_id=org_id)
    if not auth:raise ValueError('Kite session unavailable')
    key,token=auth
    scope=scope_id(org_id,auth)
    headers={'X-Kite-Version':'3'}
    headers['Authorization']='token '+key+':'+token
    def read(path, *, _retry_deadline=None, _before_request=None, **params):
        if path not in ('quote','instruments/NSE') and not path.startswith('instruments/historical/'):
            raise ValueError('Market data only')
        kind = 'historical' if path.startswith('instruments/historical/') else path.split('/')[0]
        remaining = (lambda: (_retry_deadline-now()).total_seconds()) if _retry_deadline is not None else None
        def guard():
            if _before_request is not None:
                _before_request()
            if require_scoped:
                if active_local_kite_session() != active:
                    raise ValueError('Kite session changed')
            elif read_local_kite_session(org_id=org_id) != auth:
                raise ValueError('Kite session changed')
        def load():
            try:
                data=load_data(kind,path,params,remaining,guard)
            except ProviderHTTPError as exc:
                record_read(scope,kind,exc.status)
                raise
            except (requests.RequestException,KeyError,ValueError,TimeoutError,TypeError):
                record_read(scope,kind,None)
                raise
            record_read(scope,kind,200,data)
            return data
        if params or remaining is not None or not hasattr(read,"opening_scope"):
            return load()
        return shared_master(scope,path,guard,load)
    def load_data(kind,path,params,remaining,guard):
        # One bounded retry for transient read-only failures. Each request
        # reacquires the shared pacing gate and rechecks login and deadline.
        for attempt in range(2):
            try:
                res=fetch(kind,path,params,remaining,guard)
            except (requests.Timeout,requests.ConnectionError):
                if attempt:raise
                continue
            if res.status_code not in (429,500,502,503,504):break
        if res.status_code!=200:raise ProviderHTTPError(res.status_code)
        return res.content.decode('utf-8-sig') if path=='instruments/NSE' else res.json()['data']
    def fetch(kind,path,params,remaining,guard):
        with paced_read(kind, remaining=remaining, guard=guard):
            timeout=12
            if remaining is not None:
                budget=remaining()
                if budget<1:raise TimeoutError("Quote retry budget exhausted")
                timeout=(min(2,budget/2),min(4,budget/2))
            res=requests.get('https://api.kite.trade/'+path,params=params,headers=headers,timeout=timeout,allow_redirects=False)
        guard()
        return res
    # Share only when the active local session is explicitly bound to this
    # tenant. Legacy fallback credentials do not establish a shared scope.
    pinned=active_local_kite_session()
    if pinned and pinned[2]==org_id and tuple(pinned[:2])==tuple(auth):
        def opening_guard():
            if active_local_kite_session()!=pinned:
                raise ValueError('Kite session changed')
            if not require_scoped and read_local_kite_session(org_id=org_id)!=auth:
                raise ValueError('Kite session changed')
        read.opening_scope=scope
        read.opening_guard=opening_guard
    return read

def candles(read,token,start,limit,step=1,*,deadline=None):
    # Only the prior-history request needs 85 days; opening bars are today's only.
    begin=start-dt.timedelta(days=85) if step==5 and limit==0 else start
    end=start+dt.timedelta(minutes=limit)-dt.timedelta(seconds=1)
    interval='minute' if step==1 else '5minute'
    fmt='%Y-%m-%d %H:%M:%S'
    params={'from':begin.strftime(fmt),'to':end.strftime(fmt)}
    if deadline is not None: params['_retry_deadline']=deadline
    data=read(f'instruments/historical/{int(token)}/{interval}',**params)
    if deadline is not None and now()>deadline: raise TimeoutError('Opening recovery deadline exceeded')
    days=collections.defaultdict(dict)
    for stamp,*vals in data['candles']:
        t=dt.datetime.fromisoformat(stamp)
        if t.utcoffset() is None:
            raise ValueError('Historical candle timestamp must include timezone')
        t=t.astimezone(IST)
        k=offset(t)
        if not begin<=t<=end or not 0<=k<375:continue
        if t.second or t.microsecond or k%step:
            raise ValueError('Historical candle timestamp not aligned to interval')
        o,h,l,c,v=vals[:5]
        if not (all(type(x) in (float,int) and math.isfinite(x) for x in (o,h,l,c,v)) and 0<l<=min(o,c)<=max(o,c)<=h and v>=0):
            raise ValueError('Invalid candle')
        values=[o,h,l,c,v]
        day=days[t.date()]
        if k//step in day and day[k//step]!=values:
            raise ValueError('Conflicting duplicate historical candle')
        day[k//step]=values
    return days

def history_sessions(day):
    from .scheduler import VERIFIED_YEARS, trading_day
    dates={day-dt.timedelta(days=i) for i in range(1,86)}
    if any(d.year not in VERIFIED_YEARS for d in dates):
        raise ValueError("Unverified prior trading calendar")
    return {d for d in dates if trading_day(d,automatic=True)}


def equity_tokens(master):
    stocks={}
    tokens=set()
    for r in master:
        if r["segment"]!="NSE" or r["instrument_type"]!="EQ":continue
        symbol=r["tradingsymbol"].strip()
        token=int(r["instrument_token"])
        if not symbol or symbol in stocks or token<=0 or token in tokens:
            raise ValueError("Invalid or ambiguous equity master")
        stocks[symbol]=token
        tokens.add(token)
    return stocks


def candidate(symbol,prev,date,opening,history,decisions=None,resistance_details=None):
    days,hours,closes=[],[],[]
    for day,d in sorted(history.items()):
        if day>=date:continue
        if len(d)<60 or not all(i in d for i in range(3)):
            days,hours,closes=[],[],[]
            continue
        b=[]
        for k in range(75):
            b.append(d[k] if k in d else [b[-1][3]]*4+[0])
        days.append(bar(b))
        hours.extend(bar(b[k:k+12]) for k in range(0,75,12))
        closes.extend(b[k][3] for k in range(2,75,3))
    info=screen(symbol,(date-dt.date(1970,1,1)).days,opening,hours,days,closes,prev,decisions=decisions,resistance_details=resistance_details)
    if info:
        return dict(zip('d base repeat h m t hist gain ma body wick vol'.split(),info[0]),s=symbol,bars={})

def session_timestamp(start, limit, observed):
    # Delayed requests may process old candles. Never label them as fresh.
    closed = start + dt.timedelta(minutes=limit)
    return min(closed, observed).isoformat(timespec="seconds")


def signal_evidence(start, event, trade):
    # The entry label is the simulated candle's opening minute; its OHLC
    # does not exist in full until the next minute. Keep receipt time separate.
    closed_at = start + dt.timedelta(minutes=event["i"] + 1)
    match = classify(event)
    return {
        "source": "kite_historical_candles",
        "signal_at": closed_at.isoformat(timespec="seconds"),
        "observed_at": trade["observed"],
        "breakout_level": event["h"],
        "opening_gain_pct": round(event["gain"] * 100, 4),
        "opening_volume": int(event["vol"]),
        "room_to_resistance_pct": round(event["room"] * 100, 4),
        "pattern": match[0] if match else None,
        "proposed_quantity": trade["shares"],
        "entry": trade["entry"],
        "stop": trade["stop"],
        "target": trade["target"],
    }


def quote_timestamp_issue(quote, clock):
    if not quote:
        return "Quote absent from broker response"
    try:
        stamp = dt.datetime.fromisoformat(quote["timestamp"])
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=IST)
        age = (clock-stamp).total_seconds()
    except (TypeError, ValueError, KeyError):
        return "Missing or invalid quote timestamp"
    if age < 0:
        return "Future-dated quote timestamp"
    if age > 90:
        return "Quote older than 90 seconds"
    return None


def current_quote(quote, clock):
    return quote_timestamp_issue(quote, clock) is None


def opening_quote_issue(quote, clock, completed_opening=None):
    issue = quote_timestamp_issue(quote, clock)
    if issue:
        return issue
    if completed_opening is not None:
        stamp=dt.datetime.fromisoformat(quote["timestamp"])
        if stamp.tzinfo is None: stamp=stamp.replace(tzinfo=IST)
        if stamp<completed_opening:
            return "Quote predates completed opening candle"
    try:
        values = (quote["ohlc"]["close"], quote["ohlc"]["high"], quote["volume"])
        if not all(isinstance(v, (int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in values):
            raise ValueError
        prev, high, volume = values
        if prev <= 0 or high < 0 or volume < 0 or (volume and not high):
            raise ValueError
    except (TypeError, ValueError, KeyError, OverflowError):
        return "Malformed quote price or volume"
    return None


def collect_opening_quotes(read, symbols, start, progress):
    """One opening pass, then one bounded retry per failed symbol for up to two batches.

    Never change the 90-second timestamp gate or use later quotes after the retry cutoff.
    Initial broker request errors propagate as before: do not publish a fake scan.
    """
    completed_opening=start+dt.timedelta(minutes=15)
    valid, failed, batches = {}, {}, []
    first_issues = {}
    attempted = set()
    recovered = []
    late = []
    for i in range(0,len(symbols),300):
        progress(f"Opening quote scan: {i}/{len(symbols)} checked", checked=i, universe=len(symbols))
        batch = ["NSE:"+s for s in symbols[i:i+300]]
        requested = now()
        try:
            quotes = read("quote", i=batch)
        except ProviderHTTPError as exc:
            progress(f"Opening quotes blocked: Kite HTTP {exc.status} at batch {i//300+1}", checked=i, universe=len(symbols))
            raise
        except (requests.Timeout,TimeoutError):
            progress(f"Opening quote timeout at batch {i//300+1}", checked=i, universe=len(symbols))
            raise
        received = now()
        if not isinstance(quotes,dict):
            raise ValueError("Invalid quote response")
        batch_gaps = 0
        for key in batch:
            symbol = key[4:]
            q = quotes.get(key)
            issue = opening_quote_issue(q,received,completed_opening)
            if issue:
                failed[symbol] = issue
                first_issues[symbol] = issue
                batch_gaps += 1
            else:
                valid[symbol] = q
        batches.append(dict(phase="opening", requested_at=requested.isoformat(), received_at=received.isoformat(),
                            requested=len(batch), gaps=batch_gaps))
    # Opening window ends at 09:40; preserve time for candle checks. Recovery
    # is optional and must finish by 09:31, with at most 12 seconds extra
    # and two 300-symbol requests. No extra requests outside that budget.
    retry_deadline = min(start+dt.timedelta(minutes=16), now()+dt.timedelta(seconds=12))
    gaps_to_retry = list(failed)[:600]
    for i in range(0,len(gaps_to_retry),300):
        if (retry_deadline-now()).total_seconds() < 1:
            break
        symbols_batch = gaps_to_retry[i:i+300]
        requested = now()
        attempted.update(symbols_batch)
        progress(f"Retrying quote gaps: {len(attempted)}/{len(gaps_to_retry)} checked",
                 checked=len(symbols), universe=len(symbols))
        try:
            quotes = read("quote", i=["NSE:"+s for s in symbols_batch], _retry_deadline=retry_deadline)
            if not isinstance(quotes,dict):
                raise ValueError("Invalid retry response")
        except (requests.RequestException,RuntimeError,ValueError,TimeoutError,KeyError) as exc:
            batches.append(dict(phase="retry",requested_at=requested.isoformat(),received_at=now().isoformat(),
                                requested=len(symbols_batch),error=type(exc).__name__,status=getattr(exc,"status",None)))
            break
        received = now()
        if received > retry_deadline:
            late.extend(symbols_batch)
            batches.append(dict(phase="retry",requested_at=requested.isoformat(),received_at=received.isoformat(),
                                requested=len(symbols_batch),error="Late response discarded"))
            break
        batch_gaps = 0
        for symbol in symbols_batch:
            q = quotes.get("NSE:"+symbol)
            issue = opening_quote_issue(q,received,completed_opening)
            if issue:
                failed[symbol] = issue
                batch_gaps += 1
            else:
                valid[symbol] = q
                failed.pop(symbol)
                recovered.append(symbol)
        batches.append(dict(phase="retry",requested_at=requested.isoformat(),received_at=received.isoformat(),
                            requested=len(symbols_batch),gaps=batch_gaps))
    diagnostics = dict(initial_count=len(first_issues), remaining_count=len(failed),
        recovered_count=len(recovered), recovered_symbols=sorted(recovered),
        initial_reasons=dict(collections.Counter(first_issues.values())),
        remaining_reasons=dict(collections.Counter(failed.values())),
        per_symbol={s:dict(initial_reason=reason, final_reason=failed.get(s),
                          retry_attempted=s in attempted, late_retry=s in late)
                    for s,reason in first_issues.items()},
        batches=batches, retry_deadline=retry_deadline.isoformat(), completed_opening_cutoff=completed_opening.isoformat())
    return valid, failed, diagnostics


_opening_lock=threading.Lock()
_opening_cache={}


def collect_shared_opening_quotes(read,symbols,start,progress):
    scope=getattr(read,"opening_scope",None)
    guard=getattr(read,"opening_guard",None)
    if type(scope) is not bytes or not callable(guard):
        return collect_opening_quotes(read,symbols,start,progress)
    key=(scope,start,tuple(symbols))
    guard()
    timeout=max(0,min(60,(start+dt.timedelta(minutes=282)-now()).total_seconds()))
    if not _opening_lock.acquire(timeout=timeout):
        raise TimeoutError("Shared opening quote scan did not finish in time")
    try:
        guard()
        cached=_opening_cache.get(key)
        if cached is not None and start+dt.timedelta(minutes=15)<=now()<start+dt.timedelta(minutes=16):
            result=copy.deepcopy(cached)
        else:
            result=collect_opening_quotes(read,symbols,start,progress)
            guard()
            _opening_cache.clear()
            _opening_cache[key]=copy.deepcopy(result)
        guard()
        return result
    finally:
        _opening_lock.release()


_candle_lock=threading.Lock()
_openings={}
_loading_openings=WeakValueDictionary()


def opening_bars(read,token,start,*,deadline=None):
    """Share only complete immutable opening candles within a scoped session."""
    scope=getattr(read,"opening_scope",None)
    guard=getattr(read,"opening_guard",None)
    if type(scope) is not bytes or not callable(guard):
        if deadline is None:return candles(read,token,start,15,5).get(start.date(),{})
        return candles(read,token,start,15,5,deadline=deadline).get(start.date(),{})
    guard()
    key=(scope,start,token)
    # Wait only for an identical in-flight read. A failed leader does not
    # publish partial data and the next observer can retry independently.
    with _candle_lock:
        cached=_openings.get(key)
        if cached is None:
            pending=_loading_openings.setdefault(key,threading.Lock())
    if cached is None:
        timeout=30 if deadline is None else max(0,(deadline-now()).total_seconds())
        if not pending.acquire(timeout=timeout):
            raise TimeoutError("Opening candle wait expired")
        try:
            guard()
            if deadline is not None and now()>=deadline:
                raise TimeoutError("Opening recovery deadline exceeded")
            with _candle_lock:
                cached=_openings.get(key)
            if cached is None:
                bars=candles(read,token,start,15,5,deadline=deadline).get(start.date(),{})
                guard()
                if set(bars)!={0,1,2}:return bars
                with _candle_lock:
                    if _openings and next(iter(_openings))[:2]!=key[:2]:_openings.clear()
                    cached=_openings.setdefault(key,bars)
                    if cached!=bars:raise ValueError("Opening candles revised")
        finally:
            pending.release()
    guard()
    return copy.deepcopy(cached)


def opening_bar_exclusion(d):
    """Exact completed bars can prove common rejection without a quote."""
    if set(d)!={0,1,2}:
        return None
    for row in d.values():
        if len(row)!=5 or not all(type(v) in (int,float) and math.isfinite(v) for v in row):
            return None
        o,h,l,c,v=row
        if not (0<l<=min(o,c)<=max(o,c)<=h and v>=0):
            return None
    o,h,l,c,v=bar([d[k] for k in range(3)])
    if c<=100: return "Opening close at or below INR 100"
    if v<=100000: return "Opening volume at or below 1 lakh shares"
    if c<=o: return "Opening candle did not close above its open"
    if c<(h+l)/2: return "Opening close below range midpoint"
    return None


def recover_opening_exclusions(read,stocks,start,gaps,decisions,diagnostics,attempted,deadline):
    """Never infer a rejection from missing, malformed or late provider data."""
    exclusions=diagnostics.setdefault("candle_exclusions",{})
    for symbol in sorted(set(gaps)-attempted):
        if (deadline-now()).total_seconds()<2: break
        attempted.add(symbol)
        try:
            d=opening_bars(read,stocks[symbol],start,deadline=deadline)
            reason=opening_bar_exclusion(d)
        except (ValueError,RuntimeError,TimeoutError,KeyError,TypeError,requests.RequestException) as exc:
            info=diagnostics.get("per_symbol",{}).get(symbol)
            if info is not None:
                info["recovery_error"]=str(exc) if isinstance(exc,ProviderHTTPError) else type(exc).__name__
            continue
        if reason:
            info=diagnostics.get("per_symbol",{}).get(symbol)
            if info is not None:
                info.update(final_reason=None,candle_exclusion=reason)
            decisions[symbol]=("Opening range",reason)
            exclusions[symbol]=reason
            gaps.pop(symbol)
    diagnostics["remaining_count"]=len(gaps)
    diagnostics["remaining_reasons"]=dict(collections.Counter(gaps.values()))
    diagnostics["candle_excluded_count"]=len(exclusions)


def prior_session_balance(folder, date):
    prior = []
    for path in folder.glob('*.json'):
        try:
            day = dt.date.fromisoformat(path.stem)
        except ValueError:
            continue  # Audit sidecars and unrelated JSON are not day journals.
        if path.stem == day.isoformat() and day < date:
            prior.append((day, path))
    if not prior:
        return 100000
    snapshot = json.loads(max(prior)[1].read_text())
    if not isinstance(snapshot, dict) or snapshot.get('complete') is not True:
        raise ValueError('Previous session incomplete. Review journal.')
    balance = snapshot.get('balance')
    if type(balance) not in (int, float) or not math.isfinite(balance):
        raise ValueError('Previous session balance invalid. Review journal.')
    return balance


def main(folder, on_snapshot=None, *, require_scoped=False, on_committed=None):
    start=now().replace(hour=9,minute=15,second=0,microsecond=0)
    date=start.date()
    if date.weekday()>4 or now().hour<6 or offset(now())>=16:
        raise ValueError('Start on a trading day from 06:00 to before 09:31 IST')
    folder.mkdir(exist_ok=True)
    balance=prior_session_balance(folder, date)
    path=folder/(str(date)+'.json')
    if path.exists():raise ValueError('Session already exists')
    def progress(message, **telemetry):
        # Separate from the journal: a partial scan is not a completed observation.
        write_json(path.with_suffix('.progress'), {"message":message,"at":now().isoformat(timespec="seconds"),**telemetry}, best_effort=True)

    progress("Loading NSE universe")
    org_id = int(folder.name)
    read = connect(org_id, require_scoped=True) if require_scoped else connect(org_id)
    scoped_guard=getattr(read,"opening_guard",None) if require_scoped else None
    verified_scoped=type(getattr(read,"opening_scope",None)) is bytes and callable(scoped_guard)
    if require_scoped and not verified_scoped:
        raise ValueError("Verified same-organization Kite source unavailable")
    if verified_scoped: scoped_guard()
    master=csv.DictReader(io.StringIO(read('instruments/NSE')))
    stocks=equity_tokens(master)
    universe=requests.get('https://archives.nseindia.com/content/equities/EQUITY_L.csv',timeout=15,allow_redirects=False)
    universe.raise_for_status()
    if universe.status_code!=200:raise ValueError("NSE equity universe unavailable")
    symbols=sorted({r['SYMBOL'].strip() for r in csv.DictReader(io.StringIO(universe.content.decode('utf-8-sig')),skipinitialspace=True) if r['SERIES'].strip()=='EQ'})
    if len(symbols)<1000 or not stocks.keys()>=set(symbols):raise ValueError('Incomplete equity master')
    read('quote',i='NSE:'+symbols[0])
    candles(read,stocks[symbols[0]],start,0,5)
    print('PAPER ONLY |',len(symbols),'NSE equities | starting INR',balance,'| waiting for 09:30 IST',flush=True)
    history={}
    # Warm likely candidates using 09:25 quotes. The final 09:30 screen is unchanged.
    if now()<start+dt.timedelta(minutes=14):
        progress("Waiting for 09:25 prefetch")
        wait(start,10)
        try:
            for i in range(0,len(symbols),300):
                if now()>=start+dt.timedelta(minutes=14):break
                progress(f"Preloading candidate history: {len(history)} cached")
                batch=['NSE:'+s for s in symbols[i:i+300]]
                quotes=read('quote',i=batch)
                for name in batch:
                    if now()>=start+dt.timedelta(minutes=14):break
                    q=quotes.get(name)
                    if (q and current_quote(q,now()) and q['ohlc']['close']>0
                            and q['ohlc']['high']>=max(100,1.04*q['ohlc']['close'])
                            and q['volume']>100000):
                        symbol=name[4:]
                        history[symbol]=candles(read,stocks[symbol],start,0,5)
        except (requests.RequestException, RuntimeError, ValueError, KeyError):
            # Prefetch is optional; never change the final screen because it failed.
            pass
    progress("Waiting for the completed 09:15–09:30 candle")
    wait(start,15)
    scan_started = time.monotonic()
    print("V55 opening quote scan started", now().isoformat(timespec="seconds"), flush=True)
    decisions = {}
    resistance_details = {}
    counts = {"Scanned": len(symbols), "Price passed": 0, "Volume passed": 0, "Gain passed": 0}
    watch={}
    quotes, gaps, quote_diagnostics = collect_shared_opening_quotes(read, symbols, start, progress)
    quote_diagnostics["raw_remaining_count"] = len(gaps)
    missing=len(gaps)
    for s in symbols:
        if s in gaps:
            decisions[s] = ("Data gap", gaps[s])
            continue
        q=quotes[s]
        prev=q['ohlc']['close']
        if not prev>0:
            decisions[s] = ("Data gap", "Invalid previous close")
            continue
        high = q['ohlc']['high']
        if not high>=max(100,1.04*prev):
            decisions[s] = ("Price", "High below INR 100" if high<100 else "High below 4% gain")
            continue
        counts["Price passed"] += 1
        if not q['volume']>100000:
            decisions[s] = ("Volume", "Volume at or below 1 lakh shares")
            continue
        counts["Volume passed"] += 1
        watch[s] = prev
    progress("Opening quotes reconciled", counts=counts, missing_quotes=missing, quote_diagnostics=quote_diagnostics)
    pool={}
    expected_history=history_sessions(date) if watch else set()
    for index,(s,prev) in enumerate(watch.items(),1):
        progress(f"Checking opening candles: {index}/{len(watch)} ({s})")
        d=opening_bars(read,stocks[s],start)
        if len(d)!=3:
            decisions[s] = ("Data gap", "Incomplete opening candles")
            continue
        if not 1.04<=d[2][3]/prev<=1.10:
            decisions[s] = ("Opening range", "Opening gain outside 4–10%")
            continue
        counts["Gain passed"] += 1
        if exclusion:=opening_bar_exclusion(d):
            decisions[s]=("Opening range",exclusion)
            continue
        if s not in history:
            progress(f"Loading prior candles: {index}/{len(watch)} ({s})")
            history[s]=candles(read,stocks[s],start,0,5)
        if set(history[s])!=expected_history or any(set(bars)!=set(range(75)) for bars in history[s].values()):
            decisions[s]=("Data gap","Incomplete prior-session candles")
            continue
        event=candidate(s,prev,date,[d[k] for k in range(3)],history[s], decisions=decisions,resistance_details=resistance_details)
        if event:pool[s]=event
    print('Missing quotes',missing,'| watching',list(pool),
          '| opening scan seconds',round(time.monotonic()-scan_started,1),flush=True)
    all_events=list(pool.values())
    counts["Shortlisted"] = len(pool)
    shortlisted_symbols=sorted(pool)
    progress(f"Opening scan finished: {len(pool)} shortlisted; checking completed minutes", counts=counts, shortlisted_symbols=shortlisted_symbols, missing_quotes=missing, quote_diagnostics=quote_diagnostics)
    seen={}
    historical=set()
    attempted=set()
    for limit in range(16,362):
        if pool:wait(start,limit)
        for s,event in pool.items():
            data=candles(read,stocks[s],start,limit)[date]
            if any(k not in data for k in range(15,limit)):
                progress(f"Retrying incomplete minute history: {s} through minute {limit-1}")
                data=candles(read,stocks[s],start,limit)[date]
            for k in range(15,limit):
                if k not in data:
                    progress(f"Blocked: {s} missing completed minute {k}")
                    raise ValueError(f'{s} missing minute {k}. Session incomplete')
                if event['bars'].setdefault(k,data[k][:4])!=data[k][:4]:
                    raise ValueError("Previously observed minute changed; journal retained")
        first_by_symbol = {}
        selected = []
        net,n,rows=run(all_events,balance,first_by_symbol=first_by_symbol, decisions=decisions, selected=selected, resistance_details=resistance_details)
        selected_by_symbol = {event["s"]: event for event in selected}
        active=set()
        unresolved=bool(gaps) or any(stage=="Data gap" for stage,_ in decisions.values())
        for row in rows:
            s=row['ticker']
            if s not in seen:
                observed=now()
                if unresolved or offset(observed)>limit:historical.add(s)
                seen[s]=observed.isoformat(timespec='seconds')
                print('PAPER',s,row['entry_time'],row['entry'],'observed',seen[s],flush=True)
            row['observed']=seen[s]
            if s in historical:row['historical_only']=True
            if s in selected_by_symbol:
                row["evidence"] = signal_evidence(start, selected_by_symbol[s], row)
            if row['reason']=='pending':
                active.add(s)
                for key in ('exit_time','exit','net'):row[key]=None
        if on_snapshot and rows and not unresolved:
            # Keep collecting bars even if the original strategy position has exited.
            active.update(on_snapshot(dict(complete=False, asof=session_timestamp(start,limit,now()),
                                           trades=rows), pool, first_by_symbol))
        if limit>=25:pool={s:pool[s] for s in active}
        complete=not pool
        # With no remaining candidate, recover only before the original window
        # ends. With active candidates, commit first and use spare time below.
        if gaps and complete and limit<25:
            deadline=start+dt.timedelta(minutes=24,seconds=45)
            recover_opening_exclusions(read,stocks,start,gaps,decisions,quote_diagnostics,attempted,deadline)
            missing=len(gaps)
        covered=set(decisions)==set(symbols) and not gaps and not any(stage=="Data gap" for stage,_ in decisions.values())
        if not covered:
            # An incomplete ranking cannot allocate capital. Preserve decision
            # evidence, but never carry provisional P&L or trades into tomorrow.
            rows,selected,net,n=[],[],0,0
        state=dict(complete=complete,coverage_complete=covered,status=("complete" if complete else "running") if covered else "blocked",asof=session_timestamp(start,limit,now()),missing_quotes=missing,starting=balance,
                   balance=round(balance+net,2) if complete else None,trades=rows)
        if complete:
            state["replay"] = budget_replay(selected)
        # Group symbols by outcome so the journal stores each explanation only once.
        groups = collections.defaultdict(list)
        for symbol, outcome in decisions.items():
            groups[outcome].append(symbol)
        state["scanner"] = {
            "counts": dict(counts, Entered=n),
            "shortlisted_symbols": shortlisted_symbols,
            "quote_diagnostics": quote_diagnostics,
            "resistance_details": resistance_details,
            "groups": [[stage, reason, names] for (stage, reason), names in groups.items()],
        }
        if verified_scoped and covered:
            scoped_guard()
            state.update(market_source=SCOPED_SOURCE,organization=org_id,day=str(date))
        try:
            write_json(path,state,indent=2,allow_nan=False)
        except OSError as exc:
            progress(f"Observation journal commit failed ({type(exc).__name__}) at minute {limit}")
            raise
        if on_committed and covered and rows:
            if verified_scoped: scoped_guard()
            on_committed(state)
        if complete:
            print('Paper trades',n,'net INR',net,path)
            return
        if gaps and limit<25:
            deadline=min(start+dt.timedelta(minutes=limit+1),start+dt.timedelta(minutes=24,seconds=45))
            recover_opening_exclusions(read,stocks,start,gaps,decisions,quote_diagnostics,attempted,deadline)
            missing=len(gaps)

    raise ValueError('Pending positions at close')
