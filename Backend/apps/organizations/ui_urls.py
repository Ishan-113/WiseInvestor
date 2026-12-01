"""Routes serving the Flutter Web Glassmorphism Admin UI and its compiled assets."""
from django.urls import path, re_path

from apps.organizations.ui_views import FlutterAdminAppView, FlutterWebAssetView

app_name = "org_ui"

urlpatterns = [
    path("portal/login/", FlutterAdminAppView.as_view(), name="portal-login"),
    path("portal/logout/", FlutterAdminAppView.as_view(), name="portal-logout"),
    path("superadmin/", FlutterAdminAppView.as_view(), name="superadmin-dashboard"),
    path(
        "superadmin/organizations/<int:org_id>/",
        FlutterAdminAppView.as_view(),
        name="org-detail-ui",
    ),
    path("org-admin/", FlutterAdminAppView.as_view(), name="org-portal-home"),
    re_path(
        r"^(?P<asset_path>(?:flutter\.js|flutter_bootstrap\.js|flutter_service_worker\.js|main\.dart\.js|main\.dart\.mjs|manifest\.json|version\.json|favicon\.png|(?:assets|canvaskit|icons)/.+))$",
        FlutterWebAssetView.as_view(),
        name="flutter-web-asset",
    ),
]
