"""Minute-level opening breakouts, independent annual and continuous accounts."""
from pathlib import Path
import csv, gzip, json, statistics
ROOT=Path(__file__).resolve().parent
def dump(name, rows):
    if not rows: return
    with (ROOT/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def minute(k):
    return '%02d:%02d'%divmod(555+k,60)
def average(x):return sum(x)/len(x) if x else 0
def pct(x):return round(x*100,4)
def events(file='../v13/minutes.gz'):
    for line in gzip.open(ROOT/file,'rt'):
        s,(d,base,repeat,h,m,t,seq,gain,ma,body,wick,vol),bars=json.loads(line)
        yield dict(s=s,d=d,base=base,repeat=repeat,h=h,m=m,t=t,hist=seq,gain=gain,ma=ma,body=body,wick=wick,vol=vol,bars={int(i):x for i,x in bars.items()})
def signal(r,tick=.01,decisions=None,resistance_details=None):
    def record(stage, reason):
        if decisions is not None:
            decisions[r['s']] = (stage, reason)
    record("Breakout", "No breakout by 09:40 IST")
    h,m,t,b=r['h'],r['m'],r['t'],r['bars']
    for i in range(15,25):
        if i not in b:
            return record("Watching", "Waiting for a breakout")
        if b[i][0]<=m:
            return record("Breakout", "Minute opened at or below the midpoint")
        op,hi,lo,cl=b[i]
        if hi<h+tick:
            if lo<=m:return record("Breakout", "Midpoint reached before breakout")
            continue
        e=max(op,h+tick)
        if t==0:t=e*1.03
        if t<e*1.01:
            if resistance_details is not None:
                resistance_details[r['s']] = {"basis":"entry", "reference":round(e,4),"resistance":round(t,4),
                    "room_pct":round((t/e-1)*100,4),"required_pct":1.0}
            return record("Breakout", "Less than 1% room to target at entry")
        return dict(r,t=t,i=i,e=e,stop=.999*m,room=t/e-1,risk=1-.999*m/e,amb=lo<=m)
def _price_mean(values):
    """Exact numeric mean without building a Fraction for every price.

    Binary-float denominators are powers of two, so their common denominator
    is just the largest. Keep the numerator integral, then divide once with
    the same rounding and return type as statistics.mean. Other numeric types
    and nonfinite values use the standard implementation unchanged.
    """
    if not values:
        return statistics.mean(values)
    numerator, denominator, saw_float = 0, 1, False
    for value in values:
        if type(value) is int:
            p, q = value, 1
        elif type(value) is float:
            saw_float = True
            try:
                p, q = value.as_integer_ratio()
            except (ValueError, OverflowError):
                return statistics.mean(values)
        else:
            return statistics.mean(values)
        if q > denominator:
            numerator *= q // denominator
            denominator = q
        numerator += p * (denominator // q)
    divisor = denominator * len(values)
    if not saw_float:
        quotient, remainder = divmod(numerator, divisor)
        if not remainder:
            return quotient
    return numerator / divisor

def exit_trade(x,protect=0,cap=0,buffer=0,fail=0,lock=.002):
    b,i,e,stop,t=x['bars'],x['i'],x['e'],x['stop'],x['t']
    if cap:t=min(t,e*(1+cap))
    seq=x['hist'].copy()
    for j in range(i,360):
        if j not in b:return j-1,b[j-1][3],'pending'
        a,u,v,z=b[j]
        if j>i and a>=t+buffer:return j,t,'target'
        if v<=stop:return j,min(stop,a) if j>i else stop,'protect' if stop>=e else 'stop'
        if u>=t+buffer:return j,t,'target'
        reason=None
        if j%15==14:
            seq.append(z)
            if z<x['m']:reason='midpoint'
            elif z<_price_mean(seq[-9:]):reason='MA9'
        if fail and j==i+fail-1 and z<x['h']:reason='failed'
        if reason:return (j+1,b[j+1][0],reason) if j+1 in b else (j,z,'pending')
        # A high in this minute can only affect the next minute's stop.
        if protect and u>=e*(1+protect):stop=max(stop,e*(1+lock))
    return (360,b[360][0],'time') if 360 in b else (j,z,'pending')
