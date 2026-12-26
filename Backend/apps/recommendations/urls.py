"""User-facing URL routing for `/api/v1/recommendations/`."""
from django.urls import path

from apps.recommendations.views import (
    RecommendationDetailView,
    RecommendationExecuteView,
    RecommendationListView,
)

app_name = "recommendations"

from .v55.api import PaperFeed
from .v55.ledger import V55Ledger
from .v55.operations import V55Operations
from .performance.api import StrategyPerformance
from .hybrid_v55.history_api import HybridHistory

from .options_radar.api import AssignedStrategySignals

from .preferences import StrategyPreferences

urlpatterns = [
    path("strategy-preferences/", StrategyPreferences.as_view(), name="strategy-preferences"),
    path("strategy-signals/", AssignedStrategySignals.as_view(), name="strategy-signals"),
    path("paper/", PaperFeed.as_view(), name="paper"),
    path("v55-operations/", V55Operations.as_view(), name="v55-operations"),
    path("v55-ledger/", V55Ledger.as_view(), name="v55-ledger"),
    path("hybrid-history/", HybridHistory.as_view(), name="hybrid-history"),
    path("strategy-performance/", StrategyPerformance.as_view(), name="strategy-performance"),
    path("", RecommendationListView.as_view(), name="recommendation-list"),
    path(
        "<int:rec_id>/",
        RecommendationDetailView.as_view(),
        name="recommendation-detail",
    ),
    path(
        "<int:rec_id>/execute/",
        RecommendationExecuteView.as_view(),
        name="recommendation-execute",
    ),
]
