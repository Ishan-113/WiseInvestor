"""Local private observer reporting: store aggregate outcomes, not chain quotes.

Never import into StrategyScan, publish a recommendation, or submit an order.
"""
import json
from collections import Counter
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.db import transaction
from django.core.paginator import Paginator
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from common.middleware import is_local_pilot_request
from .engine import CODE
from ..strategy_models import RadarPaperSession

REASONS = {
    "kite market-data http 504": "Kite gateway timeout (504)",
    "kite market-data http 503": "Kite service unavailable (503)",
    "kite market-data http 502": "Kite gateway error (502)",
    "kite market-data http 500": "Kite server error (500)",
    "timeout": "Market-data timeout",
    "volatility/expiry risk unsuitable for selling": "Volatility filter (legacy; specific cause not recorded)",
    "connectionerror": "Market-data connection failed",
    "distinct later monthly expiry": "Distinct monthly expiry unavailable",
    "underlying quote stale": "Underlying quote stale",
    "analysis-only: entry cutoff passed": "Model qualified; entry window closed",
    "insufficient regime confidence": "Insufficient regime confidence",
    "modeled expiry edge below threshold": "Modeled edge below threshold",
    "no liquid defined-risk credit structure": "No liquid defined-risk spread",
    "atm bid/ask is stale": "ATM bid/ask stale or illiquid",
    "monthly atm iv unavailable": "Monthly ATM IV unavailable",
    "incomplete paired chain; no signal": "Incomplete paired chain",
}


def reason_label(value, *, data_error=False):
    text=str(value or "").lower()
    specific=("ATM IV below 13.5%","Near IV exceeds monthly IV by 12%","Expiry within one calendar day","Low IV and unclear direction")
    matched=[label for label in specific if label.lower() in text]
    if matched and not data_error:return "; ".join(matched)
    for needle, label in REASONS.items():
        if needle in text:
            return label
    return "Other data failure" if data_error else "Other strategy rejection"


def decision_metadata(decision):
    """Keep only bounded rule-agreement metadata; never raw chain quotes."""
    view=decision.get("view")
    view=view if view in ("bullish","bearish","neutral","volatile") else None
    confidence=decision.get("confidence")
    if view is None or type(confidence) not in (int,float) or not 0<=confidence<=100:
        confidence=None
    return {"view":view,"confidence":confidence}

def gate_metadata(decision):
    """Safe derived facts only; absence is unknown, never a made-up zero."""
    result={}
    for key in ("expiry","monthly_expiry"):
        value=decision.get(key)
        if isinstance(value,str):
            try:result[key]=date.fromisoformat(value).isoformat()
            except ValueError:pass
    dte=decision.get("calendar_dte")
    if type(dte) is int and 0<=dte<=3650:result["calendar_dte"]=dte
    for key in ("atm_iv","monthly_iv"):
        value=decision.get(key)
        if type(value) in (int,float) and 0<value<=500:result[key]=round(value,2)
    checks=decision.get("volatility_checks")
    if isinstance(checks,dict):
        result["volatility_checks"]={key:checks[key] for key in ("low_iv","term_spike","expiry_near","volatile") if type(checks.get(key)) is bool}
    return result

def nonnegative(value):
    if type(value) is not int or value < 0:
        return 0
    return value


def money(value):
    try:
        v=Decimal(str(value))
        return str(v.quantize(Decimal("0.01"))) if v.is_finite() else "0.00"
    except (InvalidOperation, ValueError, TypeError):
        return "0.00"


def timestamp(value):
    try:
        dt=parse_datetime(str(value))
        return dt if dt and timezone.is_aware(dt) else None
    except (TypeError, ValueError):
        return None


def safe_structure(value):
    return value if value in ("Bull Put Spread","Bear Call Spread","Iron Condor","Iron Butterfly",
        "Bull Put","Bear Call","bull put spread","bear call spread","iron condor","iron butterfly") else "Defined-risk spread"


