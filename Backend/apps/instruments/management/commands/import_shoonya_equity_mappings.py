"""Load regular NSE equity mappings for a single local Shoonya organization."""
import csv
from collections import defaultdict
from io import BytesIO
import re
from zipfile import BadZipFile, ZipFile

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
import requests

from apps.brokers.models import Broker
from apps.instruments.models import BrokerInstrument, Instrument


SOURCE = "https://api.shoonya.com/NSE_symbols.txt.zip"
MAX_BYTES = 8 * 1024 * 1024


def parse_equities(lines):
    rows = csv.DictReader(lines)
    required = {"Exchange", "Token", "Symbol", "TradingSymbol", "Instrument"}
    if not required.issubset(rows.fieldnames or ()):
        raise ValueError("Unexpected Shoonya NSE master header.")
    by_symbol, by_token = defaultdict(set), defaultdict(set)
    for row in rows:
        if row["Exchange"] != "NSE" or row["Instrument"] != "EQ":
            continue
        symbol = (row["Symbol"] or "").strip()
        trading_symbol = (row["TradingSymbol"] or "").strip()
        token = (row["Token"] or "").strip()
        if (not re.fullmatch(r"[A-Z0-9&._-]{1,90}", symbol)
                or trading_symbol != f"{symbol}-EQ" or not re.fullmatch(r"[1-9][0-9]{0,14}", token)):
            continue
        by_symbol[symbol].add((token, trading_symbol))
        by_token[token].add(symbol)
    return {
        symbol: next(iter(hits))
        for symbol, hits in by_symbol.items()
        if len(hits) == 1 and len(by_token[next(iter(hits))[0]]) == 1
    }


def download_master():
    data = bytearray()
    with requests.get(SOURCE, timeout=(5, 20), stream=True, allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError("Unexpected Shoonya master HTTP status.")
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError("Shoonya archive is too large.")
    with ZipFile(BytesIO(data)) as archive:
        entry = archive.getinfo("NSE_symbols.txt")
        if entry.file_size > MAX_BYTES:
            raise ValueError("Shoonya master is too large.")
        return parse_equities(archive.read(entry).decode("utf-8-sig").splitlines())


class Command(BaseCommand):
    help = "Import today's regular NSE equity mappings for one local Shoonya organization. Dry run by default."

    def add_arguments(self, parser):
        parser.add_argument("--organization", required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.SETTINGS_MODULE != "config.settings.dev":
            raise CommandError("This importer is restricted to local development.")
        broker = Broker.objects.filter(broker_code="SHOONYA", is_active=True,
                                       organization__slug=options["organization"],
                                       organization__is_active=True).first()
        if broker is None:
            raise CommandError("No active Shoonya broker for that organization.")
        try:
            index = download_master()
        except (requests.RequestException, ValueError, BadZipFile, KeyError) as exc:
            raise CommandError("Could not read Shoonya's NSE master. No mappings changed.") from exc
        matches = {
            instrument_id: index[symbol] for instrument_id, symbol in Instrument.objects.filter(
                is_active=True, instrument_type=Instrument.InstrumentType.EQ,
                exchange__exchange_code="NSE",
            ).values_list("id", "trading_symbol") if symbol in index
        }
        if not matches:
            raise CommandError("No exact NSE equity matches. No mappings changed.")
        self.stdout.write(f"Matched {len(matches)} NSE equity instruments.")
        if not options["apply"]:
            return
        today = timezone.localdate()
        with transaction.atomic():
            Broker.objects.select_for_update().get(pk=broker.pk)
            existing = set(BrokerInstrument.objects.filter(
                broker=broker, effective_from=today,
            ).values_list("instrument_id", flat=True))
            rows = [BrokerInstrument(
                broker=broker, instrument_id=pk, broker_instrument_token=token,
                broker_trading_symbol=symbol, effective_from=today, effective_to=today,
            ) for pk, (token, symbol) in matches.items() if pk not in existing]
            # Never replace an existing mapping (including an operator-disabled row).
            BrokerInstrument.objects.bulk_create(rows, batch_size=250)
        self.stdout.write(f"Created {len(rows)} mappings for today. No trading settings changed or orders sent.")
