"""URL routing for `/api/v1/instruments/`."""
from django.urls import path

from apps.instruments.views import (
    ExchangeListView,
    InstrumentDetailView,
    InstrumentListView,
)

app_name = "instruments"

urlpatterns = [
    path("exchanges/", ExchangeListView.as_view(), name="exchange-list"),
    path("", InstrumentListView.as_view(), name="instrument-list"),
    path("<int:instrument_id>/", InstrumentDetailView.as_view(), name="instrument-detail"),
]