def read_observer(summary_file, log_file, day):
    raw=json.loads(summary_file.read_text(encoding="utf-8"))
    started=timestamp(raw.get("started_at"))
    observed=timestamp(raw.get("last_observation")) or timestamp(raw.get("ended_at")) or started
    if not started or not observed or timezone.localtime(started, ZoneInfo("Asia/Kolkata")).date()!=day or timezone.localtime(observed, ZoneInfo("Asia/Kolkata")).date()!=day:
        raise ValueError("Observer report date or timestamps do not match the requested session.")
    log_cutoff=max(t for t in (observed,timestamp(raw.get("last_error_at")),timestamp(raw.get("ended_at"))) if t is not None)
    history=[]
    counts=Counter()
    volatility_counts=Counter()
    prestart_errors=0
    for line in log_file.read_text(encoding="utf-8").splitlines():
        try:
            row=json.loads(line)
        except ValueError:
            continue  # observer may currently be appending the final line
        stamp=timestamp(row.get("at"))
        if not stamp or timezone.localtime(stamp, ZoneInfo("Asia/Kolkata")).date()!=day or stamp>log_cutoff+timedelta(seconds=3):
            continue
        if stamp<started:
            if row.get("event")=="data_error":
                prestart_errors+=1
            continue
        kind=row.get("event")
        if kind=="scan":
            decision=row.get("decision") or {}
            eligible=decision.get("eligible") is True
            label="Eligible for confirmation" if eligible else reason_label(decision.get("reason"))
            counts[label]+=1
            checks=decision.get("volatility_checks") or {}
            if isinstance(checks,dict):
                for key in ("low_iv","term_spike","expiry_near","volatile"):
                    if checks.get(key) is True:volatility_counts[key]+=1
            history.append({"at": stamp.isoformat(), "event":"Scan", "result":label, "eligible":eligible, "analysis_only":decision.get("analysis_only") is True, "gates":gate_metadata(decision), **decision_metadata(decision)})
        elif kind=="data_error":
            label=reason_label(row.get("reason"), data_error=True)
            counts[label]+=1
            history.append({"at":stamp.isoformat(),"event":"Data failure","result":label,"eligible":False})
        elif kind in ("paper_entry","paper_exit"):
            history.append({"at":stamp.isoformat(),"event":"Simulated entry" if kind=="paper_entry" else "Simulated exit",
                "result":"Research simulation only","eligible":False})
    closed=[]
    for trade in raw.get("closed") or []:
        entry=timestamp(trade.get("entry")); exit_at=timestamp(trade.get("exit"))
        if not entry or not exit_at: continue
        closed.append({"entry":entry.isoformat(),"exit":exit_at.isoformat(),"structure":safe_structure(trade.get("strategy")),
            "gross":money(trade.get("gross")),"cost":money(trade.get("modeled_cost")),"net":money(trade.get("net"))})
    nets=[Decimal(t["net"]) for t in closed]
    status=raw.get("status")
    if status not in ("starting","warming_up","monitoring","finished","unresolved_paper_position","error","blocked"):
        status="unknown"
    last_scan=raw.get("last_scan") or {}
    summary={
        "status":status,"started_at":started.isoformat(),"last_observation":observed.isoformat(),
        "ended_at":timestamp(raw.get("ended_at")).isoformat() if timestamp(raw.get("ended_at")) else None,
        **{key:nonnegative(raw.get(key)) for key in ("scans","eligible","confirmed","simulated_entries","errors")},
        "closed":len(closed),"wins":sum(v>0 for v in nets),"losses":sum(v<0 for v in nets),"flats":sum(v==0 for v in nets),
        "open":bool(raw.get("open")),"net_pnl":money(raw.get("net_pnl")),
        "modeled_cost":money(sum((Decimal(t["cost"]) for t in closed),Decimal(0))),
        "last_result":"Eligible for confirmation" if last_scan.get("eligible") is True else reason_label(last_scan.get("reason")),
        "last_decision":decision_metadata(last_scan),
        "reason_counts":dict(counts),"volatility_counts":dict(volatility_counts),"late_scans":nonnegative(raw.get("late_scans")),"prestart_errors":prestart_errors,"closed_trades":closed,
    }
    return observed, summary, history[-600:]


