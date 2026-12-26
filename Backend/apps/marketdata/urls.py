"""URL routing for `/api/v1/market/`."""
from django.urls import path

from apps.marketdata.views import (
    MarketCandlesView,
    MarketIndicesView,
    MarketQuotesView,
    PriceAlertListCreateView,
    WatchlistInstrumentView,
    WatchlistListCreateView,
)

app_name = "marketdata"

urlpatterns = [
    path("indices/", MarketIndicesView.as_view(), name="indices"),
    path("quotes/", MarketQuotesView.as_view(), name="quotes"),
    path("candles/", MarketCandlesView.as_view(), name="candles"),
    path("watchlists/", WatchlistListCreateView.as_view(), name="watchlist-list"),
    path(
        "watchlists/<int:watchlist_id>/instruments/",
        WatchlistInstrumentView.as_view(http_method_names=["post", "options"]),
        name="watchlist-add-instrument",
    ),
    path(
        "watchlists/<int:watchlist_id>/instruments/<int:instrument_id>/",
        WatchlistInstrumentView.as_view(http_method_names=["delete", "options"]),
        name="watchlist-remove-instrument",
    ),
    path("alerts/", PriceAlertListCreateView.as_view(), name="price-alert-list"),
]
