"""Admin registrations for exchanges and instruments."""
from django.contrib import admin

from apps.instruments.models import BrokerInstrument, Exchange, Instrument


@admin.register(Exchange)
class ExchangeAdmin(admin.ModelAdmin):
    list_display = ["id", "exchange_code", "exchange_name", "is_active"]


@admin.register(Instrument)
class InstrumentAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "exchange",
        "trading_symbol",
        "underlying_symbol",
        "instrument_type",
        "expiry_date",
        "strike_price",
        "lot_size",
        "tick_size",
        "is_active",
    ]
    list_filter = ["exchange", "instrument_type", "is_active"]
    search_fields = ["trading_symbol", "underlying_symbol"]


@admin.register(BrokerInstrument)
class BrokerInstrumentAdmin(admin.ModelAdmin):
    list_display = ["id", "broker", "instrument", "broker_trading_symbol", "effective_from", "is_active"]
    list_filter = ["broker", "is_active"]
    search_fields = ["broker_trading_symbol", "broker_instrument_token"]
