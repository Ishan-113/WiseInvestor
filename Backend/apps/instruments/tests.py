import sqlite3
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.brokers.models import Broker
from apps.instruments.models import BrokerInstrument, Exchange, Instrument, ZerodhaInstrumentSync
from apps.instruments.zerodha_sync import (
    complete_zerodha_instrument_authorization,
    parse_zerodha_instrument_dump,
    start_zerodha_instrument_authorization,
    sync_zerodha_derivatives,
    sync_zerodha_instruments,
)
from common.exceptions import BrokerIntegrationError

KITE_CSV = """instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,instrument_type,segment,exchange
408065,1594,RELIANCE,RELIANCE INDUSTRIES,101,,0,0.05,1,EQ,NSE,NSE
123456,123,NIFTY26DEC25000CE,,0,2026-12-31,25000,0.05,65,CE,NFO-OPT,NFO
"""


@override_settings(
    ZERODHA_API_KEY="test_app_key",
    ZERODHA_API_SECRET="test_app_secret",
    ZERODHA_REDIRECT_URL="https://testserver/api/v1/brokers/callback/relay/",
)
class ZerodhaInstrumentSyncTests(TestCase):
    def setUp(self):
        self.superadmin = User.objects.create_user(
            email="superadmin@wiseinvestor.test",
            password="StrongPass!123",
            is_verified=True,
            is_active=True,
            is_staff=True,
            is_superuser=True,
        )

    def _authorized_sync_state(self):
        state = ZerodhaInstrumentSync.objects.create(
            pk=1,
            token_expires_at=timezone.now() + timedelta(hours=4),
        )
        state.set_access_token("encrypted-test-token")
        state.save(update_fields=["access_token_encrypted"])
        return state

    def test_parser_maps_kite_rows_to_canonical_and_broker_fields(self):
        records = parse_zerodha_instrument_dump(KITE_CSV)

        self.assertEqual(len(records), 2)
        equity, option = records
        self.assertEqual(equity["trading_symbol"], "RELIANCE")
        self.assertEqual(equity["company_name"], "RELIANCE INDUSTRIES")
        self.assertEqual(equity["broker_instrument_token"], "408065")
        self.assertEqual(option["underlying_symbol"], "NIFTY")
        self.assertEqual(option["instrument_type"], Instrument.InstrumentType.CE)
        self.assertEqual(option["option_type"], Instrument.OptionType.CE)
        self.assertEqual(option["expiry_date"], date(2026, 12, 31))

    def test_sync_ignores_price_in_master_and_skips_mapping_writes(self):
        self._authorized_sync_state()
        updated_csv = KITE_CSV.replace(",101,,", ",102,,")

        with patch("apps.instruments.zerodha_sync._client") as client_factory:
            client_factory.return_value.get_instruments.side_effect = [
                KITE_CSV,
                updated_csv,
            ]
            self.assertEqual(sync_zerodha_instruments(), 2)
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(sync_zerodha_instruments(), 2)

        self.assertFalse(
            any(
                query["sql"].upper().startswith('UPDATE "BROKER_INSTRUMENTS"')
                for query in queries.captured_queries
            )
        )
        self.assertEqual(Instrument.objects.count(), 2)
        self.assertEqual(BrokerInstrument.objects.filter(is_active=True).count(), 2)
        reliance = Instrument.objects.get(
            exchange__exchange_code=Exchange.ExchangeCode.NSE,
            trading_symbol="RELIANCE",
        )
        mapping = BrokerInstrument.objects.get(instrument=reliance, is_active=True)
        self.assertEqual(mapping.broker_instrument_token, "408065")
        self.assertIsNone(mapping.last_price)
        self.assertEqual(
            ZerodhaInstrumentSync.objects.get(pk=1).last_sync_status,
            ZerodhaInstrumentSync.SyncStatus.SUCCESS,
        )

    def test_changed_token_keeps_effective_mapping_history(self):
        self._authorized_sync_state()
        first_date = date(2026, 12, 17)
        second_date = date(2026, 12, 18)
        changed_csv = KITE_CSV.replace("408065,1594", "408066,1595")

        with (
            patch("apps.instruments.zerodha_sync.timezone.localdate", side_effect=[first_date, second_date]),
            patch("apps.instruments.zerodha_sync._client") as client_factory,
        ):
            client_factory.return_value.get_instruments.side_effect = [
                KITE_CSV,
                changed_csv,
            ]
            sync_zerodha_instruments()
            sync_zerodha_instruments()

        reliance = Instrument.objects.get(trading_symbol="RELIANCE")
        mappings = BrokerInstrument.objects.filter(instrument=reliance).order_by(
            "effective_from"
        )
        self.assertEqual(mappings.count(), 2)
        self.assertEqual(mappings[0].broker_instrument_token, "408065")
        self.assertFalse(mappings[0].is_active)
        self.assertEqual(mappings[0].effective_to, first_date)
        self.assertEqual(mappings[1].broker_instrument_token, "408066")
        self.assertTrue(mappings[1].is_active)
        self.assertEqual(mappings[1].effective_from, second_date)

    def test_nfo_only_sync_adds_futures_and_both_options_without_retiring_equity(self):
        self._authorized_sync_state()
        with patch("apps.instruments.zerodha_sync._client") as client_factory:
            client_factory.return_value.get_instruments.return_value = KITE_CSV
            sync_zerodha_instruments()

        nfo = "\n".join(line for line in KITE_CSV.splitlines() if ",RELIANCE," not in line)
        nfo += (
            "\n111,111,NIFTY26DECFUT,,0,2026-12-31,0,0.05,65,FUT,NFO-FUT,NFO"
            "\n222,222,RELIANCE26DECFUT,,0,2026-12-31,0,0.05,500,FUT,NFO-FUT,NFO"
            "\n333,333,NIFTY26DEC25000PE,,0,2026-12-31,25000,0.05,65,PE,NFO-OPT,NFO"
        )
        nfo += "".join(
            f"\n{500000 + strike},{strike},NIFTY26DEC{strike}CE,,0,2026-12-31,"
            f"{strike},0.05,65,CE,NFO-OPT,NFO"
            for strike in range(20000, 21000)
        )
        if connection.vendor == "sqlite":
            limit = connection.connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 999)
            self.addCleanup(connection.connection.setlimit, sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, limit)
        self.assertEqual(sync_zerodha_derivatives(nfo), 1004)
        self.assertEqual(
            Instrument.objects.filter(instrument_type="FUT", is_active=True).count(), 2
        )
        self.assertEqual(
            Instrument.objects.filter(instrument_type__in=["CE", "PE"], is_active=True).count(), 1002
        )
        self.assertTrue(
            BrokerInstrument.objects.filter(
                instrument__trading_symbol="RELIANCE", instrument__is_active=True, is_active=True
            ).exists()
        )
        with self.assertRaises(BrokerIntegrationError):
            sync_zerodha_derivatives(KITE_CSV)

    def test_invalid_dump_does_not_replace_existing_master(self):
        self._authorized_sync_state()
        invalid_csv = KITE_CSV.replace("CE,NFO-OPT,NFO", "CE,NFO-OPT,UNKNOWN")

        with patch("apps.instruments.zerodha_sync._client") as client_factory:
            client_factory.return_value.get_instruments.return_value = KITE_CSV
            sync_zerodha_instruments()
            client_factory.return_value.get_instruments.return_value = invalid_csv
            with self.assertRaises(BrokerIntegrationError):
                sync_zerodha_instruments()

        self.assertEqual(Instrument.objects.count(), 2)
        self.assertEqual(BrokerInstrument.objects.filter(is_active=True).count(), 2)
        state = ZerodhaInstrumentSync.objects.get(pk=1)
        self.assertEqual(state.last_sync_status, ZerodhaInstrumentSync.SyncStatus.FAILED)
        self.assertIn("unsupported exchange", state.last_sync_error)

    def test_superadmin_login_callback_saves_only_encrypted_app_token(self):
        client = Client()
        client.force_login(self.superadmin)

        response = client.post(reverse("superadmin:instrument_zerodha_connect"))
        self.assertEqual(response.status_code, 302)
        login_location = urlsplit(response["Location"])
        self.assertEqual(login_location.netloc, "kite.zerodha.com")
        self.assertIn("test_app_key", response["Location"])
        self.assertNotIn("test_app_secret", response["Location"])
        redirect_params = parse_qs(login_location.query)["redirect_params"][0]
        state = parse_qs(redirect_params)["state"][0]

        with patch(
            "integrations.brokers.zerodha_client.ZerodhaKiteClient.exchange_request_token",
            return_value={
                "access_token": "private_access_token",
                "user_id": "AB1234",
            },
        ) as exchange_token:
            callback = client.get(
                reverse("brokers:broker-callback-relay"),
                {"state": state, "request_token": "short_lived_request_token"},
            )
            replay = client.get(
                reverse("brokers:broker-callback-relay"),
                {"state": state, "request_token": "short_lived_request_token"},
            )

        self.assertEqual(callback.status_code, 200)
        self.assertEqual(replay.status_code, 400)
        exchange_token.assert_called_once()
        self.assertNotContains(callback, "private_access_token")
        self.assertNotContains(callback, "short_lived_request_token")
        sync_state = ZerodhaInstrumentSync.objects.get(pk=1)
        self.assertNotEqual(sync_state.access_token_encrypted, "private_access_token")
        self.assertEqual(sync_state.get_access_token(), "private_access_token")
        self.assertEqual(sync_state.zerodha_user_id, "AB1234")

    def test_superadmin_master_hides_synced_kite_dump_price(self):
        exchange, _ = Exchange.objects.get_or_create(
            exchange_code="NSE",
            defaults={"exchange_name": "National Stock Exchange"},
        )
        instrument = Instrument.objects.create(
            exchange=exchange,
            trading_symbol="WI_TEST_KITE",
            underlying_symbol="WI_TEST_KITE",
        )
        broker, _ = Broker.objects.get_or_create(
            organization=None,
            broker_code="ZERODHA",
            defaults={
                "broker_name": "Zerodha Kite Connect",
                "connection_mode": Broker.ConnectionMode.OAUTH,
            },
        )
        BrokerInstrument.objects.create(
            broker=broker,
            instrument=instrument,
            broker_instrument_token="408065",
            broker_trading_symbol="RELIANCE",
            last_price="102.0000",
            effective_from=date.today(),
        )
        client = Client()
        client.force_login(self.superadmin)

        response = client.get(reverse("superadmin:instrument_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "WI_TEST_KITE")
        self.assertNotContains(response, "Kite Dump Price")
        self.assertNotContains(response, "LTP")
        self.assertNotContains(response, "102.0000")
