"""User-facing URL routing for `/api/v1/recommendations/`."""
from django.urls import path

from apps.recommendations.views import (
    RecommendationDetailView,
    RecommendationExecuteView,
    RecommendationListView,
)

app_name = "recommendations"

from .v55.api import PaperFeed

urlpatterns = [
    path("paper/", PaperFeed.as_view(), name="paper"),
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
