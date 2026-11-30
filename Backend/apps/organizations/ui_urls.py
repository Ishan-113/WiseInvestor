"""HTML UI routes for SuperAdmin and Organization Admin portals."""
from django.urls import path

from apps.organizations.ui_views import (
    OrganizationDetailUIView,
    OrganizationPortalHomeView,
    PortalLoginView,
    PortalLogoutView,
    SuperAdminDashboardView,
)

app_name = "org_ui"

urlpatterns = [
    path("portal/login/", PortalLoginView.as_view(), name="portal-login"),
    path("portal/logout/", PortalLogoutView.as_view(), name="portal-logout"),
    path("superadmin/", SuperAdminDashboardView.as_view(), name="superadmin-dashboard"),
    path(
        "superadmin/organizations/<int:org_id>/",
        OrganizationDetailUIView.as_view(),
        name="org-detail-ui",
    ),
    path("org-admin/", OrganizationPortalHomeView.as_view(), name="org-portal-home"),
]
