"""Idempotent importer for the NSE F&O permitted lot-size `.asv` file."""
import calendar
import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from django.db import transaction

from apps.instruments.models import Exchange, Instrument

DEFAULT_ASV_PATH = Path(__file__).resolve().parent / "data" / "nse_fo_mktlots.asv"

_MONTH_MAP = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}


def parse_asv_expiry_date(label: str) -> date | None:
    """Parse an `.asv` expiry column header like `DEC-26` into the last Thursday of that month."""
    cleaned = (label or "").strip().upper()
    if "-" not in cleaned:
        return None
    parts = cleaned.split("-", 1)
    month = _MONTH_MAP.get(parts[0])
    if not month:
        return None
    try:
        year_short = int(parts[1])
    except ValueError:
        return None
    year = 2000 + year_short if year_short < 100 else year_short
    last_day = calendar.monthrange(year, month)[1]
    d = date(year, month, last_day)
    # Thursday is weekday() == 3
    while d.weekday() != 3:
        d = date(year, month, d.day - 1)
    return d


def import_nse_asv_file(file_path: Path | str | None = None) -> dict[str, int]:
    """
    Parse and idempotently import NSE Index, Equity, and Futures contract metadata
    from the developer-supplied `.asv` file into Instrument Master.
    """
    path = Path(file_path) if file_path else DEFAULT_ASV_PATH
    if not path.exists():
        raise FileNotFoundError(f"ASV instrument file not found: {path}")

    nse, _ = Exchange.objects.get_or_create(
        exchange_code=Exchange.ExchangeCode.NSE,
        defaults={"exchange_name": "National Stock Exchange", "is_active": True},
    )

    stats = {
        "total_rows": 0,
        "underlyings_created": 0,
        "underlyings_updated": 0,
        "futures_created": 0,
        "futures_updated": 0,
    }

    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.reader(fh)
        rows = list(reader)

    if not rows:
        return stats

    header = [col.strip().upper() for col in rows[0]]
    expiry_columns: list[tuple[int, str, date | None]] = []
    for idx in range(2, len(header)):
        col_label = header[idx]
        if col_label:
            expiry_columns.append((idx, col_label, parse_asv_expiry_date(col_label)))

    is_equity_section = False

    with transaction.atomic():
        for raw_row in rows[1:]:
            if not raw_row or len(raw_row) < 2:
                continue
            name = raw_row[0].strip()
            symbol = raw_row[1].strip().upper()
            if not name and not symbol:
                continue
            if name.lower().startswith("derivatives on individual securities"):
                is_equity_section = True
                # Update expiry column headers if the equity sub-header specifies a subset
                sub_expiries: list[tuple[int, str, date | None]] = []
                for idx in range(2, len(raw_row)):
                    lbl = raw_row[idx].strip().upper()
                    if lbl:
                        sub_expiries.append((idx, lbl, parse_asv_expiry_date(lbl)))
                if sub_expiries:
                    expiry_columns = sub_expiries
                continue
            if not symbol or symbol == "SYMBOL":
                continue

            stats["total_rows"] += 1
            spot_type = (
                Instrument.InstrumentType.EQ
                if is_equity_section
                else Instrument.InstrumentType.INDEX
            )
            spot_segment = "NSE-EQ" if is_equity_section else "NSE-INDEX"
            spot_series = "EQ" if is_equity_section else ""

            _, created = Instrument.objects.update_or_create(
                exchange=nse,
                trading_symbol=symbol,
                defaults={
                    "instrument_token": f"NSE-{symbol}",
                    "underlying_symbol": symbol,
                    "company_name": name,
                    "instrument_type": spot_type,
                    "segment": spot_segment,
                    "series": spot_series,
                    "lot_size": 1,
                    "tick_size": Decimal("0.0500"),
                    "is_active": True,
                },
            )
            if created:
                stats["underlyings_created"] += 1
            else:
                stats["underlyings_updated"] += 1

            for col_idx, exp_label, exp_date in expiry_columns:
                if col_idx >= len(raw_row):
                    continue
                lot_str = raw_row[col_idx].strip()
                if not lot_str:
                    continue
                try:
                    lot_val = int(lot_str)
                except ValueError:
                    continue
                if lot_val < 1:
                    continue

                fut_symbol = f"{symbol}-{exp_label}-FUT"
                _, fut_created = Instrument.objects.update_or_create(
                    exchange=nse,
                    trading_symbol=fut_symbol,
                    defaults={
                        "instrument_token": f"NSE-{fut_symbol}",
                        "underlying_symbol": symbol,
                        "company_name": name,
                        "instrument_type": Instrument.InstrumentType.FUT,
                        "segment": "NSE-FO",
                        "series": "FUT",
                        "expiry_date": exp_date,
                        "lot_size": lot_val,
                        "tick_size": Decimal("0.0500"),
                        "is_active": True,
                    },
                )
                if fut_created:
                    stats["futures_created"] += 1
                else:
                    stats["futures_updated"] += 1

    return stats
