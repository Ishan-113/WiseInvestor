"""Admin URL routing mounted under `/api/v1/admin/`."""
from django.urls import path

from apps.audit.views import AdminAuditLogListView
from apps.brokers.views import AdminBrokerListCreateView
from apps.configuration.views import AdminSystemSettingsView
from apps.instruments.views import AdminInstrumentCreateView
from apps.organizations.views import (
    AdminOrganizationDetailView,
    AdminOrganizationListCreateView,
    AdminOrganizationMemberDetailView,
    AdminOrganizationMemberListCreateView,
)
from apps.recommendations.views import (
    AdminHistoricalBulkImportView,
    AdminRecommendationDetailView,
    AdminRecommendationHistoryView,
    AdminRecommendationListCreateView,
    AdminRecommendationOutcomeView,
    AdminRecommendationTransitionView,
)
from apps.research.views import AdminResearchArticleCreateView
from apps.users.views import AdminUserListView, AdminUserToggleActiveView

app_name = "admin_api"

urlpatterns = [
    path(
        "organizations/",
        AdminOrganizationListCreateView.as_view(),
        name="admin-organizations-list",
    ),
    path(
        "organizations/<int:org_id>/",
        AdminOrganizationDetailView.as_view(),
        name="admin-organizations-detail",
    ),
    path(
        "organizations/<int:org_id>/members/",
        AdminOrganizationMemberListCreateView.as_view(),
        name="admin-organizations-members",
    ),
    path(
        "organizations/<int:org_id>/members/<int:user_id>/",
        AdminOrganizationMemberDetailView.as_view(),
        name="admin-organizations-member-detail",
    ),
    path("users/", AdminUserListView.as_view(), name="admin-users-list"),
    path(
        "users/<int:user_id>/toggle-active/",
        AdminUserToggleActiveView.as_view(),
        name="admin-users-toggle-active",
    ),
    path("brokers/", AdminBrokerListCreateView.as_view(), name="admin-brokers-list"),
    path("instruments/", AdminInstrumentCreateView.as_view(), name="admin-instruments-create"),
    path(
        "recommendations/",
        AdminRecommendationListCreateView.as_view(),
        name="admin-recommendations-list",
    ),
    path(
        "recommendations/historical/import/",
        AdminHistoricalBulkImportView.as_view(),
        name="admin-recommendations-import",
    ),
    path(
        "recommendations/<int:rec_id>/",
        AdminRecommendationDetailView.as_view(),
        name="admin-recommendations-detail",
    ),
    path(
        "recommendations/<int:rec_id>/transition/",
        AdminRecommendationTransitionView.as_view(),
        name="admin-recommendations-transition",
    ),
    path(
        "recommendations/<int:rec_id>/history/",
        AdminRecommendationHistoryView.as_view(),
        name="admin-recommendations-history",
    ),
    path(
        "recommendations/<int:rec_id>/outcome/",
        AdminRecommendationOutcomeView.as_view(),
        name="admin-recommendations-outcome",
    ),
    path(
        "research/",
        AdminResearchArticleCreateView.as_view(),
        name="admin-research-create",
    ),
    path("audit-logs/", AdminAuditLogListView.as_view(), name="admin-audit-logs"),
    path("settings/", AdminSystemSettingsView.as_view(), name="admin-settings"),
]
