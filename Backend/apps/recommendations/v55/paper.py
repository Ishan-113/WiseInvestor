"""Local Kite market data only. V55 minute-close simulation."""
import collections, csv, datetime as dt, io, json, math, time
from contextlib import nullcontext
from pathlib import Path
import requests
from .rules import bar, screen, run, budget_replay, classify

IST=dt.timezone(dt.timedelta(hours=5,minutes=30))
def now():return dt.datetime.now(IST)
def offset(d):return d.hour*60+d.minute-555
def wait(start,k):
    deadline=start+dt.timedelta(minutes=k,seconds=4)
    while (remaining:=(deadline-now()).total_seconds())>0:
        time.sleep(min(remaining, 15))

def connect(org_id, *, require_scoped=False, hub=None):
    from apps.marketdata.local_kite_quotes import active_local_kite_session, read_local_kite_session
    from ..shared_market_data import SHARED_HUB, session_fingerprint
    if require_scoped:
        active = active_local_kite_session()
        auth = active[:2] if active and active[2] == org_id else None
    else:
        auth = read_local_kite_session(org_id=org_id)
    if not auth:raise ValueError('Kite session unavailable')
    key,token=auth
    headers={'X-Kite-Version':'3'}
    headers['Authorization']='token '+key+':'+token
    active_hub = hub or SHARED_HUB
    sess_fp = session_fingerprint(key, token)
    scope = f"{org_id}:{sess_fp}"
    def read(path, *, _retry_deadline=None, **params):
        kind=path.split('/')[0]
        if path not in ('quote','instruments/NSE') and not path.startswith('instruments/historical/'):
            raise ValueError('Market data only')
        def _do_fetch():
            for attempt in range(3):
                active_hub.rate_limiter.acquire(scope, kind, now_fn=now, retry_deadline=_retry_deadline)
                timeout=12
                if _retry_deadline is not None:
                    remaining=(_retry_deadline-now()).total_seconds()
                    if remaining<1:raise TimeoutError("Quote retry budget exhausted")
                    timeout=(min(2,remaining/2),min(4,remaining/2))
                try:
                    res=requests.get('https://api.kite.trade/'+path,params=params,headers=headers,timeout=timeout,allow_redirects=False)
                except (requests.Timeout, requests.ConnectionError):
                    if attempt == 2 or (_retry_deadline is not None and (_retry_deadline - now()).total_seconds() < 1.5):
                        raise
                    time.sleep(0.5 * (attempt + 1))
                    continue
                if res.status_code in (429, 502, 503, 504) and attempt < 2 and (_retry_deadline is None or (_retry_deadline - now()).total_seconds() >= 1.5):
                    time.sleep(0.5 * (attempt + 1))
                    continue
                if res.status_code!=200:raise RuntimeError('Kite data HTTP '+str(res.status_code))
                if path=='instruments/NSE':
                    return res.content.decode('utf-8-sig')
                body = res.json()
                if not isinstance(body, dict) or body.get('status') not in (None, 'success') or 'data' not in body:
                    raise ValueError('Malformed Kite JSON envelope')
                return body['data']
        cacheable = path == 'instruments/NSE' or path.startswith('instruments/historical/')
        return active_hub.get_or_fetch(
            org_id=org_id,
            session_fp=sess_fp,
            day=now().date(),
            path=path,
            params=params,
            fetcher=_do_fetch,
            cacheable=cacheable,
        )
    read._shared_hub = active_hub
    read._shared_org_id = org_id
    read._shared_session_fp = sess_fp
    def stream(start, tokens):
        from ..hybrid_v55.kite_stream import KiteStream

        pinned = (key, token, org_id)
        if active_local_kite_session() != pinned:
            raise ValueError("Verify the organization's scoped Kite session before streaming")
        return active_hub.opening_stream(
            org_id, sess_fp, start, tokens,
            lambda: KiteStream(pinned, tokens, start, session=active_local_kite_session, now=now),
        )
    read._opening_stream = stream
    return read


