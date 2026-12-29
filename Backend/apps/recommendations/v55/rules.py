import datetime as dt
from operator import itemgetter
from .engine import exit_trade, minute, signal
import statistics as st
PAPER_COST = .002
PAPER_RISK_FRACTION = .005
core=lambda x:x['gain']>=.05-1e-9 and x['room']>=.015
def trade(x,goal,fail,stop=1):
    y=dict(x,stop=max(x['stop'],x['e']*(1-stop)),t=max(x['t'],x['e']*(1+goal)))
    if x.get('subscriber'):
        # Respect the stop and target shown on the published card.
        y = dict(x)
    b=y['bars']
    ex=exit_trade(y,fail=fail)
    if not ex:return None
    j,p,r=ex
    if x['i']>=20:
        for u in range(x['i']+4,min(j,x['i']+15)):
            if max(b[u-1][3],b[u][3])<x['hist'][-1]:
                j,p,r=u+1,b[u+1][0],'failed_hold'
                break
    return dict(y,exit=(j,p,r))
def replay(x):
    return trade(x,.07 if x['room']<.05 else .05,3 if x['wick']>=.15 else 0,.015 if x['wick']>=.15 else .025)


def original(x):return core(x) or (x['gain']>=.045-1e-9 and x['room']>=.015-1e-9)
def v24(x):return replay(x) if core(x) else trade(x,.10,5 if x['wick']<.15 else 0,.015)
def key(x):return x['d'],x['s']


def existing(x):return original(x) or (x['i']>=20 and x['gain']>=.04-1e-9 and x['room']>=.01-1e-9)
def v26(x):
    if x['i']>=20 and x['gain']<.05:return trade(x,.07,5,.025)
    return v24(x) if original(x) else trade(x,.10,5,.015)
filters={'all':lambda x:True,'5plus':lambda x:x['gain']>=.05,'volume':lambda x:x['vol']>=500000,'room3':lambda x:x['room']>=.03,'room1.5':lambda x:x['room']>=.015,'early':lambda x:x['i']<20,'late':lambda x:x['i']>=20,'shortwick':lambda x:x['wick']<.15,'longwick':lambda x:x['wick']>=.15,'trend':lambda x:x['ma'],'body':lambda x:x['body']>=.6,'V24':original}
filters.update(gain7=lambda x:x['gain']>=.07,below7=lambda x:x['gain']<.07,below5=lambda x:x['gain']<.05,lowvol=lambda x:x['vol']<500000,risk2=lambda x:x['risk']>=.02,risk3=lambda x:x['risk']>=.03,smallbody=lambda x:x['body']<.6,near=lambda x:x['room']<.03,far=lambda x:x['room']>=.05,first=lambda x:x['i']==15,after=lambda x:x['i']>15,base=lambda x:x['base'],repeat=lambda x:x['repeat'])
filters.update(vol250=lambda x:x['vol']>=250000,middle=lambda x:.045<=x['gain']<.07,strongclose=lambda x:x['wick']<=.1,moderate=lambda x:x['gain']<.045,wide25=lambda x:x['risk']>=.025)
filters['v33second']=lambda x:filters['room3'](x) or (filters['smallbody'](x) and filters['trend'](x))
filters['v34second']=lambda x:filters['v33second'](x) or (filters['volume'](x) and filters['longwick'](x))
filters['second35']=lambda x:filters['v34second'](x) or (filters['lowvol'](x) and filters['gain7'](x))
filters['third36']=lambda x:filters['third_gain7'](x) or (x['ma'] and x['room']<.03)
def secondary(x):return trade(x,.07,0,.015) if x['body']<.6 else trade(x,.05,0,.025)
def adjust(a,minutes=30,tag='late'):
    out=[]
    for x in a:
        j=x['i']+minutes
        if minutes and filters[tag](x) and x['exit'][0]>=j and j in x['bars'] and x['bars'][j-1][3]<x['e']:
            x=dict(x,exit=(j,x['bars'][j][0],'no_progress'))
        out.append(x)
    return out
