"""URL routing for `/api/v1/analytics/`."""
from django.urls import path

from apps.analytics.views import AnalyticsOverviewView

app_name = "analytics"

urlpatterns = [
    path("overview/", AnalyticsOverviewView.as_view(), name="analytics-overview"),
]
