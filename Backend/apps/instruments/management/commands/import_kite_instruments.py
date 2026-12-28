"""Import NSE equity metadata from Kite into the shared instrument master."""
import csv
import getpass
from decimal import Decimal, InvalidOperation
from io import StringIO
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.instruments.models import Exchange, Instrument
from apps.marketdata.local_kite_quotes import company_org_id, local_session_path, save_local_kite_session
from integrations.brokers.exceptions import BrokerIntegrationError
from integrations.brokers.zerodha_client import ZerodhaKiteClient


def parse_nse_equities(body):
    rows = csv.DictReader(StringIO(body.lstrip("﻿")), strict=True)
    required = {"exchange", "segment", "instrument_type", "tradingsymbol", "name", "lot_size", "tick_size"}
    try:
        if not rows.fieldnames or not required.issubset(rows.fieldnames):
            raise CommandError("Kite did not return the expected instrument CSV.")
        equities = {}
        for row in rows:
            if None in row or any(row[key] is None for key in required):
                raise CommandError(f"Incomplete Kite CSV row at line {rows.line_num}.")
            if (row["exchange"], row["segment"], row["instrument_type"]) != ("NSE", "NSE", "EQ"):
                continue
            symbol, name = row["tradingsymbol"].strip(), row["name"].strip()
            lot = int(row["lot_size"])
            tick = Decimal(row["tick_size"])
            if (
                not symbol or len(symbol) > 50 or len(name) > 160 or symbol in equities
                or not 1 <= lot <= 2147483647 or not tick.is_finite()
                or not 0 < tick < 1000000 or tick != tick.quantize(Decimal(".0001"))
            ):
                raise CommandError(f"Invalid or duplicate NSE equity at CSV line {rows.line_num}.")
            equities[symbol] = (name, lot, tick)
    except (csv.Error, ValueError, InvalidOperation):
        raise CommandError(f"Invalid Kite instrument CSV at line {rows.line_num}.") from None
    if not equities:
        raise CommandError("Kite returned no NSE equities. Nothing was changed.")
    return equities


@transaction.atomic
def sync_master(equities, apply):
    exchange = Exchange.objects.filter(exchange_code="NSE").first()
    if exchange and exchange.organization_id is not None:
        raise CommandError("The NSE exchange is organization-owned. The shared import was stopped.")
    existing = {}
    if exchange:
        rows = Instrument.objects.filter(exchange=exchange)
        if apply:
            rows = rows.select_for_update()
        existing = {row.trading_symbol: row for row in rows}
    elif apply:
        exchange = Exchange.objects.create(exchange_code="NSE", exchange_name="National Stock Exchange")

    created, updated = [], []
    unchanged = skipped = 0
    now = timezone.now()
    for symbol, (name, lot, tick) in equities.items():
        row = existing.get(symbol)
        if row is None:
            created.append(Instrument(
                exchange=exchange, trading_symbol=symbol, underlying_symbol=symbol,
                company_name=name, lot_size=lot, tick_size=tick,
            ))
        elif row.organization_id is not None or row.instrument_type != Instrument.InstrumentType.EQ:
            skipped += 1
        elif (name or row.company_name, lot, tick) != (row.company_name, row.lot_size, row.tick_size):
            row.company_name = name or row.company_name
            row.lot_size, row.tick_size, row.updated_at = lot, tick, now
            updated.append(row)
        else:
            unchanged += 1
    if apply:
        Instrument.objects.bulk_create(created, batch_size=500)
        Instrument.objects.bulk_update(
            updated, ["company_name", "lot_size", "tick_size", "updated_at"], batch_size=200,
        )
    return f"created={len(created)}, updated={len(updated)}, unchanged={unchanged}, skipped={skipped}"


class Command(BaseCommand):
    help = "Preview Kite NSE equity metadata changes, or write them with --apply."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write to the configured database.")

        parser.add_argument(
            "--csv", dest="csv_path", type=Path,
            help="Approved local NSE equity CSV normalized to the Kite instrument columns; skips Kite login.",
        )

        parser.add_argument(
            "--local-quotes", action="store_true",
            help="Keep the encrypted Kite session for localhost quotes until it expires.",
        )

    def handle(self, *args, **options):
        if not options["csv_path"] and company_org_id():
            raise CommandError("Company Kite authorization belongs to Super Admin. Import an approved CSV instead.")
        if options["local_quotes"] and (options["csv_path"] or local_session_path() is None):
            raise CommandError("--local-quotes requires a Kite login under local development settings.")
        if options["csv_path"]:
            try:
                body = Path(options["csv_path"]).read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError):
                raise CommandError("Could not read the instrument CSV. Nothing was changed.") from None
        else:
            body, token = self._download_kite_csv()
        equities = parse_nse_equities(body)
        if options["local_quotes"]:
            try:
                save_local_kite_session(token)
            except (OSError, ValueError):
                raise CommandError("Could not store the local Kite quote session. No instruments were changed.") from None
            self.stdout.write("Local Kite quote session stored for this login.")
        result = sync_master(equities, options["apply"])
        self.stdout.write(f"{'Applied' if options['apply'] else 'Dry run (no changes)'}: {result}")

    def _download_kite_csv(self):
        key, secret = settings.INSTRUMENT_API_KEY, settings.INSTRUMENT_API_SECRET
        if not key or not secret:
            raise CommandError("Set INSTRUMENT_API_KEY and INSTRUMENT_API_SECRET in Backend/.env.")
        with requests.Session() as session:
            client = ZerodhaKiteClient(api_key=key, api_secret=secret, session=session)
            self.stdout.write("Sign in with your instrument app using the official Kite login page. "
                              "Replace the placeholder locally. Do not share the redirect URL.")
            self.stdout.write(ZerodhaKiteClient(api_key="INSTRUMENT_CLIENT_ID", session=session).build_login_url())
            try:
                request_token = getpass.getpass("Kite request_token from the redirect URL: ").strip()
                access_token = client.exchange_request_token(request_token=request_token)["access_token"]
                response = session.request(
                    "GET", "https://api.kite.trade/instruments/NSE",
                    headers={"X-Kite-Version": "3", "Authorization": f"token {key}:{access_token}"},
                    timeout=(5, 30), allow_redirects=False,
                )
            except (EOFError, KeyboardInterrupt):
                raise CommandError("Kite login cancelled. Nothing was changed.") from None
            except BrokerIntegrationError:
                raise CommandError("Kite login failed. Check the instrument app credentials and use a fresh request_token.") from None
            except requests.RequestException:
                raise CommandError("Could not download instruments from Kite. Nothing was changed.") from None
            if response.status_code != 200:
                raise CommandError(f"Kite instrument download failed (HTTP {response.status_code}). Nothing was changed.")
            response.encoding = "utf-8"
            return response.text, access_token
