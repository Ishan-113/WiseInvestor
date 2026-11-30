"""Admin registrations for marketdata models."""
from django.contrib import admin

from apps.marketdata.models import (
    MarketCandle,
    MarketIndex,
    MarketQuote,
    PriceAlert,
    TechnicalIndicator,
    UserWatchlist,
    WatchlistInstrument,
)

admin.site.register(MarketIndex)
admin.site.register(MarketQuote)
admin.site.register(MarketCandle)
admin.site.register(TechnicalIndicator)
admin.site.register(UserWatchlist)
admin.site.register(WatchlistInstrument)
admin.site.register(PriceAlert)
