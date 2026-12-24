"""URL routing for `/superadmin/` Super Admin portal."""
from django.urls import path
from apps.organizations.risk_views import PlatformRiskControlView
from apps.organizations.information_urls import information_urlpatterns
from apps.organizations.enquiries import SuperAdminEnquiryView

from apps.organizations.superadmin_views import (
    SuperAdminAuditListView,
    SuperAdminBrokerListView,
    SuperAdminDashboardView,
    SuperAdminInstrumentListView,
    SuperAdminLoginView,
    SuperAdminLogoutView,
    SuperAdminOrgCreateView,
    SuperAdminOrgDeleteView,
    SuperAdminOrgDetailView,
    SuperAdminOrgEditView,
    SuperAdminOrgListView,
    SuperAdminOrgMembersView,
    SuperAdminOrgSendSetupView,
    SuperAdminOrgToggleActiveView,
    SuperAdminPasswordSetupView,
    SuperAdminRecommendationListView,
    SuperAdminResearchListView,
    SuperAdminSettingsListView,
    SuperAdminSubscriptionListView,
    SuperAdminUserCreateView,
    SuperAdminUserEditView,
    SuperAdminUserListView,
    SuperAdminUserToggleActiveView,
    SuperAdminZerodhaInstrumentConnectView,
    SuperAdminZerodhaInstrumentSyncView,
)

from apps.recommendations.v55.portal import SuperAdminKiteSessionView

app_name = "superadmin"

from apps.payments.admin_views import PaymentGatewaySetupView

urlpatterns = [
    path("payment-gateway/", PaymentGatewaySetupView.as_view(), name="payment_gateway"),
    path("risk-controls/", PlatformRiskControlView.as_view(), name="risk_controls"),
    *information_urlpatterns(platform_scope=True),
    path("organization-enquiries/", SuperAdminEnquiryView.as_view(), name="enquiry_list"),
    path("login/", SuperAdminLoginView.as_view(), name="login"),
    path("logout/", SuperAdminLogoutView.as_view(), name="logout"),
    path(
        "password-setup/<str:uidb64>/<str:token>/",
        SuperAdminPasswordSetupView.as_view(),
        name="password_setup",
    ),
    path("", SuperAdminDashboardView.as_view(), name="dashboard"),
    path("kite-connect/", SuperAdminKiteSessionView.as_view(), name="kite_sessions"),
    path("organizations/", SuperAdminOrgListView.as_view(), name="org_list"),
    path("organizations/create/", SuperAdminOrgCreateView.as_view(), name="org_create"),
    path("organizations/<int:org_id>/", SuperAdminOrgDetailView.as_view(), name="org_detail"),
    path("organizations/<int:org_id>/edit/", SuperAdminOrgEditView.as_view(), name="org_edit"),
    path(
        "organizations/<int:org_id>/toggle-active/",
        SuperAdminOrgToggleActiveView.as_view(),
        name="org_toggle_active",
    ),
    path(
        "organizations/<int:org_id>/delete/",
        SuperAdminOrgDeleteView.as_view(),
        name="org_delete",
    ),
    path(
        "organizations/<int:org_id>/members/",
        SuperAdminOrgMembersView.as_view(),
        name="org_members",
    ),
    path(
        "organizations/<int:org_id>/members/<int:user_id>/setup-link/",
        SuperAdminOrgSendSetupView.as_view(),
        name="org_member_setup_link",
    ),
    path("brokers/", SuperAdminBrokerListView.as_view(), name="broker_list"),
    path("users/", SuperAdminUserListView.as_view(), name="user_list"),
    path("users/create/", SuperAdminUserCreateView.as_view(), name="user_create"),
    path("users/<int:user_id>/edit/", SuperAdminUserEditView.as_view(), name="user_edit"),
    path(
        "users/<int:user_id>/toggle-active/",
        SuperAdminUserToggleActiveView.as_view(),
        name="user_toggle_active",
    ),
    path("instruments/", SuperAdminInstrumentListView.as_view(), name="instrument_list"),
    path(
        "instruments/zerodha/connect/",
        SuperAdminZerodhaInstrumentConnectView.as_view(),
        name="instrument_zerodha_connect",
    ),
    path(
        "instruments/zerodha/sync/",
        SuperAdminZerodhaInstrumentSyncView.as_view(),
        name="instrument_zerodha_sync",
    ),
    path("subscriptions/", SuperAdminSubscriptionListView.as_view(), name="subscription_list"),
    path(
        "recommendations/",
        SuperAdminRecommendationListView.as_view(),
        name="recommendation_list",
    ),
    path("research/", SuperAdminResearchListView.as_view(), name="research_list"),
    path("audit/", SuperAdminAuditListView.as_view(), name="audit_list"),
    path("settings/", SuperAdminSettingsListView.as_view(), name="settings_list"),
]