def protect(x,trigger,lock):
    b=x['bars']
    j,out,r=x['exit']
    for m in range(x['i']+1,j+1):
        if b[m-1][1]>=x['e']*(1+trigger):break
    else:return x
    floor=x['e']*(1+lock)
    for t in range(m,j+1):
        o,h,l,c=b[t]
        if t==j and (r not in ['stop','target','pending'] or o>=x['t']):break
        if l<=floor:return dict(x,exit=(t,min(o,floor),'protect'))
    return x
def partial(x,eighty=False):
    j,out,r=x['exit']
    b=x['bars']
    e=x['e']
    floor=e*(1.002 if eighty else 1)
    for t in range(x['i'],j+int(r in ('pending','target'))):
        if b[t][1]<1.03*e:continue
        rest=x['exit']
        for u in range(t+1,j+1):
            if u==j and (r not in ['target','stop','protect','pending'] or b[u][0]>=x['t']):break
            if b[u][2]<=floor:
                rest=(u,min(b[u][0],floor),'breakeven')
                break
        return dict(x,partial=t,rest=rest,eighty=eighty)
    return x
cond=('shortwick','5plus','after')

filters['third_gain7']=lambda x:x['i']>=20 or x['wick']>=.15 or x['gain']>=.07
def classify(x):
    if existing(x) or (x['gain']>=.04-1e-9 and x['room']>=.03-1e-9 and x['risk']>=.025):return 27,(.07,0,.015)
    if filters['after'](x) and filters['risk3'](x):return 37,(.07,0,.025)
    if filters['wide25'](x) and filters['longwick'](x) and filters['body'](x):return 38,(.10,5,.015)
    if 250000<=x['vol']<500000 and x['i']>15:return 39,(.07,0,.015)
    if filters['smallbody'](x) and filters['first'](x) and filters['near'](x):return 40,(.07,5,.025)
    if filters['strongclose'](x) and filters['after'](x) and filters['base'](x):return 41,(.07,5,.025)
    if filters['middle'](x) and filters['body'](x) and filters['below5'](x):return 42,(.07,0,.025)
    if filters['wide25'](x) and filters['volume'](x) and filters['base'](x):return 43,(.05,5,.015)
    if filters['strongclose'](x) and filters['lowvol'](x) and filters['gain7'](x):return 44,(.05,0,.015)
    if all(filters[t](x) for t in ('room3','longwick','base')):return 45,(.07,3,.015)
    if all(filters[t](x) for t in ('vol250','lowvol','room3')):return 46,(.10,3,.015)
    if filters['volume'](x) and filters['risk3'](x):return 47,(.05,5,.025)
    if all(filters[t](x) for t in ('wide25','trend','base')):return 48,(.07,5,.015)
    if all(filters[t](x) for t in ('moderate','longwick','repeat')):return 49,(.05,3,.025)
    if all(filters[t](x) for t in ('lowvol','body','gain7')):return 50,(.05,3,.025)
    if all(filters[t](x) for t in ('strongclose','after','risk2')):return 51,(.05,3,.015)
    if all(filters[t](x) for t in ('lowvol','smallbody','base')):return 52,(.05,0,.015)
    if all(filters[t](x) for t in cond):return 53,(.05,0,.025)
    if all(filters[t](x) for t in ('lowvol','room3','repeat')):return 54,(.05,5,.015)
    if all(filters[t](x) for t in ('moderate','wide25','base')):return 55,(.05,0,.015)

def manage(x,stage,rule,first):
    def both(a,b):return filters[a](x) and filters[b](x)
    def finish(y):return partial(y,True) if both('volume','gain7') else y
    def reset(*args):return finish(adjust([trade(x,*args)])[0])
    if stage<55 and both('smallbody','late'):return reset(.10,3,.015)
    if stage<55 and both('smallbody','gain7'):return reset(.05,3,.025)
    y=trade(x,*rule)
    if stage==27:
        if not first:y=secondary(x)
        elif existing(x):y=v26(x)
    if stage<45 and both('room3','risk3'):y=trade(x,.07,0,.025)
    if stage<46 and both('gain7','late'):y=trade(x,.07,5,.015)
    if stage<47 and both('smallbody','repeat'):y=trade(x,.10,3,.015)
    if stage<48 and both('longwick','gain7'):y=trade(x,.07,3,.015)
    if y['t']<x['e']*1.15 and 250000<=x['vol']<500000 and filters['gain7'](x):return reset(.15,3,.025)
    y=adjust([y])[0]
    for tag,trigger,lock in [('late',.04,.02),('smallbody',.06,.04),('moderate',.03,.01),('moderate',.025,.005)]:
        if filters[tag](x):y=protect(y,trigger,lock)
    return finish(y)

