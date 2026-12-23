"""Shared daily trade contract. No strategy or broker execution logic."""
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

IST = timezone(timedelta(hours=5, minutes=30))
MODES = {"backtest", "forward"}
STRATEGY = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
MONTHS = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
OPTION = re.compile(r"([A-Z][A-Z0-9]*?)(\d{2})([A-Z]{3})(\d{2})(\d+(?:\.\d+)?)(CE|PE)\Z")
FIELDS = set("trade_id entry_time tradingsymbol underlying expiry strike option_type side group_service client_id qty entry_price exit_time exit_qty exit_price gross_pnl charges net_pnl broker strategy execution_source holding_minutes order_ids".split())
CENT = Decimal(".01")


def dec(value):
    if value is None or isinstance(value, bool):
        raise ValueError("Missing numeric value")
    try:
        d = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Invalid numeric value") from exc
    if not d.is_finite():
        raise ValueError("Non-finite numeric value")
    return d


def money(value):
    return float(dec(value).quantize(CENT, rounding=ROUND_HALF_UP)) if value is not None else None


def stamp(value):
    if not isinstance(value, str):
        raise ValueError("Timestamp required")
    t = datetime.fromisoformat(value)
    if t.utcoffset() != IST.utcoffset(None):
        raise ValueError("Timestamp must use IST +05:30")
    return t


def parse_symbol(symbol):
    """Supported weekly option format; reject unknown derivative spellings."""
    match = OPTION.fullmatch(symbol)
    if not match:
        raise ValueError("Unsupported option symbol format")
    underlying, day, month, year, strike, kind = match.groups()
    if month not in MONTHS:
        raise ValueError("Invalid expiry month")
    return dict(underlying=underlying, expiry=date(2000 + int(year), MONTHS[month], int(day)).isoformat(),
                strike=money(strike), option_type=kind)


def validate_trade(row, strategy=None, day=None):
    if not isinstance(row, dict) or not FIELDS <= row.keys():
        raise ValueError("Missing trade fields")
    if not isinstance(row["trade_id"], str) or not row["trade_id"].strip():
        raise ValueError("Trade ID required")
    if not STRATEGY.fullmatch(row["strategy"]) or (strategy and row["strategy"] != strategy):
        raise ValueError("Incorrect strategy")
    entry, exit = stamp(row["entry_time"]), stamp(row["exit_time"])
    if exit < entry or (day and entry.date().isoformat() != day):
        raise ValueError("Invalid trade dates")
    if row["side"] not in ("BUY", "SELL"):
        raise ValueError("Invalid side")
    if any(type(row[k]) is not int or row[k] <= 0 for k in ("qty", "exit_qty")) or row["qty"] != row["exit_qty"]:
        raise ValueError("Closed trade requires fully exited positive quantity")
    if dec(row["entry_price"]) <= 0 or dec(row["exit_price"]) <= 0:
        raise ValueError("Invalid price")
    if row["option_type"] not in (None, "CE", "PE"):
        raise ValueError("Invalid option type")
    if row["option_type"]:
        if not row["expiry"] or dec(row["strike"]) <= 0 or not row["underlying"]:
            raise ValueError("Option metadata required")
        date.fromisoformat(row["expiry"])
    if not isinstance(row["order_ids"], list) or any(not isinstance(i, str) or not i for i in row["order_ids"]):
        raise ValueError("Invalid order IDs")
    if len(set(row["order_ids"])) != len(row["order_ids"]):
        raise ValueError("Repeated order ID within trade")
    # Partial exits use quantity-weighted price; precise source price can be
    # retained in exit_legs, while display prices are rounded for JSON.
    if "exit_legs" in row:
        legs = row["exit_legs"]
        if not legs or sum(x["qty"] for x in legs) != row["exit_qty"]:
            raise ValueError("Exit leg quantity mismatch")
        if any(type(x["qty"]) is not int or x["qty"] <= 0 or dec(x["price"]) <= 0 or
               not entry <= stamp(x["time"]) <= exit for x in legs):
            raise ValueError("Invalid exit leg")
        proceeds = sum(dec(x["price"]) * x["qty"] for x in legs)
    else:
        proceeds = dec(row["exit_price"]) * row["exit_qty"]
    gross = (proceeds - dec(row["entry_price"]) * row["exit_qty"]) * (1 if row["side"] == "BUY" else -1)
    # Archived source prices are preserved unrounded separately when supplied.
    if "source_entry_price" in row:
        source_entry = dec(row["source_entry_price"])
        if source_entry <= 0 or abs(source_entry-dec(row["entry_price"])) > CENT:
            raise ValueError("Invalid archived entry price")
        gross = (proceeds - source_entry * row["exit_qty"]) * (1 if row["side"] == "BUY" else -1)
    if abs(dec(row["gross_pnl"]) - gross) > CENT + Decimal(".005") * row["exit_qty"] * (0 if "exit_legs" in row else 1):
        raise ValueError("Gross P&L mismatch")
    if row["charges"] is None:
        if row["net_pnl"] is not None:
            raise ValueError("Cannot claim net without charges")
    elif dec(row["charges"]) < 0:
        raise ValueError("Negative charges")
    elif row["net_pnl"] is not None and abs(dec(row["gross_pnl"]) - dec(row["charges"]) - dec(row["net_pnl"])) > CENT:
        raise ValueError("Net P&L mismatch")
    if abs(dec(row["holding_minutes"]) - Decimal(str((exit-entry).total_seconds()/60))) > CENT:
        raise ValueError("Holding time mismatch")
    return row


def validate_daily(doc):
    if doc.get("schema_version") != 1 or doc.get("mode") not in MODES:
        raise ValueError("Daily format or mode invalid")
    if not STRATEGY.fullmatch(doc["strategy"]):
        raise ValueError("Invalid strategy")
    day = date.fromisoformat(doc["date"]).isoformat()
    stamp(doc["generated_at"])
    if not doc["trades"]:
        raise ValueError("No-trade days have no daily trade file")
    ids = set()
    for row in doc["trades"]:
        validate_trade(row, doc["strategy"], day)
        if row["trade_id"] in ids:
            raise ValueError("Duplicate trade ID")
        ids.add(row["trade_id"])
    if doc["summary"]["total_trades"] != len(ids):
        raise ValueError("Trade count mismatch")
    return doc
