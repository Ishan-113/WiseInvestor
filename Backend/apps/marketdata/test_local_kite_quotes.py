from datetime import datetime, timezone as utc
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings

from apps.instruments.models import Exchange, Instrument
from apps.instruments.test_kite_import import DUMP
from apps.marketdata.local_kite_quotes import get_local_kite_quote


@override_settings(DEBUG=True, INSTRUMENT_API_KEY="demo-key", INSTRUMENT_API_SECRET="demo-secret",
                   ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"])
class LocalKiteQuoteTests(TestCase):
    def test_one_login_imports_and_serves_quotes_only_on_loopback_until_expiry(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "session"
            login = Mock(status_code=200)
            login.json.return_value = {"status": "success", "data": {"access_token": "private-demo-token"}}
            instruments = Mock(status_code=200, text=DUMP)
            quote = Mock(status_code=200)
            quote.json.return_value = {"status": "success", "data": {"NSE:KITENEW": {
                "last_price": 120.25, "last_trade_time": "2026-12-19 10:29:59",
            }}}
            now = datetime(2026, 12, 19, 5, tzinfo=utc.utc)
            stdout = StringIO()
            local = RequestFactory().get("/", HTTP_HOST="127.0.0.1:8000", REMOTE_ADDR="127.0.0.1")
            remote = RequestFactory().get("/", HTTP_HOST="127.0.0.1:8000", REMOTE_ADDR="192.0.2.5")
            proxied = RequestFactory().get("/", HTTP_HOST="127.0.0.1:8000", HTTP_X_FORWARDED_FOR="192.0.2.5")
            with override_settings(KITE_LOCAL_QUOTE_SESSION_FILE=path), patch(
                "apps.marketdata.local_kite_quotes.timezone.now", return_value=now
            ), patch("getpass.getpass", return_value="fresh-token"), patch(
                "requests.Session.request", side_effect=[login, instruments, quote],
            ) as http:
                call_command("import_kite_instruments", apply=True, local_quotes=True, stdout=stdout)
                stock = Instrument.objects.select_related("exchange").get(trading_symbol="KITENEW")
                self.assertIsNone(get_local_kite_quote(remote, stock))
                self.assertIsNone(get_local_kite_quote(proxied, stock))
                with override_settings(DEBUG=False):
                    self.assertIsNone(get_local_kite_quote(local, stock))
                self.assertEqual(get_local_kite_quote(local, stock)["last_price"], "120.25")
                with patch("apps.marketdata.local_kite_quotes.timezone.now",
                           return_value=datetime(2026, 12, 20, 0, 30, tzinfo=utc.utc)):
                    self.assertIsNone(get_local_kite_quote(local, stock))
                self.assertEqual(http.call_count, 3)
                self.assertEqual(http.call_args.kwargs["params"], {"i": "NSE:KITENEW"})
                self.assertFalse(http.call_args.kwargs["allow_redirects"])
            self.assertNotIn("private-demo-token", path.read_text())
            self.assertNotIn("private-demo-token", stdout.getvalue())
