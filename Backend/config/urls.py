"""Root URL configuration for Intuvane API."""
from django.conf import settings
from django.contrib import admin
from django.db import connections
from django.http import JsonResponse
from django.urls import include, path
from django.views.generic import RedirectView
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)


from apps.accounts.views import UserThemePreferenceView
from apps.organizations.researcher_views import PublicPlatformAnalystDirectoryView
from apps.organizations.superadmin_views import RootEntryView


def health_check_view(request):
    """Lightweight liveness/readiness endpoint checking DB connectivity."""
    db_ok = True
    try:
        connections["default"].ensure_connection()
    except Exception:
        db_ok = False

    status_code = 200 if db_ok else 503
    return JsonResponse(
        {
            "status": "healthy" if db_ok else "degraded",
            "database": "up" if db_ok else "down",
            "request_id": getattr(request, "request_id", None),
        },
        status=status_code,
    )


admin.site.site_header = "Intuvane administration"
admin.site.site_title = "Intuvane Admin"
admin.site.index_title = "Platform administration"

urlpatterns = [
    path("", RootEntryView.as_view(), name="api-root"),
    path("preferences/theme/", UserThemePreferenceView.as_view(), name="user-theme-preference"),
    path("analysts/", PublicPlatformAnalystDirectoryView.as_view(), name="analyst-directory"),
    path("superadmin/", include("apps.organizations.superadmin_urls")),
    path("o/<slug:organization_slug>/", include("apps.organizations.org_portal_urls")),
    path("information/", include("apps.information.web_urls")),
    path("django-admin/", admin.site.urls),
    path("admin/", RedirectView.as_view(url="/django-admin/", permanent=False)),
    path("admin", RedirectView.as_view(url="/django-admin/", permanent=False)),
    # OpenAPI 3 Schema & Interactive Docs
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path(
        "api/redoc/",
        SpectacularRedocView.as_view(url_name="schema"),
        name="redoc",
    ),
    # API v1
    path("api/v1/health/", health_check_view, name="health-check"),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/organizations/", include("apps.organizations.urls")),
    path("api/v1/users/", include("apps.users.urls")),
    path("api/v1/brokers/", include("apps.brokers.urls")),
    path("api/v1/instruments/", include("apps.instruments.urls")),
    path("api/v1/market/", include("apps.marketdata.urls")),
    path("api/v1/recommendations/", include("apps.recommendations.urls")),
    path("api/v1/executions/", include("apps.executions.urls")),
    path("api/v1/orders/", include("apps.orders.urls")),
    path("api/v1/portfolio/", include("apps.portfolio.urls")),
    path("api/v1/analytics/", include("apps.analytics.urls")),
    path("api/v1/subscriptions/", include("apps.subscriptions.urls")),
    path("api/v1/payments/", include("apps.payments.urls")),
    path("api/v1/notifications/", include("apps.notifications.urls")),
    path("api/v1/research/", include("apps.research.urls")),
    path("api/v1/reports/", include("apps.reports.urls")),
    path("api/v1/config/", include("apps.configuration.urls")),
    path("api/v1/information/", include("apps.information.api_urls")),
    path("api/v1/admin/", include("apps.recommendations.admin_urls")),
]

if settings.DEBUG:
    urlpatterns += [
        path("api-auth/", include("rest_framework.urls")),
    ]
