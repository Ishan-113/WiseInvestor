"""Management command to seed common global NSE/NFO instruments idempotently."""
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand

from apps.instruments.models import Exchange, Instrument


DEFAULT_INSTRUMENTS = (
    {
        "exchange_code": "NSE",
        "exchange_name": "National Stock Exchange of India",
        "instrument_token": "NSE-RELIANCE",
        "trading_symbol": "RELIANCE",
        "underlying_symbol": "RELIANCE",
        "instrument_type": Instrument.InstrumentType.EQ,
        "segment": "EQUITY",
        "lot_size": 1,
        "tick_size": Decimal("0.0500"),
    },
    {
        "exchange_code": "NSE",
        "exchange_name": "National Stock Exchange of India",
        "instrument_token": "NSE-TCS",
        "trading_symbol": "TCS",
        "underlying_symbol": "TCS",
        "instrument_type": Instrument.InstrumentType.EQ,
        "segment": "EQUITY",
        "lot_size": 1,
        "tick_size": Decimal("0.0500"),
    },
    {
        "exchange_code": "NSE",
        "exchange_name": "National Stock Exchange of India",
        "instrument_token": "NSE-INFY",
        "trading_symbol": "INFY",
        "underlying_symbol": "INFY",
        "instrument_type": Instrument.InstrumentType.EQ,
        "segment": "EQUITY",
        "lot_size": 1,
        "tick_size": Decimal("0.0500"),
    },
    {
        "exchange_code": "NSE",
        "exchange_name": "National Stock Exchange of India",
        "instrument_token": "NSE-HDFCBANK",
        "trading_symbol": "HDFCBANK",
        "underlying_symbol": "HDFCBANK",
        "instrument_type": Instrument.InstrumentType.EQ,
        "segment": "EQUITY",
        "lot_size": 1,
        "tick_size": Decimal("0.0500"),
    },
    {
        "exchange_code": "NSE",
        "exchange_name": "National Stock Exchange of India",
        "instrument_token": "NSE-ICICIBANK",
        "trading_symbol": "ICICIBANK",
        "underlying_symbol": "ICICIBANK",
        "instrument_type": Instrument.InstrumentType.EQ,
        "segment": "EQUITY",
        "lot_size": 1,
        "tick_size": Decimal("0.0500"),
    },
    {
        "exchange_code": "NSE",
        "exchange_name": "National Stock Exchange of India",
        "instrument_token": "NSE-SBIN",
        "trading_symbol": "SBIN",
        "underlying_symbol": "SBIN",
        "instrument_type": Instrument.InstrumentType.EQ,
        "segment": "EQUITY",
        "lot_size": 1,
        "tick_size": Decimal("0.0500"),
    },
    {
        "exchange_code": "NFO",
        "exchange_name": "NSE Futures & Options",
        "instrument_token": "NFO-NIFTY-FUT",
        "trading_symbol": "NIFTY26DECFUT",
        "underlying_symbol": "NIFTY",
        "instrument_type": Instrument.InstrumentType.FUT,
        "segment": "FNO",
        "expiry_date": date(2026, 12, 31),
        "lot_size": 25,
        "tick_size": Decimal("0.0500"),
    },
    {
        "exchange_code": "NFO",
        "exchange_name": "NSE Futures & Options",
        "instrument_token": "NFO-NIFTY-25000CE",
        "trading_symbol": "NIFTY26DEC25000CE",
        "underlying_symbol": "NIFTY",
        "instrument_type": Instrument.InstrumentType.CE,
        "segment": "FNO",
        "expiry_date": date(2026, 12, 31),
        "strike_price": Decimal("25000.0000"),
        "option_type": Instrument.OptionType.CE,
        "lot_size": 25,
        "tick_size": Decimal("0.0500"),
    },
    {
        "exchange_code": "NFO",
        "exchange_name": "NSE Futures & Options",
        "instrument_token": "NFO-NIFTY-25000PE",
        "trading_symbol": "NIFTY26DEC25000PE",
        "underlying_symbol": "NIFTY",
        "instrument_type": Instrument.InstrumentType.PE,
        "segment": "FNO",
        "expiry_date": date(2026, 12, 31),
        "strike_price": Decimal("25000.0000"),
        "option_type": Instrument.OptionType.PE,
        "lot_size": 25,
        "tick_size": Decimal("0.0500"),
    },
)


class Command(BaseCommand):
    help = "Idempotently seed standard global NSE/NFO instruments for strategy authoring."

    def handle(self, *args, **options):
        created_count = 0
        for spec in DEFAULT_INSTRUMENTS:
            data = dict(spec)
            exchange_code = data.pop("exchange_code")
            exchange_name = data.pop("exchange_name")
            exchange, _ = Exchange.objects.get_or_create(
                exchange_code=exchange_code,
                defaults={"exchange_name": exchange_name, "is_active": True},
            )
            _, created = Instrument.objects.get_or_create(
                exchange=exchange,
                trading_symbol=data["trading_symbol"],
                defaults={**data, "organization": None, "is_active": True},
            )
            if created:
                created_count += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {created_count} new default global instruments "
                f"(total instruments: {Instrument.objects.count()})."
            )
        )