def opening_stream(read, start, tokens):
    from django.conf import settings

    if not getattr(settings, "V55_KITE_STREAM_ENABLED", False):
        return nullcontext()
    from ..hybrid_v55.sessions import expected_bars
    from .scheduler import trading_day

    # This integration is restricted to verified continuous-market starts.
    if (not trading_day(start.date(), automatic=True)
            or not all(0 in expected_bars(token, start.date()) for token in tokens)):
        raise ValueError("Kite streaming is unavailable for this session calendar")
    return read._opening_stream(start, tokens)


def scan_candles(read, token, start, limit, step, stream):
    if stream is None or limit > 360:
        return candles(read, token, start, limit, step)
    current, issue = stream.bars.completed_bars(token, limit - 1, now())
    if issue:
        return {}
    if step == 5:
        current = {i // 5: bar([current[k] for k in range(i, i + 5)]) for i in range(0, limit, 5)}
    return {start.date(): current}


def restore_accepted_prefix(event, data, session_date, limit):
    """Reuse only this session's previously accepted OHLC when REST omits it."""
    session_key = (session_date - dt.date(1970, 1, 1)).days
    # screen() stores an ISO session date; legacy fixtures may use epoch days.
    event_day = event.get("d")
    if not (event_day == session_date.isoformat() or (type(event_day) is int and event_day == session_key)):
        raise ValueError("Accepted candle prefix belongs to another session")
    restored = dict(data)
    for minute, accepted in event["bars"].items():
        if not 15 <= minute < limit:
            continue
        current = restored.get(minute)
        if current is not None and current[:4] != accepted:
            raise ValueError(f"Historical candle conflicts with accepted minute {minute}")
        if current is None:
            restored[minute] = accepted
    return restored

def candles(read,token,start,limit,step=1,*,retry_deadline=None):
    # Only the prior-history request needs 85 days; opening bars are today's only.
    begin=start-dt.timedelta(days=85) if step==5 and limit==0 else start
    end=start+dt.timedelta(minutes=limit)-dt.timedelta(seconds=1)
    interval='minute' if step==1 else '5minute'
    fmt='%Y-%m-%d %H:%M:%S'
    params = {'from':begin.strftime(fmt),'to':end.strftime(fmt)}
    if retry_deadline is not None:
        params["_retry_deadline"] = retry_deadline
    data=read(f'instruments/historical/{int(token)}/{interval}', **params)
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
        if not (all(map(math.isfinite,(o,h,l,c,v))) and 0<l<=min(o,c)<=max(o,c)<=h and v>=0):
            raise ValueError('Invalid candle')
        values=[o,h,l,c,v]
        day=days[t.date()]
        if k//step in day and day[k//step]!=values:
            raise ValueError('Conflicting duplicate historical candle')
        day[k//step]=values
    return days


def stream_matches_history(read, token, start, limit, observed):
    """Check one selected prefix under a bounded provider read before review."""
    reference_due = start + dt.timedelta(minutes=limit, seconds=90)
    deadline = min(reference_due, now() + dt.timedelta(seconds=5))
    try:
        official = candles(read, token, start, limit, retry_deadline=deadline).get(start.date(), {})
    except (OSError, TimeoutError, RuntimeError, ValueError, requests.RequestException):
        return False
    return now() <= deadline and len(observed) == len(official) == limit and observed == official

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


def opening_quote_issue(quote, clock):
    issue = quote_timestamp_issue(quote, clock)
    if issue:
        return issue
    try:
        values = (quote["ohlc"]["close"], quote["ohlc"]["high"], quote["volume"])
        if not all(isinstance(v, (int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in values):
            raise ValueError
        prev, high, volume = values
        if prev <= 0 or high < 0 or volume < 0:
            raise ValueError
    except (TypeError, ValueError, KeyError, OverflowError):
        return "Malformed quote price or volume"
    return None


def collect_opening_quotes(read, symbols, start, progress):
    """One opening pass, then one bounded retry per failed symbol for up to two batches.

    Never change the 90-second timestamp gate or use later quotes after the retry cutoff.
    Initial broker request errors propagate as before: do not publish a fake scan.
    """
    hub = getattr(read, "_shared_hub", None)
    org_id = getattr(read, "_shared_org_id", None)
    sess_fp = getattr(read, "_shared_session_fp", None)
    if hub is not None and org_id is not None and sess_fp is not None:
        with hub.opening_scan(org_id, sess_fp, start.date()):
            return _opening_pass(read, symbols, start, progress, hub, org_id, sess_fp)
    return _opening_pass(read, symbols, start, progress, None, None, None)


def _opening_pass(read, symbols, start, progress, hub, org_id, sess_fp):
    from ..hybrid_v55.watch_prefilter import (
        KITE_QUOTE_MAX_BATCH,
        QUOTE_FALLBACK_BATCH,
        bounded_post_opening_refresh,
        conservative_quote_filter,
        iter_quote_batches,
        quote_size_failure,
        transient_quote_failure,
    )

    opening_end = start + dt.timedelta(minutes=15)
    if hub is not None:
        cached = hub.get_opening_snapshot(org_id, sess_fp, start.date())
        if cached is not None:
            sym_set = set(symbols)
            if sym_set <= (set(cached["quotes"]) | set(cached["gaps"])):
                quotes = {s: cached["quotes"][s] for s in symbols if s in cached["quotes"]}
                gaps = {s: cached["gaps"][s] for s in symbols if s in cached["gaps"]}
                clock = now()
                non_gap_quotes = {s: q for s, q in quotes.items() if s not in gaps}
                cached_pf = conservative_quote_filter(non_gap_quotes, {}, opening_end=opening_end)
                if (
                    not cached_pf["missing_or_stale"]
                    and all(opening_quote_issue(q, clock) is None for q in non_gap_quotes.values())
                ):
                    return quotes, gaps, cached["diagnostics"]
    initial_deadline = start + dt.timedelta(minutes=16)
    valid, failed, batches = {}, {}, []
    first_issues = {}
    use_small_batches = False
    checked = 0

    def _fetch_initial_batch(batch_syms: list[str]) -> None:
        nonlocal use_small_batches
        batch = ["NSE:" + s for s in batch_syms]
        requested = now()
        if (initial_deadline - requested).total_seconds() < 1:
            for symbol in batch_syms:
                failed[symbol] = "opening_deadline_expired"
                first_issues[symbol] = "opening_deadline_expired"
            batches.append(dict(phase="opening", requested_at=requested.isoformat(), received_at=requested.isoformat(),
                                requested=0, gaps=len(batch_syms), error="Deadline expired before request"))
            return
        try:
            quotes = read("quote", i=batch, _retry_deadline=initial_deadline)
            if not isinstance(quotes, dict):
                raise ValueError("Invalid quote response")
        except (requests.RequestException, RuntimeError, ValueError, TimeoutError) as exc:
            if len(batch_syms) > QUOTE_FALLBACK_BATCH and not use_small_batches and quote_size_failure(exc):
                use_small_batches = True
                batches.append(dict(phase="opening", requested_at=requested.isoformat(), received_at=now().isoformat(), requested=len(batch), error="Request size limit"))
                for sub in iter_quote_batches(batch_syms, batch_size=QUOTE_FALLBACK_BATCH):
                    _fetch_initial_batch(sub)
                return
            if transient_quote_failure(exc):
                for symbol in batch_syms:
                    failed[symbol] = "transient_quote_failure"
                    first_issues[symbol] = "transient_quote_failure"
                batches.append(dict(phase="opening", requested_at=requested.isoformat(),
                                    received_at=now().isoformat(), requested=len(batch),
                                    error=type(exc).__name__))
                return
            raise
        received = now()
        if received > initial_deadline:
            for symbol in batch_syms:
                failed[symbol] = "late_opening_response"
                first_issues[symbol] = "late_opening_response"
            batches.append(dict(phase="opening", requested_at=requested.isoformat(), received_at=received.isoformat(),
                                requested=len(batch), gaps=len(batch_syms), error="Late response discarded"))
            return
        batch_gaps = 0
        for key in batch:
            symbol = key[4:]
            q = quotes.get(key)
            issue = opening_quote_issue(q, received)
            if issue:
                failed[symbol] = issue
                first_issues[symbol] = issue
                batch_gaps += 1
            else:
                valid[symbol] = q
        batches.append(dict(phase="opening", requested_at=requested.isoformat(), received_at=received.isoformat(),
                            requested=len(batch), gaps=batch_gaps))

    for batch_syms in iter_quote_batches(symbols, batch_size=KITE_QUOTE_MAX_BATCH):
        progress(f"Opening quote scan: {checked}/{len(symbols)} checked", checked=checked, universe=len(symbols))
        for send_batch in (iter_quote_batches(batch_syms, batch_size=QUOTE_FALLBACK_BATCH) if use_small_batches else [batch_syms]):
            _fetch_initial_batch(send_batch)
        checked += len(batch_syms)
    # Completed-window post-09:30 refresh runs once in the shared opening pass,
    # before either Long or Hybrid evaluates quotes. Must finish by 09:31:00
    # (max +12s, up to three URL-safe <=500-symbol batches) to preserve the 09:31:30 confirmation window.
    initial_pf = conservative_quote_filter(valid, failed, opening_end=opening_end)
    for sym, reason in initial_pf["missing_or_stale"].items():
        first_issues.setdefault(sym, reason)
    retry_deadline = min(start+dt.timedelta(minutes=16), now()+dt.timedelta(seconds=12))
    if initial_pf["missing_or_stale"] and (retry_deadline - now()).total_seconds() >= 1:
        progress(f"Retrying quote gaps: {min(len(initial_pf['missing_or_stale']), 3 * KITE_QUOTE_MAX_BATCH)}/{len(initial_pf['missing_or_stale'])} checked",
                 checked=len(symbols), universe=len(symbols))
    refresh = bounded_post_opening_refresh(
        read,
        valid,
        failed,
        opening_end,
        deadline=retry_deadline,
        max_batches=3,
        batch_size=QUOTE_FALLBACK_BATCH if use_small_batches else KITE_QUOTE_MAX_BATCH,
    )
    failed = dict(refresh["prefilter"]["missing_or_stale"])
    # Keep the shared fresh/gap partitions disjoint: an unresolved quiet or stale
    # quote can remain in the refresh diagnostics, never count as a fresh quote.
    valid = {symbol: quote for symbol, quote in refresh["quotes"].items() if symbol not in failed}
    attempted = set(refresh["attempted"])
    recovered = list(refresh["recovered"])
    late = list(refresh["late_responses"])
    batches.extend(refresh["batches"])
    diagnostics = dict(
        initial_count=len(first_issues),
        remaining_count=len(failed),
        recovered_count=len(recovered),
        recovered_symbols=sorted(recovered),
        post_opening_refresh=True,
        still_pre_0930_quiet=refresh["still_pre_0930_quiet"],
        still_stale_or_missing=refresh["still_stale_or_missing"],
        not_attempted=refresh["not_attempted"],
        prefilter=dict(
            watch_count=len(refresh["prefilter"]["watch"]),
            rejected_count=len(refresh["prefilter"]["rejected"]),
            missing_or_stale_count=len(failed),
        ),
        initial_reasons=dict(collections.Counter(first_issues.values())),
        remaining_reasons=dict(collections.Counter(failed.values())),
        per_symbol={s:dict(initial_reason=reason, final_reason=failed.get(s),
                          retry_attempted=s in attempted, late_retry=s in late)
                    for s,reason in first_issues.items()},
        batches=batches,
        refresh_fallbacks_used=refresh["fallbacks_used"],
        retry_deadline=retry_deadline.isoformat(),
    )
    if hub is not None and org_id is not None and sess_fp is not None:
        hub.publish_opening_snapshot(
            org_id=org_id,
            session_fp=sess_fp,
            day=start.date(),
            quotes=valid,
            gaps=failed,
            diagnostics=diagnostics,
            attempted=len(symbols),
        )
    return valid, failed, diagnostics


def _atomic_replace(tmp: Path, target: Path, attempts: int = 8) -> None:
    """Retry atomic replace on Windows NTFS transient sharing/access violations."""
    for i in range(attempts):
        try:
            tmp.replace(target)
            return
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(0.02 * (i + 1))
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 32) or i == attempts - 1:
                raise
            time.sleep(0.02 * (i + 1))


def prior_session_balance(folder, date):
    prior = []
    for path in folder.glob('*.json'):
        try:
            day = dt.date.fromisoformat(path.stem)
        except ValueError:
            continue  # Audit sidecars and unrelated JSON are not day journals.
        if path.stem == day.isoformat() and day < date:
            prior.append((day, path))
    for _day, path in sorted(prior, reverse=True):
        try:
            snapshot = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise ValueError('Previous session journal unreadable.') from exc
        if isinstance(snapshot, dict) and snapshot.get('complete') is False and snapshot.get('balance', 0) is None:
            # Only an explicit unfinished session has a null balance.
            continue
        if not isinstance(snapshot, dict) or snapshot.get('complete') is not True:
            raise ValueError('Previous session journal malformed.')
        balance = snapshot.get('balance')
        if type(balance) not in (int, float) or not math.isfinite(balance):
            raise ValueError('Previous session balance invalid. Review journal.')
        return balance
    return 100000


def main(folder, on_snapshot=None, *, require_scoped=False):
    start=now().replace(hour=9,minute=15,second=0,microsecond=0)
    date=start.date()
    if date.weekday()>4 or now().hour<6 or offset(now())>=15:
        raise ValueError('Start on a trading day from 06:00 to before 09:30 IST')
    folder.mkdir(exist_ok=True)
    balance=prior_session_balance(folder, date)
    path=folder/(str(date)+'.json')
    if path.exists():raise ValueError('Session already exists')
    def progress(message, **telemetry):
        # Separate from the journal: a partial scan is not a completed observation.
        tmp=path.with_suffix('.progress.tmp')
        tmp.write_text(json.dumps({"message":message,"at":now().isoformat(timespec="seconds"),**telemetry}))
        _atomic_replace(tmp, path.with_suffix('.progress'))

    progress("Loading NSE universe")
    org_id = int(folder.name)
    read = connect(org_id, require_scoped=True) if require_scoped else connect(org_id)
    master=csv.DictReader(io.StringIO(read('instruments/NSE')))
    stocks={r['tradingsymbol']:int(r['instrument_token']) for r in master if r['segment']=='NSE' and r['instrument_type']=='EQ'}
    universe=requests.get('https://archives.nseindia.com/content/equities/EQUITY_L.csv',timeout=15)
    universe.raise_for_status()
    rows = csv.DictReader(io.StringIO(universe.content.decode('utf-8-sig')), skipinitialspace=True)
    listings = {r['SYMBOL'].strip(): r.get('DATE OF LISTING', '').strip()
                for r in rows if r['SERIES'].strip() == 'EQ'}
    symbols=sorted(stocks.keys() & listings.keys())
    if len(symbols)<1000:raise ValueError('Incomplete equity master')
    with opening_stream(read, start, [stocks[s] for s in symbols]) as stream:
        return _scan_market(read, start, stocks, symbols, balance, path, progress, on_snapshot, stream, listings)


def _scan_market(read, start, stocks, symbols, balance, path, progress, on_snapshot, stream, listings):
    date = start.date()
    read('quote',i='NSE:'+symbols[0])
    candles(read,stocks[symbols[0]],start,0,5)
    print('PAPER ONLY |',len(symbols),'NSE equities | starting INR',balance,'| waiting for 09:30 IST',flush=True)
    history={}
    # Warm likely candidates using 09:25 quotes. The final 09:30 screen is unchanged.
    if stream is None and now()<start+dt.timedelta(minutes=14):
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
    quotes, gaps, quote_diagnostics = collect_opening_quotes(read, symbols, start, progress)
    from ..hybrid_v55.watch_prefilter import conservative_quote_filter, shared_confirmation_queue
    opening_end = start + dt.timedelta(minutes=15)
    pf = conservative_quote_filter(quotes, gaps, opening_end=opening_end)
    unresolved_quotes = pf["missing_or_stale"]
    missing = len(unresolved_quotes)
    for s in symbols:
        if s in unresolved_quotes:
            decisions[s] = ("Data gap", unresolved_quotes[s])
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
    if missing==len(symbols):raise ValueError('No valid quotes today')
    pool={}
    confirmed_opening = None
    # Opening confirmation deadline is 09:31:30 IST (distinct from the 09:40 Long entry cutoff).
    opening_deadline = start + dt.timedelta(minutes=16, seconds=30)
    shared_org_id = getattr(read, "_shared_org_id", None)
    shared_sess_fp = getattr(read, "_shared_session_fp", None)
    if stream is None and watch and isinstance(shared_org_id, int) and shared_org_id > 0 and isinstance(shared_sess_fp, str) and shared_sess_fp:
        q_res = shared_confirmation_queue().confirm_opening(
            read,
            list(watch),
            stocks,
            start,
            org_id=shared_org_id,
            session_fp=shared_sess_fp,
            limit=15,
            step=5,
            deadline=opening_deadline,
        )
        confirmed_opening = q_res["confirmed"]
        for sym in q_res["unresolved"]:
            decisions[sym] = ("Data gap", "Opening confirmation unresolved before deadline")
    for index,(s,prev) in enumerate(watch.items(),1):
        if stream is not None and now() >= start + dt.timedelta(minutes=16, seconds=30):
            raise ValueError("Kite opening scan exceeded 90 seconds")
        progress(f"Checking opening candles: {index}/{len(watch)} ({s})")
        if confirmed_opening is not None:
            d = confirmed_opening.get(s, {})
            if s in decisions:
                continue
        else:
            d = scan_candles(read,stocks[s],start,15,5,stream).get(date,{})
        if len(d)!=3:
            if stream is not None:
                progress("Blocked: watched Kite stream opening minute missing or unverifiable")
                raise ValueError("Kite opening stream data incomplete")
            decisions[s] = ("Data gap", "Incomplete opening candles")
            continue
        if not 1.04<=d[2][3]/prev<=1.10:
            decisions[s] = ("Opening range", "Opening gain outside 4–10%")
            continue
        counts["Gain passed"] += 1
        if s not in history:
            progress(f"Loading prior candles: {index}/{len(watch)} ({s})")
            if stream is None:
                history[s]=candles(read,stocks[s],start,0,5)
            else:
                from ..hybrid_v55 import features
                from ..hybrid_v55.sessions import historical_sessions, expected_bars

                listing = dt.datetime.strptime(listings[s], "%d-%b-%Y").date()
                token = stocks[s]
                expected = {d for d in historical_sessions(date) if d >= max(listing, date - dt.timedelta(days=85))}
                _, prior = features.listed_history(token, listing)
                if any(set(prior.get(d, {})) != set(expected_bars(token, d))
                       or not all(features._valid_bar(b) for b in prior[d].values()) for d in expected):
                    progress("Blocked: watched Long history is incomplete")
                    raise ValueError("Kite opening history incomplete")
                history[s] = {d: prior[d] for d in expected}
        event=candidate(s,prev,date,[d[k] for k in range(3)],history[s], decisions=decisions,resistance_details=resistance_details)
        if event:pool[s]=event
    if stream is not None and now() >= start + dt.timedelta(minutes=16, seconds=30):
        raise ValueError("Kite opening scan exceeded 90 seconds")
    print('Missing quotes',missing,'| watching',list(pool),
          '| opening scan seconds',round(time.monotonic()-scan_started,1),flush=True)
    all_events=list(pool.values())
    counts["Shortlisted"] = len(pool)
    shortlisted_symbols=sorted(pool)
    progress(f"Opening scan finished: {len(pool)} shortlisted; checking completed minutes", counts=counts, shortlisted_symbols=shortlisted_symbols, missing_quotes=missing, quote_diagnostics=quote_diagnostics)
    seen={}
    parity = {}
    last_stream_prefix = {}
    for limit in range(16,362):
        if pool:wait(start,limit)
        for s,event in pool.items():
            retry_until = min(start + dt.timedelta(minutes=limit, seconds=12), now() + dt.timedelta(seconds=6))
            data = {}
            for attempt in range(4):
                data = scan_candles(read, stocks[s], start, limit, 1, stream).get(date, {})
                if stream is None:
                    data = restore_accepted_prefix(event, data, date, limit)
                missing_mins = [k for k in range(15, limit) if k not in data]
                if not missing_mins:
                    break
                if ((stream is None or limit > 360) and missing_mins != [limit - 1]
                        or attempt == 3 or now() >= retry_until):
                    raise ValueError(f'{s} missing minute {missing_mins[0]}. Session incomplete')
                time.sleep(1.5)
            if stream is not None:
                if limit <= 360:
                    last_stream_prefix[s] = data
                elif any(data.get(k) != candle for k, candle in last_stream_prefix[s].items()):
                    progress("Blocked: Kite stream and historical candles disagree at the cutoff")
                    raise ValueError("Kite candle source mismatch")
            for k in range(15,limit):
                event['bars'].setdefault(k,data[k][:4])
        first_by_symbol = {}
        selected = []
        net,n,rows=run(all_events,balance,first_by_symbol=first_by_symbol, decisions=decisions, selected=selected, resistance_details=resistance_details)
        selected_by_symbol = {event["s"]: event for event in selected}
        active=set()
        for row in rows:
            s=row['ticker']
            if s not in seen:
                seen[s]=now().isoformat(timespec='seconds')
                print('PAPER',s,row['entry_time'],row['entry'],'observed',seen[s],flush=True)
            row['observed']=seen[s]
            if s in selected_by_symbol:
                row["evidence"] = signal_evidence(start, selected_by_symbol[s], row)
                if stream is not None:
                    if s not in parity:
                        parity[s] = (limit <= 25 and stream_matches_history(
                            read, stocks[s], start, limit, last_stream_prefix[s],
                        ))
                    if not parity[s]:
                        row["evidence"]["source"] = "kite_stream_unverified"
            if row['reason']=='pending':
                active.add(s)
                for key in ('exit_time','exit','net'):row[key]=None
        if on_snapshot and rows:
            # Keep collecting bars even if the original strategy position has exited.
            active.update(on_snapshot(dict(complete=False, asof=session_timestamp(start,limit,now()),
                                           trades=rows), pool, first_by_symbol))
        if limit>=25:pool={s:pool[s] for s in active}
        complete=not pool
        state=dict(complete=complete,asof=session_timestamp(start,limit,now()),missing_quotes=missing,starting=balance,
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
        tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(state,indent=2))
        _atomic_replace(tmp, path)
        if complete:
            print('Paper trades',n,'net INR',net,path)
            return

    raise ValueError('Pending positions at close')
