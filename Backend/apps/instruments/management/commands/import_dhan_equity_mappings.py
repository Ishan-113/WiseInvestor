"""Import unambiguous cash-equity security IDs from Dhan's public master."""
import csv
from datetime import timedelta
import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
import requests

from apps.brokers.models import Broker
from apps.instruments.models import BrokerInstrument, Instrument

SOURCE = "https://images.dhan.co/api-data/api-scrip-master-detailed.csv"
FIELDS = {"EXCH_ID", "SEGMENT", "INSTRUMENT", "ISIN", "UNDERLYING_SYMBOL", "SECURITY_ID", "SERIES"}


def _equities(lines):
    rows = csv.DictReader(lines)
    if not FIELDS.issubset(rows.fieldnames or ()):
        raise ValueError("Dhan master schema did not match.")
    index = {}
    for row in rows:
        exchange = row["EXCH_ID"]
        if (
            row["SEGMENT"] != "E" or row["INSTRUMENT"] != "EQUITY"
            or (exchange, row["SERIES"]) not in {("NSE", "EQ"), ("BSE", "A"), ("BSE", "B")}
        ):
            continue
        symbol = (row["UNDERLYING_SYMBOL"] or "").strip().upper()
        isin = (row["ISIN"] or "").strip().upper()
        security_id = (row["SECURITY_ID"] or "").strip()
        if symbol and re.fullmatch(r"[1-9][0-9]*", security_id) and re.fullmatch(r"IN[A-Z0-9]{10}", isin):
            index.setdefault((exchange, symbol), set()).add((isin, security_id))
    return index


class Command(BaseCommand):
    help = "Map regular Dhan equities by exchange/symbol and check ISIN when known. Dry run by default."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("This importer is scoped to local development.")
        try:
            with requests.Session() as session, session.get(
                SOURCE, timeout=(5, 25), allow_redirects=False, stream=True,
            ) as result:
                if result.status_code != 200:
                    raise ValueError("Unexpected Dhan master HTTP status.")
                index = _equities(line.decode("utf-8-sig") for line in result.iter_lines())
        except (requests.RequestException, ValueError) as exc:
            raise CommandError("Could not read the official Dhan equity master.") from exc

        matches = {}
        for instrument in Instrument.objects.filter(
            is_active=True, instrument_type=Instrument.InstrumentType.EQ,
            exchange__exchange_code__in=("NSE", "BSE"),
        ).select_related("exchange").iterator():
            symbol = instrument.trading_symbol.strip().upper()
            hits = index.get((instrument.exchange.exchange_code, symbol), set())
            if instrument.isin:
                hits = {entry for entry in hits if entry[0] == instrument.isin.strip().upper()}
            if len(hits) == 1:
                _, security_id = next(iter(hits))
                if not instrument.security_code or not instrument.security_code.isdecimal() or (
                    instrument.exchange.exchange_code != "BSE" or instrument.security_code == security_id
                ):
                    matches[instrument.pk] = (symbol, security_id)
        if not matches:
            raise CommandError("No unambiguous equity matches; nothing changed.")
        brokers = Broker.objects.filter(broker_code="DHAN", is_active=True)
        self.stdout.write(f"Matched {len(matches)} equity instruments for {brokers.count()} active Dhan catalog rows.")
        if not options["apply"]:
            return
        today = timezone.localdate()
        created = 0
        refreshed = 0
        with transaction.atomic():
            for broker in brokers:
                existing = {}
                for row in BrokerInstrument.objects.filter(broker=broker):
                    existing.setdefault(row.instrument_id, []).append(row)
                to_create, to_refresh = [], []
                for instrument_id, (symbol, security_id) in matches.items():
                    rows = existing.get(instrument_id, [])
                    if not rows:
                        to_create.append(BrokerInstrument(
                            broker=broker, instrument_id=instrument_id,
                            broker_instrument_token=security_id, broker_trading_symbol=symbol,
                            effective_from=today, effective_to=today + timedelta(days=7),
                        ))
                    elif len(rows) == 1:
                        row = rows[0]
                        if row.is_active and row.effective_to and row.effective_from <= today and (
                            row.broker_instrument_token, row.broker_trading_symbol
                        ) == (security_id, symbol):
                            row.effective_to = today + timedelta(days=7)
                            to_refresh.append(row)
                BrokerInstrument.objects.bulk_create(to_create, batch_size=250)
                BrokerInstrument.objects.bulk_update(to_refresh, ["effective_to"], batch_size=250)
                created += len(to_create)
                refreshed += len(to_refresh)
        self.stdout.write(f"Created {created} and refreshed {refreshed} mappings. No orders sent.")