@transaction.atomic
def ingest(strategy, day, summary_file, log_file, *, prior_files=None):
    if not settings.DEBUG or strategy.code != CODE:
        raise ValueError("Private paper reporting is restricted to local Radar research.")
    observed,summary,history=read_observer(summary_file,log_file,day)
    if prior_files:
        prior_observed, prior, prior_history = read_observer(*prior_files, day)
        resumed_at = timestamp(summary["started_at"])
        # Only resume a flat, entry-free interrupted run; never lose an open trade
        # or reset a daily simulated risk budget. Keep the two time ranges distinct.
        if prior["open"] or prior["simulated_entries"] or not resumed_at or resumed_at <= prior_observed:
            raise ValueError("Prior session cannot be safely combined.")
        summary["prior_scans"] = prior["scans"]
        summary["resumed_at"] = resumed_at.isoformat()
        summary["prior_last_observation"] = prior_observed.isoformat()
        summary["started_at"] = prior["started_at"]
        for key in ("scans", "eligible", "confirmed", "errors", "prestart_errors", "late_scans"):
            summary[key] += prior[key]
        summary["reason_counts"] = dict(Counter(prior["reason_counts"]) + Counter(summary["reason_counts"]))
        summary["volatility_counts"] = dict(Counter(prior["volatility_counts"]) + Counter(summary["volatility_counts"]))
        history = (prior_history + [{"at": resumed_at.isoformat(), "event": "Observer resumed",
            "result": "New observation window after interruption", "eligible": False}] + history)[-600:]
    existing=RadarPaperSession.objects.select_for_update().filter(strategy=strategy,day=day).first()
    if existing and observed<existing.observed_at:
        return existing,False
    if existing and existing.summary==summary and existing.history==history:
        return existing,False
    record,_=RadarPaperSession.objects.update_or_create(strategy=strategy,day=day,
        defaults={"observed_at":observed,"summary":summary,"history":history})
    return record,True


def private_report_allowed(request):
    # Loopback alone also matches a reverse proxy. Require a direct local Host
    # and refuse all forwarding headers before exposing private research data.
    return bool(settings.DEBUG and is_local_pilot_request(request) and not any(
        value for key, value in request.META.items() if key.startswith("HTTP_X_FORWARDED_")
    ))


def panel_context(strategy, page_number=None):
    record=RadarPaperSession.objects.filter(strategy=strategy).order_by("-day").first()
    if not record:
        return {"paper_record":None}
    summary=record.summary
    live=summary.get("status") == "monitoring" and timezone.now()-record.observed_at<=timedelta(minutes=4)
    state="Monitoring" if live else ("Stale / interrupted" if summary.get("status") in ("monitoring","starting") else summary.get("status","Unknown").replace("_"," ").title())
    page=Paginator(record.history[::-1],10).get_page(page_number)
    rows=page.object_list
    for row in rows:
        row["local_at"]=timestamp(row["at"])
    trades=[{**t,"entry_at":timestamp(t.get("entry")), "exit_at":timestamp(t.get("exit"))} for t in summary.get("closed_trades", [])]
    last_scan_row = next((row for row in reversed(record.history) if row["event"] == "Scan"), None)
    last_scan = timestamp(last_scan_row["at"]) if last_scan_row else None
    latest_decision = decision_metadata(last_scan_row or {})
    return {"paper_last_scan":last_scan,"paper_latest_decision":latest_decision,"paper_latest_gate":(last_scan_row or {}).get("gates",{}),"paper_record":record,"paper_status":state,"paper_live":live,"paper_history":rows,"paper_history_open":page_number is not None,"paper_page":page,"paper_trades":trades}