def run(events,eq=100000,cost=PAPER_COST,first_by_symbol=None, decisions=None, selected=None, resistance_details=None):
    groups={}
    for x in sorted(filter(None,(signal(event, decisions=decisions, resistance_details=resistance_details) for event in events)),key=lambda x:(x['d'],x['i'],-x['base'],-x['repeat'],x['s'])):
        match=classify(x)
        if decisions is not None:
            decisions[x['s']] = (("Capacity", "Three entries already selected") if match
                                 else ("Setup", "Breakout did not match a V55 entry pattern"))
        if match:
            group=groups.setdefault(x['d'],{})
            if x['s'] in group:
                original_signal = group[x['s']]
                original_signal["duplicate"] = True
                original_signal["duplicate_count"] = original_signal.get("duplicate_count", 0) + 1
                continue
            if first_by_symbol is not None:
                first_by_symbol[x['s']] = not group
            qualified = (f"Breakout above ₹{x['h']:.2f} · opening gain {x['gain']:.1%} · "
                         f"volume {x['vol']:,.0f} · {x['room']:.1%} room to resistance · pattern {match[0]}")
            group[x['s']] = dict(manage(x,*match,not group), qualified=qualified)
    return allocate((group.values() for group in groups.values()), eq, cost, decisions, selected)


