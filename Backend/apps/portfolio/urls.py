"""URL routing for `/api/v1/portfolio/`."""
from django.urls import path

from apps.portfolio.views import (
    PortfolioHoldingsView,
    PortfolioPnLView,
    PortfolioPositionsView,
    PortfolioSummaryView,
    PortfolioSyncView,
)

app_name = "portfolio"

urlpatterns = [
    path("", PortfolioSummaryView.as_view(), name="portfolio-summary"),
    path("positions/", PortfolioPositionsView.as_view(), name="portfolio-positions"),
    path("holdings/", PortfolioHoldingsView.as_view(), name="portfolio-holdings"),
    path("pnl/", PortfolioPnLView.as_view(), name="portfolio-pnl"),
    path("sync/", PortfolioSyncView.as_view(), name="portfolio-sync"),
]
