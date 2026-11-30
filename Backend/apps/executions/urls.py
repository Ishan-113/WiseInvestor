"""URL routing for `/api/v1/executions/`."""
from django.urls import path

from apps.executions.views import (
    TradeExecutionDetailView,
    TradeExecutionListView,
    TradeExecutionReconcileView,
)

app_name = "executions"

urlpatterns = [
    path("", TradeExecutionListView.as_view(), name="execution-list"),
    path("<int:execution_id>/", TradeExecutionDetailView.as_view(), name="execution-detail"),
    path(
        "<int:execution_id>/reconcile/",
        TradeExecutionReconcileView.as_view(),
        name="execution-reconcile",
    ),
]
