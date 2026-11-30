"""URL routing for `/api/v1/research/`."""
from django.urls import path

from apps.research.views import ResearchArticleDetailView, ResearchArticleListView

app_name = "research"

urlpatterns = [
    path("", ResearchArticleListView.as_view(), name="research-list"),
    path("<int:article_id>/", ResearchArticleDetailView.as_view(), name="research-detail"),
]
