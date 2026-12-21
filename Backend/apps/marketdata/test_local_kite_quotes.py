from datetime import datetime, timezone as utc
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings

from apps.instruments.models import Exchange, Instrument
from apps.instruments.test_kite_import import DUMP
from apps.marketdata import local_kite_quotes as quotes


@override_settings(DEBUG=True, INSTRUMENT_API_KEY="demo-key", INSTRUMENT_API_SECRET="demo-secret",
                   ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"])
class LocalKiteQuoteTests(TestCase):
    def test_rejected_token_requires_reconnect_and_retry_uses_new_login(self):
        from apps.accounts.models import User
        from apps.brokers.models import Broker, UserBrokerAccount
        from apps.marketdata.views import MarketIndicesView
        from integrations.brokers.exceptions import BrokerSessionExpiredError
        from rest_framework.test import APIRequestFactory, force_authenticate

        user = User.objects.create_user(email="quotes@example.test", is_verified=True)
        broker = Broker.objects.get(broker_code="ZERODHA", organization=None)
        broker.supports_quotes = True
        broker.save()
        account = UserBrokerAccount.objects.create(user=user, broker=broker, is_connected=True,
            status="CONNECTED", access_token_encrypted="fixture")
        request = APIRequestFactory().get("/api/v1/market/indices/")
        force_authenticate(request, user=user)
        view = MarketIndicesView.as_view()
        with patch("apps.marketdata.views.BrokerAdapterFactory.get_adapter_for_account") as factory:
            adapter = factory.return_value
            adapter.get_quotes.side_effect = BrokerSessionExpiredError(message="expired", code="BROKER_RECONNECT_REQUIRED")
            self.assertEqual(view(request).status_code, 403)
            account.refresh_from_db()
            self.assertEqual(account.status, "RECONNECT_REQUIRED")
            account.status = "CONNECTED"
            account.access_token_encrypted = "new-fixture"
            account.save()
            adapter.get_quotes.side_effect = None
            adapter.get_quotes.return_value = {"NSE:NIFTY 50": Mock(last_price=100, close_price=90, provider="ZERODHA")}
            self.assertEqual(view(request).data["data"][0]["last_value"], "100")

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
                self.assertIsNone(quotes.get_local_kite_quote(remote, stock))
                self.assertIsNone(quotes.get_local_kite_quote(proxied, stock))
                with override_settings(DEBUG=False):
                    self.assertIsNone(quotes.get_local_kite_quote(local, stock))
                self.assertEqual(quotes.get_local_kite_quote(local, stock)["last_price"], "120.25")
                with patch("apps.marketdata.local_kite_quotes.timezone.now",
                           return_value=datetime(2026, 12, 20, 0, 30, tzinfo=utc.utc)):
                    self.assertIsNone(quotes.get_local_kite_quote(local, stock))
                self.assertEqual(http.call_count, 3)
                self.assertEqual(http.call_args.kwargs["params"], {"i": ["NSE:KITENEW"]})
                self.assertFalse(http.call_args.kwargs["allow_redirects"])
            self.assertNotIn("private-demo-token", path.read_text())
            self.assertNotIn("private-demo-token", stdout.getvalue())


    def test_market_quotes_use_exact_contract_keys_and_keep_each_trade_timestamp(self):
        from types import SimpleNamespace

        def instrument(pk, exchange, symbol, kind):
            return SimpleNamespace(
                pk=pk, exchange=SimpleNamespace(exchange_code=exchange),
                trading_symbol=symbol, instrument_type=kind,
            )

        instruments = [
            instrument(1, "NFO", "RELIANCE26DECFUT", "FUT"),
            instrument(2, "NFO", "NIFTY26DEC25000CE", "CE"),
            instrument(3, "NFO", "NIFTY26DEC25000PE", "PE"),
            instrument(4, "NSE", "RELIANCE", "EQ"),
        ]
        session_path = Path("enabled-only-in-test")
        local = RequestFactory().get("/", HTTP_HOST="127.0.0.1:8000")
        quote = Mock(status_code=200)
        quote.json.return_value = {"status": "success", "data": {
            "NFO:RELIANCE26DECFUT": {
                "last_price": "2504.00", "last_trade_time": "2026-12-19 10:29:59",
            },
            "NFO:NIFTY26DEC25000CE": {
                "last_price": "200.50", "last_trade_time": "2026-12-19 10:20:00",
            },
            "NSE:RELIANCE": {"last_price": "0", "last_trade_time": None},
        }}
        with override_settings(KITE_LOCAL_QUOTE_SESSION_FILE=session_path), patch.object(
            quotes, "read_local_kite_session", return_value=("key", "token"), create=True,
        ), patch.object(
            quotes.timezone, "now", return_value=datetime(2026, 12, 19, 5, tzinfo=utc.utc),
        ), patch("requests.Session.request", return_value=quote) as http:
            result = quotes.get_local_kite_quotes(local, instruments)
            proxied = RequestFactory().get(
                "/", HTTP_HOST="127.0.0.1:8000", HTTP_X_FORWARDED_FOR="192.0.2.5",
            )
            self.assertEqual(quotes.get_local_kite_quotes(proxied, instruments), {})

        http.assert_called_once()
        self.assertEqual(http.call_args.kwargs["params"], {"i": [
            "NFO:RELIANCE26DECFUT", "NFO:NIFTY26DEC25000CE",
            "NFO:NIFTY26DEC25000PE", "NSE:RELIANCE",
        ]})
        self.assertEqual(set(result), {1, 2})
        self.assertEqual(result[1]["last_price"], "2504.00")
        self.assertFalse(result[1]["stale"])
        self.assertEqual(result[2]["timestamp"], "2026-12-19T10:20:00+05:30")
        self.assertTrue(result[2]["stale"])

    @override_settings(
        KITE_LOCAL_QUOTE_SESSION_FILE=Path("enabled-only-in-test"),
        CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    )
    def test_repeated_selection_reuses_quote_but_refreshes_after_ten_seconds(self):
        from datetime import timedelta
        from types import SimpleNamespace

        local = RequestFactory().get("/", HTTP_HOST="127.0.0.1:8000")
        stock = SimpleNamespace(pk=51, exchange=SimpleNamespace(exchange_code="NSE"),
                                trading_symbol="CACHEEQ", instrument_type="EQ")
        second_stock = SimpleNamespace(pk=52, exchange=SimpleNamespace(exchange_code="NSE"),
                                       trading_symbol="OTHER", instrument_type="EQ")
        quote = Mock(status_code=200)
        quote.json.return_value = {"data": {"NSE:CACHEEQ": {
            "last_price": "142.50", "last_trade_time": "2026-12-19 10:28:04",
        }, "NSE:OTHER": {"last_price": "99.00", "last_trade_time": "2026-12-19 10:30:00"}}}
        now = datetime(2026, 12, 19, 5, tzinfo=utc.utc)
        with patch.object(quotes, "read_local_kite_session", return_value=("cache-key", "cache-token")) as auth, patch.object(
            quotes.timezone, "now", return_value=now,
        ) as clock, patch(
            "django.core.cache.backends.locmem.time.time", return_value=1000,
        ) as cache_clock, patch("requests.Session.request", return_value=quote) as http:
            first = quotes.get_local_kite_quote(local, stock)
            self.assertFalse(first["stale"])
            cache_clock.return_value = 1006
            clock.return_value = now + timedelta(seconds=6)
            batch = quotes.get_local_kite_quotes(local, [stock, second_stock])
            self.assertEqual(batch[51]["timestamp"], first["timestamp"])
            self.assertTrue(batch[51]["stale"])
            self.assertEqual(batch[52]["last_price"], "99.00")
            self.assertEqual(http.call_args.kwargs["params"], {"i": ["NSE:OTHER"]})
            self.assertEqual(http.call_count, 2)
            cache_clock.return_value = 1011
            quotes.get_local_kite_quote(local, stock)
            self.assertEqual(http.call_args.kwargs["params"], {"i": ["NSE:CACHEEQ"]})
            self.assertEqual(http.call_count, 3)
            auth.return_value = None
            self.assertIsNone(quotes.get_local_kite_quote(local, stock))
            self.assertEqual(http.call_count, 3)
