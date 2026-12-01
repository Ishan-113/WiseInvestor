"""URL routing for `/o/<organization_slug>/` tenant portals."""
from django.urls import path

from apps.organizations.org_portal_views import (
    OrganizationDashboardView,
    OrganizationForgotPasswordView,
    OrganizationMemberCreateView,
    OrganizationMemberDetailView,
    OrganizationMemberEditView,
    OrganizationMemberListView,
    OrganizationMemberSendSetupView,
    OrganizationMemberToggleActiveView,
    OrganizationPasswordSetupView,
    OrganizationPortalLandingView,
    OrganizationPortalLoginView,
    OrganizationPortalLogoutView,
)

app_name = "org_portal"

urlpatterns = [
    path("", OrganizationPortalLandingView.as_view(), name="landing"),
    path("login/", OrganizationPortalLoginView.as_view(), name="login"),
    path("logout/", OrganizationPortalLogoutView.as_view(), name="logout"),
    path("forgot-password/", OrganizationForgotPasswordView.as_view(), name="forgot_password"),
    path(
        "password-setup/<str:uidb64>/<str:token>/",
        OrganizationPasswordSetupView.as_view(),
        name="password_setup",
    ),
    path("dashboard/", OrganizationDashboardView.as_view(), name="dashboard"),
    path("members/", OrganizationMemberListView.as_view(), name="member_list"),
    path("members/create/", OrganizationMemberCreateView.as_view(), name="member_create"),
    path("members/<int:member_id>/", OrganizationMemberDetailView.as_view(), name="member_detail"),
    path("members/<int:member_id>/edit/", OrganizationMemberEditView.as_view(), name="member_edit"),
    path(
        "members/<int:member_id>/toggle-active/",
        OrganizationMemberToggleActiveView.as_view(),
        name="member_toggle_active",
    ),
    path(
        "members/<int:member_id>/setup-link/",
        OrganizationMemberSendSetupView.as_view(),
        name="member_setup_link",
    ),
]
