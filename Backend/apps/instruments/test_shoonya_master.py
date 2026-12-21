from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.brokers.models import Broker
from apps.instruments.management.commands.import_shoonya_equity_mappings import parse_equities
from apps.instruments.models import BrokerInstrument, Exchange, Instrument
from apps.organizations.models import Organization


HEADER = "Exchange,Token,LotSize,Symbol,TradingSymbol,Instrument,TickSize,"
ROWS = [
    HEADER,
    "NSE,101,1,ACME,ACME-EQ,EQ,0.05,",
    "NSE,201,1,OTHER,OTHER-EQ,EQ,0.05,",
    "NSE,202,1,OTHER,OTHER-EQ,EQ,0.05,",
    "NSE,203,1,INDEX,INDEX,INDEX,0,",
    "BSE,101,1,ACME,ACME-EQ,EQ,0.05,",
    "NSE,101,1,BAD,BAD-BE,EQ,0.05,",
]


class ShoonyaMasterTests(TestCase):
    def test_only_unambiguous_regular_cash_equities(self):
        self.assertEqual(parse_equities(ROWS), {"ACME": ("101", "ACME-EQ")})

    @override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev")
    def test_import_scoped_and_dry_run(self):
        org = Organization.objects.create(slug="first", name="First", code="FIRST")
        other = Organization.objects.create(slug="second", name="Second", code="SECOND")
        broker = Broker.objects.create(broker_code="SHOONYA", broker_name="Shoonya", organization=org,
                                       is_active=True, supports_orders=False)
        Broker.objects.create(broker_code="SHOONYA", broker_name="Shoonya", organization=other)
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        instrument = Instrument.objects.create(exchange=exchange, trading_symbol="ACME",
                                               instrument_type=Instrument.InstrumentType.EQ)
        with patch("apps.instruments.management.commands.import_shoonya_equity_mappings.download_master",
                   return_value={"ACME": ("101", "ACME-EQ")}), \
             patch("apps.instruments.management.commands.import_shoonya_equity_mappings.timezone.localdate",
                   return_value=date(2026, 12, 21)):
            call_command("import_shoonya_equity_mappings", organization="first", stdout=StringIO())
            self.assertFalse(BrokerInstrument.objects.exists())
            for _ in range(2):
                call_command("import_shoonya_equity_mappings", organization="first", apply=True, stdout=StringIO())
        mapping = BrokerInstrument.objects.get()
        self.assertEqual((mapping.broker, mapping.instrument, mapping.broker_instrument_token,
                          mapping.broker_trading_symbol, mapping.effective_to),
                         (broker, instrument, "101", "ACME-EQ", date(2026, 12, 21)))
        broker.refresh_from_db()
        self.assertFalse(broker.supports_orders)
