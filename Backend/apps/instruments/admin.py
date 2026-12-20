"""Admin registrations for exchanges and instruments."""
from django.contrib import admin

from apps.instruments.models import BrokerInstrument, Exchange, Instrument
from apps.organizations.admin_mixins import TenantAdminMixin


@admin.register(Exchange)
class ExchangeAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ["id", "organization", "exchange_code", "exchange_name", "is_active"]
    list_filter = ["organization", "is_active"]
    search_fields = ["exchange_code", "exchange_name"]


@admin.register(Instrument)
class InstrumentAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = [
        "id",
        "organization",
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
    list_filter = ["organization", "exchange", "instrument_type", "is_active"]
    search_fields = ["trading_symbol", "underlying_symbol"]


@admin.register(BrokerInstrument)
class BrokerInstrumentAdmin(admin.ModelAdmin):
    exclude = ("last_price",)  # Unused historical dump value, not an LTP.
    list_display = [
        "id",
        "broker",
        "instrument",
        "broker_trading_symbol",
        "broker_instrument_token",
        "broker_exchange_token",
        "effective_from",
        "is_active",
    ]
    list_filter = ["broker", "is_active"]
    search_fields = ["broker_trading_symbol", "broker_instrument_token"]
