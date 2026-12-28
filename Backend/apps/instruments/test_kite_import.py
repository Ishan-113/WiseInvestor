from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization

HEADER = "instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,instrument_type,segment,exchange\n"
DUMP = HEADER + (
    "101,11,KITEUPDATE,Updated Name,123,,0,0.05,1,EQ,NSE,NSE\n"
    "102,12,KITENEW,New Name,11,,0,0.01,1,EQ,NSE,NSE\n"
    "103,13,KITEPRIVATE,Must Not Change,4,,0,0.05,1,EQ,NSE,NSE\n"
    "104,14,KITEOPTION,Option,3,2026-12-31,30,0.05,25,CE,NFO-OPT,NFO\n"
)


@override_settings(INSTRUMENT_API_KEY="test-key", INSTRUMENT_API_SECRET="test-secret")
class KiteInstrumentImportTests(TestCase):
    def setUp(self):
        self.exchange, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "National Stock Exchange"}
        )
        self.existing = self.make_instrument("KITEUPDATE", isin="ORIGINAL-ISIN")
        self.absent = self.make_instrument("KITEABSENT")
        organization = Organization.objects.create(name="Private", slug="kite-private", code="KITEPRIVATE")
        self.private = self.make_instrument("KITEPRIVATE", organization=organization)

    def make_instrument(self, symbol, **kwargs):
        return Instrument.objects.create(
            exchange=self.exchange, trading_symbol=symbol, underlying_symbol=symbol,
            company_name="Original name", **kwargs,
        )

    def sync(self, body, *, apply=False):
        output = StringIO()
        login = Mock(status_code=200)
        login.json.return_value = {"status": "success", "data": {"access_token": "test-access"}}
        response = Mock(status_code=200, text=body)
        with patch("getpass.getpass", return_value="test-request"), patch(
            "requests.Session.request", side_effect=[login, response]
        ) as http:
            call_command("import_kite_instruments", apply=apply, stdout=output)
        first, second = http.call_args_list
        self.assertEqual(first.kwargs["url"], "https://api.kite.trade/session/token")
        self.assertEqual(second.args[:2], ("GET", "https://api.kite.trade/instruments/NSE"))
        self.assertEqual(second.kwargs["headers"]["Authorization"], "token test-key:test-access")
        self.assertFalse(second.kwargs["allow_redirects"])
        self.assertNotIn("test-key", output.getvalue())
        self.assertNotIn("test-secret", output.getvalue())
        self.assertNotIn("test-access", output.getvalue())
        return output.getvalue()

    def test_apply_updates_master_in_place_and_preserves_other_rows(self):
        output = self.sync(DUMP, apply=True)
        self.assertIn("created=1", output)
        self.assertIn("updated=1", output)
        self.existing.refresh_from_db()
        self.assertEqual(self.existing.company_name, "Updated Name")
        self.assertEqual(self.existing.isin, "ORIGINAL-ISIN")
        self.private.refresh_from_db()
        self.assertEqual(self.private.company_name, "Original name")
        self.absent.refresh_from_db()
        self.assertTrue(self.absent.is_active)
        self.assertFalse(Instrument.objects.filter(trading_symbol="KITEOPTION").exists())
        new = Instrument.objects.get(trading_symbol="KITENEW")
        self.assertIsNone(new.organization_id)
        self.assertIn("unchanged=2", self.sync(DUMP, apply=True))
        self.assertEqual(Instrument.objects.get(trading_symbol="KITENEW").pk, new.pk)

    def test_approved_csv_can_be_applied_without_kite_login(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "equities.csv"
            path.write_text(DUMP, encoding="utf-8")
            with override_settings(INSTRUMENT_API_KEY="", INSTRUMENT_API_SECRET=""), patch(
                "requests.Session.request", side_effect=AssertionError("must not call Kite")
            ), patch("getpass.getpass", side_effect=AssertionError("must not prompt")):
                result = StringIO()
                call_command("import_kite_instruments", csv_path=str(path), apply=True, stdout=result)
            self.assertIn("created=1", result.getvalue())
            self.assertTrue(Instrument.objects.filter(trading_symbol="KITENEW").exists())

    def test_dry_run_never_changes_master(self):
        self.assertIn("created=1", self.sync(DUMP))
        self.existing.refresh_from_db()
        self.assertEqual(self.existing.company_name, "Original name")
        self.assertFalse(Instrument.objects.filter(trading_symbol="KITENEW").exists())

    def test_malformed_later_row_prevents_any_writes(self):
        invalid = DUMP + "105,15,KITEBAD,Invalid,0,,0,0,1,EQ,NSE,NSE\n"
        with self.assertRaises(CommandError):
            self.sync(invalid, apply=True)
        self.existing.refresh_from_db()
        self.assertEqual(self.existing.company_name, "Original name")
        self.assertFalse(Instrument.objects.filter(trading_symbol="KITENEW").exists())
