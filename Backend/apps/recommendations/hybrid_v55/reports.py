"""Validate and expose historical simulations; no order or recommendation IDs."""
from collections import defaultdict
from datetime import date
import hashlib
import json
import math

from .engine import VERSION

SCOPES=("archive","archive common","kite")
WALLETS=(20000,100000)
START="2022-01-03"
END="2026-11-13"
RULES=("Original V55 has first priority; no new V55 replacement.",
       "Weighted Risky V1 fallback only on no-original-signal days, minimum estimated opening turnover INR 100 crore.",
       "Compression: 3 completed 5m bars within 1.2%; bullish breakout and minimum INR 75 crore estimated opening turnover.",
       "Structure stop 0.3–2.5%; target up to 4R capped at known resistance, minimum 1.25R. Time exit 15:14 IST.",
       "0.5% modeled risk, whole shares, INR 100,000 daily entry turnover, maximum three entries.")
CAUTION="Retrospective simulations, not live returns. Higher drawdown and weaker 2026 Kite results; no independent forward validation. Order execution and live signals unavailable."


def _finite_number(value):
    try:
        return type(value) in (int,float) and math.isfinite(value)
    except OverflowError:
        return False


def _reject_nonfinite(value):
    if isinstance(value,dict):
        for key, item in value.items():
            if key != "ledger":_reject_nonfinite(item)
    elif isinstance(value,list):
        for item in value:_reject_nonfinite(item)
    elif type(value) is float and not math.isfinite(value):
        raise ValueError("Nonfinite summary value")


def _reject_json_constant(value):
    raise ValueError("Nonfinite JSON number")


def _read_json(path):
    if path.stat().st_size>100_000_000:raise ValueError("Research report too large")
    source=path.read_bytes()
    if len(source)>100_000_000:raise ValueError("Research report too large")
    return source,json.loads(source,parse_constant=_reject_json_constant)


def _validate_summary(summary, *, gross_and_years=False):
    if not isinstance(summary,dict):raise ValueError("Invalid summary")
    _reject_nonfinite(summary)
    for field in ("net","fees","dd","win_rate"):
        if not _finite_number(summary[field]):raise ValueError("Nonfinite or invalid summary number")
    for field in ("trades","days","pending"):
        if type(summary[field]) is not int or summary[field]<0:raise ValueError("Invalid summary count")
    if summary["days"]>summary["trades"] or summary["pending"]!=0:
        raise ValueError("Inconsistent counts or unresolved trades")
    if summary["fees"]<0 or summary["dd"]<0 or not 0<=summary["win_rate"]<=100:
        raise ValueError("Invalid summary metrics")
    for field in ("wins","losses"):
        if field in summary and (type(summary[field]) is not int or not 0<=summary[field]<=summary["trades"]):
            raise ValueError("Invalid outcome count")
    if "wins" in summary and "losses" in summary:
        if summary["wins"]+summary["losses"]>summary["trades"]:
            raise ValueError("Inconsistent outcomes")
    if "wins" in summary and abs(round(100*summary["wins"]/max(1,summary["trades"]),2)-summary["win_rate"])>.011:
        raise ValueError("Inconsistent win rate")
    if gross_and_years or "gross" in summary:
        if not _finite_number(summary["gross"]) or abs(summary["gross"]-summary["fees"]-summary["net"])>.02:
            raise ValueError("Inconsistent gross/fee/net totals")
    if gross_and_years or "years" in summary:
        years=summary["years"]
        if not isinstance(years,dict) or any(str(y) not in {str(yr) for yr in range(2022,2027)} or not _finite_number(v) for y,v in years.items()):
            raise ValueError("Invalid annual summary")
        if abs(sum(years.values())-summary["net"])>(len(years)+1)*.005+.000001:
            raise ValueError("Inconsistent annual totals")


