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


def compare_and_sync_nse_asv(
    file_path: Path | str | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, object]:
    """
    Compare the NSE F&O permitted lot-size `.asv`/CSV file against Instrument Master
    and safely synchronize only missing or outdated fields without duplicating or
    deleting existing valid records.
    """
    path = Path(file_path) if file_path else DEFAULT_ASV_PATH
    if not path.exists():
        raise FileNotFoundError(f"ASV instrument file not found: {path}")

    nse, _ = Exchange.objects.get_or_create(
        exchange_code=Exchange.ExchangeCode.NSE,
        defaults={"exchange_name": "National Stock Exchange", "is_active": True},
    )

    stats: dict[str, object] = {
        "total_rows": 0,
        "total_csv_records": 0,
        "total_existing_records": Instrument.objects.count(),
        "already_complete": 0,
        "updated_missing_fields": 0,
        "new_added": 0,
        "duplicates_detected": 0,
        "invalid_skipped": 0,
        "underlyings_created": 0,
        "underlyings_updated": 0,
        "futures_created": 0,
        "futures_updated": 0,
        "unmapped_fields": ["ISIN", "Strike Price", "CE/PE", "Tick Size"],
        "dry_run": dry_run,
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
    seen_symbols: set[str] = set()
    existing_by_symbol = {
        inst.trading_symbol.upper(): inst
        for inst in Instrument.objects.filter(exchange=nse)
    }

    def _sync_record(
        *,
        trading_symbol: str,
        underlying_symbol: str,
        company_name: str,
        instrument_type: str,
        segment: str,
        series: str,
        expiry_date: date | None,
        lot_size: int,
        is_future: bool,
    ) -> None:
        key = trading_symbol.upper()
        if key in seen_symbols:
            stats["duplicates_detected"] = int(stats["duplicates_detected"]) + 1
            return
        seen_symbols.add(key)
        stats["total_csv_records"] = int(stats["total_csv_records"]) + 1

        existing = existing_by_symbol.get(key)
        if existing is None:
            if not dry_run:
                created_obj = Instrument.objects.create(
                    exchange=nse,
                    trading_symbol=trading_symbol,
                    instrument_token=f"NSE-{trading_symbol}",
                    underlying_symbol=underlying_symbol,
                    company_name=company_name,
                    instrument_type=instrument_type,
                    segment=segment,
                    series=series,
                    expiry_date=expiry_date,
                    lot_size=lot_size,
                    tick_size=Decimal("0.0500"),
                    is_active=True,
                )
                existing_by_symbol[key] = created_obj
            stats["new_added"] = int(stats["new_added"]) + 1
            if is_future:
                stats["futures_created"] = int(stats["futures_created"]) + 1
            else:
                stats["underlyings_created"] = int(stats["underlyings_created"]) + 1
            return

        update_fields: list[str] = []
        if not existing.instrument_token:
            existing.instrument_token = f"NSE-{trading_symbol}"
            update_fields.append("instrument_token")
        if not existing.underlying_symbol:
            existing.underlying_symbol = underlying_symbol
            update_fields.append("underlying_symbol")
        if company_name and existing.company_name != company_name:
            existing.company_name = company_name
            update_fields.append("company_name")
        if existing.instrument_type != instrument_type:
            existing.instrument_type = instrument_type
            update_fields.append("instrument_type")
        if not existing.segment:
            existing.segment = segment
            update_fields.append("segment")
        if series and not existing.series:
            existing.series = series
            update_fields.append("series")
        if expiry_date is not None and existing.expiry_date != expiry_date:
            existing.expiry_date = expiry_date
            update_fields.append("expiry_date")
        if lot_size >= 1 and existing.lot_size != lot_size:
            existing.lot_size = lot_size
            update_fields.append("lot_size")
        if not existing.is_active:
            existing.is_active = True
            update_fields.append("is_active")

        if update_fields:
            if not dry_run:
                existing.save(update_fields=update_fields + ["updated_at"])
            stats["updated_missing_fields"] = int(stats["updated_missing_fields"]) + 1
            if is_future:
                stats["futures_updated"] = int(stats["futures_updated"]) + 1
            else:
                stats["underlyings_updated"] = int(stats["underlyings_updated"]) + 1
        else:
            stats["already_complete"] = int(stats["already_complete"]) + 1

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
                sub_expiries: list[tuple[int, str, date | None]] = []
                for idx in range(2, len(raw_row)):
                    lbl = raw_row[idx].strip().upper()
                    if lbl:
                        sub_expiries.append((idx, lbl, parse_asv_expiry_date(lbl)))
                if sub_expiries:
                    expiry_columns = sub_expiries
                continue
            if symbol == "SYMBOL":
                continue
            if not symbol:
                stats["invalid_skipped"] = int(stats["invalid_skipped"]) + 1
                continue

            stats["total_rows"] = int(stats["total_rows"]) + 1
            spot_type = (
                Instrument.InstrumentType.EQ
                if is_equity_section
                else Instrument.InstrumentType.INDEX
            )
            spot_segment = "NSE-EQ" if is_equity_section else "NSE-INDEX"
            spot_series = "EQ" if is_equity_section else ""

            _sync_record(
                trading_symbol=symbol,
                underlying_symbol=symbol,
                company_name=name,
                instrument_type=spot_type,
                segment=spot_segment,
                series=spot_series,
                expiry_date=None,
                lot_size=1,
                is_future=False,
            )

            for col_idx, exp_label, exp_date in expiry_columns:
                if col_idx >= len(raw_row):
                    continue
                lot_str = raw_row[col_idx].strip()
                if not lot_str:
                    continue
                try:
                    lot_val = int(lot_str)
                except ValueError:
                    stats["invalid_skipped"] = int(stats["invalid_skipped"]) + 1
                    continue
                if lot_val < 1:
                    stats["invalid_skipped"] = int(stats["invalid_skipped"]) + 1
                    continue

                fut_symbol = f"{symbol}-{exp_label}-FUT"
                _sync_record(
                    trading_symbol=fut_symbol,
                    underlying_symbol=symbol,
                    company_name=name,
                    instrument_type=Instrument.InstrumentType.FUT,
                    segment="NSE-FO",
                    series="FUT",
                    expiry_date=exp_date,
                    lot_size=lot_val,
                    is_future=True,
                )

    return stats


def import_nse_asv_file(file_path: Path | str | None = None) -> dict[str, object]:
    """Idempotently compare and synchronize NSE `.asv` Instrument Master records."""
    return compare_and_sync_nse_asv(file_path=file_path, dry_run=False)