def allocate(days, eq, cost, decisions=None, selected=None):
    initial=eq
    weights=(PAPER_RISK_FRACTION,)*3
    filter_name=('second35','third36')
    rows=[]
    for candidates in days:
        cash=eq
        pnl=0
        slot=0
        for x in candidates:
            if slot and not filters[filter_name[slot-1]](x):
                if decisions is not None:
                    decisions[x['s']] = ("Setup", f"Additional criteria for entry {slot+1} not met")
                continue
            e=x['e']
            n=int(min(cash/((1+cost)*e),eq*weights[slot]/(e-x['stop']+cost*e)))
            if n<=0:
                if decisions is not None:
                    decisions[x['s']] = ("Capacity", "Cash or risk budget below one share")
                continue
            if decisions is not None:
                decisions[x['s']] = ("Entered", f"Paper entry at {minute(x['i'])} IST")
            if selected is not None:
                selected.append(x)
            cash-=n*(1+cost)*e
            j,out,reason=x['exit']
            q=(n*4//5 if x.get('eighty') else n//2) if 'partial' in x else 0
            if q:j,out,reason=x['rest']
            net=(n-q)*(out-e)+q*.03*e-n*cost*e
            pnl+=net
            rows.append(dict(date=x['d'],ticker=x['s'],slot=slot+1,entry_time=minute(x['i']),entry=e,stop=x['stop'],target=x['t'],exit_time=minute(j),exit=out,reason=reason,shares=n,partial_qty=q,partial_time=minute(x["partial"]) if q else "",partial_price=e*1.03 if q else "",net=round(net,2)))
            rows[-1].update(
                qualified=x["qualified"],
                duplicate=x.get("duplicate", False),
                duplicate_count=x.get("duplicate_count", 0),
            )
            # Preserve both branches because a resized trade may have no partial shares.
            base_minute, base_price, base_reason = x["exit"]
            replay_exit = {"base": [minute(base_minute), base_price, base_reason]}
            if "partial" in x:
                rest_minute, rest_price, rest_reason = x["rest"]
                replay_exit["partial"] = [
                    minute(x["partial"]), minute(rest_minute), rest_price,
                    rest_reason, x.get("eighty", False),
                ]
            rows[-1]["replay_exit"] = replay_exit
            slot+=1
            if slot==len(weights):break
        assert cash>=-1e-6
        eq+=pnl
    return round(eq-initial,2),len(rows),rows


def budget_replay(selected):
    # Resize the same signals, preserving first/secondary stops and exits.
    net, _, trades = allocate([selected], eq=20000, cost=PAPER_COST)
    return dict(trades=trades, net=net, balance=round(20000 + net, 2))


def sample_replay():
    # Offline example for days without a completed scan.
    setup = dict(d="Demo", h=104.99, m=103, t=111, gain=.06, body=.8, wick=.1,
                 vol=600000, hist=[99]*9, base=True, repeat=False, ma=True)
    selected = []
    run([
        dict(setup, s="DEMO-A", bars={15: [105,106,104,105], 16: [105,113,105,112]}),
        dict(setup, s="DEMO-B", bars={15: [104]*4, 16: [105,106,104,105], 17: [105,105,101,102]}),
    ], selected=selected)
    return dict(budget_replay(selected), sample=True)


def piv(b):
    a=[x[1] for x in b]
    return [a[i] for i in range(2,len(a)-2) if a[i]==max(a[i-2:i+3])]
_high = itemgetter(1)
_low = itemgetter(2)
_volume = itemgetter(4)

def bar(b):
    # Keep max/min traversal and built-in sum order exactly as before.
    # Native index getters remove Python generator overhead in the scanner.
    return b[0][0],max(map(_high,b)),min(map(_low,b)),b[-1][3],sum(map(_volume,b))
def screen(s,day,b,hours,days,closes,prev,highs=False,decisions=None,resistance_details=None):
    def reject(reason, stage="Opening range"):
        if decisions is not None:
            decisions[s] = (stage, reason)
    scale=1
    o,h,l,c,v=bar(b[:3])
    if c<=100:return reject("Opening close at or below ₹100")
    if v<=100000:return reject("Opening volume at or below 1 lakh shares")
    if not 1.04<=c/prev<=1.10:return reject("Opening gain outside 4–10%")
    m=(h+l)/2
    if len(hours)<35:return reject("Fewer than 35 historical hourly bars", "Data gap")
    if c<=o:return reject("Opening candle did not close above its open")
    if c<m:return reject("Opening close below range midpoint")
    if c<sum(sum(x[1:4])*x[4] for x in b[:3])/(3*v):return reject("Opening close below VWAP")
    if c<(sum(x[3] for x in hours[-19:])+c)/20:return reject("Opening close below 20-period average")
    base=int(max(x[1] for x in hours[-35:-4])*scale>=1.03*prev and max(x[1] for x in hours[-4:])<=1.05*min(x[2] for x in hours[-4:]))
    levels=piv(hours[-140:])+piv(days[-40:])
    lows=[x[2] for x in days[-40:]]
    levels+=[x for i,x in enumerate(lows) if 2<=i<len(lows)-2 and x==min(lows[i-2:i+3]) and x*scale>prev]
    t=min((x for x in levels if x>h),default=0)
    repeat=sum(abs(x-t)<=.005*t for x in levels)>=2
    if highs:
        if t or len(days)<20 or h<=max(x[1] for x in days[-20:]):return
    elif t*scale<1.005*(h*scale+.01):
        if resistance_details is not None:
            trigger = h*scale+.01
            resistance_details[s] = {"basis":"opening breakout", "reference":round(trigger,4), "resistance":round(t*scale,4) if t else None,
                                     "room_pct":round((t*scale/trigger-1)*100,4) if t else None, "required_pct":0.5}
        return reject("Less than 0.5% room above breakout" if t else "No resistance level above opening high")
    date=str(dt.date(1970,1,1)+dt.timedelta(days=day))
    info=[date,base,repeat,h*scale,m*scale,t*scale,[x*scale for x in closes[-19:]+[c]],c*scale/prev-1,len(closes)>=199 and c>st.mean(closes[-199:]),(c-o)/(h-l),(h-c)/(h-l),v/scale]
    return info,scale