def validate_ledger(summary,ledger,capital,*,slippage=.0005):
    _validate_summary(summary)
    if not isinstance(ledger,list) or not 1<=len(ledger)<=5000:raise ValueError("Invalid ledger size")
    by_day=defaultdict(list);seen=set()
    for t in ledger:
        d=date.fromisoformat(t["date"])
        if not START<=str(d)<=END:raise ValueError("Invalid date")
        if (t["date"],t["ticker"],t["minute"]) in seen:raise ValueError("Duplicate trade")
        seen.add((t["date"],t["ticker"],t["minute"]))
        if not isinstance(t["ticker"],str) or not 1<=len(t["ticker"])<=50:raise ValueError("Invalid ticker")
        for field in ("net","gross","fee","entry","stop","target"):
            if not _finite_number(t[field]):raise ValueError("Nonfinite trade")
        if type(t["shares"]) is not int or t["shares"]<=0 or not 0<t["stop"]<t["entry"] or t["fee"]<0:
            raise ValueError("Invalid sizing")
        if not 15<=t["minute"]<=359 or not t["minute"]<=t["exit_minute"]<=360:
            raise ValueError("Invalid modeled time")
        if t["reason"]=="pending":raise ValueError("Unresolved trade cannot be published")
        if abs(t["gross"]-t["fee"]-t["net"])>.011:raise ValueError("Inconsistent net P&L")
        by_day[t["date"]].append(t)
    if any(len(ts)>3 or sum(t["entry"]*t["shares"] for t in ts)>100000.01 for ts in by_day.values()):
        raise ValueError("Violation of frozen daily entry limits")
    if summary["trades"]!=len(ledger) or summary["days"]!=len(by_day):
        raise ValueError("Inconsistent counts")
    net=sum(t["net"] for t in ledger);fees=sum(t["fee"] for t in ledger)
    if not _finite_number(net) or not _finite_number(fees) or abs(net-summary["net"])>.011 or abs(fees-summary["fees"])>.011:
        raise ValueError("Inconsistent totals")
    if "gross" in summary and abs(sum(t["gross"] for t in ledger)-summary["gross"])>.011:
        raise ValueError("Inconsistent gross total")
    equity=peak=capital;dd=0;points=[[0,round(capital*100)]];years=defaultdict(float)
    for d,ts in sorted(by_day.items()):
        for t in sorted(ts,key=lambda x:x["exit_minute"]):
            equity+=t["net"];peak=max(peak,equity);dd=max(dd,peak-equity);years[d[:4]]+=t["net"]
        if not _finite_number(equity*100):raise ValueError("Nonfinite equity")
        points.append([(date.fromisoformat(d)-date.fromisoformat(START)).days+1,round(equity*100)])
    if not _finite_number(dd) or abs(dd-summary["dd"])>.02:raise ValueError("Inconsistent drawdown")
    wins=sum(t["net"]>0 for t in ledger);losses=sum(t["net"]<0 for t in ledger)
    if abs(round(100*wins/len(ledger),2)-summary["win_rate"])>.011:raise ValueError("Inconsistent win rate")
    if summary.get("wins",wins)!=wins or summary.get("losses",losses)!=losses:
        raise ValueError("Inconsistent win/loss counts")
    if "years" in summary and any(abs(years.get(y,0)-summary["years"].get(y,0))>.011 for y in set(years)|set(summary["years"])):
        raise ValueError("Inconsistent annual ledger totals")
    if "traded_dates" in summary and set(summary["traded_dates"])!=set(by_day):
        raise ValueError("Inconsistent traded dates")
    return dict(capital=capital,net=round(net,2),fees=round(fees,2),trades=len(ledger),days=len(by_day),wins=wins,losses=losses,
        win_rate=summary["win_rate"],dd=summary["dd"],pending=0,years={k:round(v,2) for k,v in sorted(years.items())},
        equity_points=points,slippage=slippage,daily_cap=100000,start=START,end=END)


