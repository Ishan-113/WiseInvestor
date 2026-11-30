"""URL routing for `/api/v1/reports/`."""
from django.urls import path

from apps.reports.views import PerformanceReportView

app_name = "reports"

urlpatterns = [
    path("performance/", PerformanceReportView.as_view(), name="performance-report"),
]