def _check_manifest(ledger,scope,manifest):
    dates,universe=manifest
    if any(t["date"] not in dates for t in ledger):
        raise ValueError("Ledger dates outside the baseline calendar")
    if scope!="archive" and any(t["ticker"] not in universe for t in ledger):
        raise ValueError("Ledger symbols outside the matched universe")


def read_report(path,*,manifest=None):
    """Accept only the exact selected 75cr/4R 15:14 scenario from the audited report."""
    source,data=_read_json(path)
    old=data["results"][0]["config"]
    expected=dict(old,exitminute=359)
    fixed=dict(turn=75,width=.012,bars=3,atr_mult=0,opening_fraction=0,close_strength=.6,breakout_min=0,
        relative_vol=0,clearance=1.25,require_known=False,retest=False,target=4,cutoff=285,
        exitminute=359,maxhold=0,trail=0,riskmin=.003,riskmax=.025,gainmin=.04,opening_strength=False)
    if expected!=fixed:raise ValueError("Unexpected benchmark")
    candidate=next(x for x in data["results"] if x["config"]==fixed)
    out=[]
    for scope in SCOPES:
        for capital in WALLETS:
            item=candidate["results"][scope][str(capital)]
            ledger=item["base"]["ledger"]
            summary=validate_ledger(item["base"],ledger,capital)
            if manifest is not None:
                _check_manifest(ledger,scope,manifest)
                # The baseline manifest gives the comparison domain. This checks
                # the traded rows, not all no-trade days in the hybrid source.
                summary["comparison_manifest_checked"]=True
                summary["baseline_manifest_sessions"]=len(manifest[0])
            stress=item["stress"]
            if "ledger" in stress:
                stress_summary=validate_ledger(stress,stress["ledger"],capital,slippage=.001)
                if manifest is not None:_check_manifest(stress["ledger"],scope,manifest)
                summary["stress_net"]=stress_summary["net"]
                summary["stress_ledger_verified"]=True
            else:
                _validate_summary(stress,gross_and_years=True)
                summary["stress_net"]=stress["net"]
                summary["stress_ledger_verified"]=False
            summary["stress_slippage"]=.001
            # Stable source fingerprint distinguishes every tenant and scenario.
            digest=hashlib.sha256(source+b"|"+VERSION.encode()+f"|{scope}|{capital}".encode()).hexdigest()
            out.append((scope,capital,digest,summary,ledger))
    return out


def read_baselines(path, *, include_manifest=False):
    """Validate the matching original V55 ledger before displaying comparisons."""
    source,data=_read_json(path)
    date_list,universe_list=data["dates"],data["universe"]
    if not isinstance(date_list,list) or not isinstance(universe_list,list) or len(date_list)!=1199 or len(universe_list)!=496:
        raise ValueError("Unexpected comparison manifest")
    if any(type(d) is not str or date.fromisoformat(d).isoformat()!=d or not START<=d<=END for d in date_list):
        raise ValueError("Invalid comparison calendar")
    if any(type(s) is not str or not s or s.strip()!=s or len(s)>50 for s in universe_list):
        raise ValueError("Invalid comparison universe")
    dates,universe=set(date_list),set(universe_list)
    if len(dates)!=1199 or len(universe)!=496 or min(dates)!=START or max(dates)!=END:
        raise ValueError("Unexpected comparison calendar or universe")
    manifest=(dates,universe)
    out={}
    source_sha=hashlib.sha256(source).hexdigest()
    for scope in SCOPES:
        for capital in WALLETS:
            item=data["results"][scope]["v55"][str(capital)]["all"]
            summary=validate_ledger(item,item["ledger"],capital)
            _check_manifest(item["ledger"],scope,manifest)
            summary.pop("equity_points",None)
            summary["source_sha256"]=source_sha
            summary["archive_sessions"]=len(dates)
            out[scope,capital]=summary
    return (out,manifest) if include_manifest else out
