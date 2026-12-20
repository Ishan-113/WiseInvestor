"""URL routing for `/o/<organization_slug>/` tenant portals."""
from django.urls import path

from apps.organizations.egress_views import OrganizationEgressView
from apps.organizations.org_portal_views import (
    OrganizationAuditListView,
    OrganizationBrokerListView,
    OrganizationBrokerToggleActiveView,
    OrganizationDashboardView,
    OrganizationForgotPasswordView,
    OrganizationInstrumentListView,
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
    OrganizationProfileView,
    OrganizationReportsView,
    OrganizationResearchListView,
    OrganizationRolesPermissionsView,
    OrganizationSettingsListView,
    OrganizationSubscriptionListView,
    OrganizationUserListView,
)
from apps.organizations.information_views import (
    OrganizationInformationAnnouncementActionView,
    OrganizationInformationAnnouncementEditView,
    OrganizationInformationAnnouncementListView,
    OrganizationInformationFAQActionView,
    OrganizationInformationFAQEditView,
    OrganizationInformationFAQListView,
    OrganizationInformationIndexView,
    OrganizationInformationPageActionView,
    OrganizationInformationPageView,
    OrganizationInformationRiskDisclosureEditView,
    OrganizationInformationRiskDisclosureListView,
    OrganizationInformationRiskDisclosureToggleView,
)
from apps.organizations.researcher_views import (
    OrganizationAnalystDirectoryView,
    OrganizationAnalystProfileView,
    OrganizationRecommendationCreateView,
    OrganizationRecommendationDeleteView,
    OrganizationRecommendationDetailView,
    OrganizationRecommendationEditView,
    OrganizationRecommendationHistoryView,
    OrganizationRecommendationListView,
    OrganizationRecommendationTransitionView,
    ResearcherWorkspaceView,
)
from apps.organizations.workbench_views import (
    WorkbenchAIAssistView,
    WorkbenchInstrumentAnalyzeView,
    WorkbenchInstrumentMetaView,
    WorkbenchInstrumentQuoteView,
    WorkbenchInstrumentSearchView,
    WorkbenchPayoffView,
)

app_name = "org_portal"

from apps.recommendations.v55.portal import PaperDesk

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
    path("analysts/", OrganizationAnalystDirectoryView.as_view(), name="analyst_list"),
    path(
        "analysts/<str:analyst_slug>/",
        OrganizationAnalystProfileView.as_view(),
        name="analyst_profile",
    ),
    path("workspace/v55/", PaperDesk.as_view(), name="v55"),
    path("workspace/", ResearcherWorkspaceView.as_view(), name="researcher_workspace"),
    path("dashboard/", OrganizationDashboardView.as_view(), name="dashboard"),
    path("information/", OrganizationInformationIndexView.as_view(), name="information"),
    path(
        "information/pages/<slug:slug>/",
        OrganizationInformationPageView.as_view(),
        name="information_page",
    ),
    path(
        "information/pages/<slug:slug>/<str:action>/",
        OrganizationInformationPageActionView.as_view(),
        name="information_page_action",
    ),
    path(
        "information/faqs/",
        OrganizationInformationFAQListView.as_view(),
        name="information_faq_list",
    ),
    path(
        "information/faqs/<int:item_id>/edit/",
        OrganizationInformationFAQEditView.as_view(),
        name="information_faq_edit",
    ),
    path(
        "information/faqs/<int:item_id>/<str:action>/",
        OrganizationInformationFAQActionView.as_view(),
        name="information_faq_action",
    ),
    path(
        "information/announcements/",
        OrganizationInformationAnnouncementListView.as_view(),
        name="information_announcement_list",
    ),
    path(
        "information/announcements/<int:item_id>/edit/",
        OrganizationInformationAnnouncementEditView.as_view(),
        name="information_announcement_edit",
    ),
    path(
        "information/announcements/<int:item_id>/<str:action>/",
        OrganizationInformationAnnouncementActionView.as_view(),
        name="information_announcement_action",
    ),
    path(
        "information/risk-disclosure/",
        OrganizationInformationRiskDisclosureListView.as_view(),
        name="information_risk_disclosure_list",
    ),
    path(
        "information/risk-disclosure/<int:item_id>/edit/",
        OrganizationInformationRiskDisclosureEditView.as_view(),
        name="information_risk_disclosure_edit",
    ),
    path(
        "information/risk-disclosure/<int:item_id>/toggle/",
        OrganizationInformationRiskDisclosureToggleView.as_view(),
        name="information_risk_disclosure_toggle",
    ),
    path("profile/", OrganizationProfileView.as_view(), name="profile"),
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
    path("users/", OrganizationUserListView.as_view(), name="user_list"),
    path("brokers/", OrganizationBrokerListView.as_view(), name="broker_list"),
    path("brokers/static-ips/", OrganizationEgressView.as_view(), name="broker_egress"),
    path(
        "brokers/<int:broker_id>/toggle-active/",
        OrganizationBrokerToggleActiveView.as_view(),
        name="broker_toggle_active",
    ),
    path("instruments/", OrganizationInstrumentListView.as_view(), name="instrument_list"),
    path("subscriptions/", OrganizationSubscriptionListView.as_view(), name="subscription_list"),
    path(
        "recommendations/",
        OrganizationRecommendationListView.as_view(),
        name="recommendation_list",
    ),
    path(
        "recommendations/create/",
        OrganizationRecommendationCreateView.as_view(),
        name="recommendation_create",
    ),
    path(
        "recommendations/<int:rec_id>/",
        OrganizationRecommendationDetailView.as_view(),
        name="recommendation_detail",
    ),
    path(
        "recommendations/<int:rec_id>/edit/",
        OrganizationRecommendationEditView.as_view(),
        name="recommendation_edit",
    ),
    path(
        "recommendations/<int:rec_id>/transition/",
        OrganizationRecommendationTransitionView.as_view(),
        name="recommendation_transition",
    ),
    path(
        "recommendations/<int:rec_id>/history/",
        OrganizationRecommendationHistoryView.as_view(),
        name="recommendation_history",
    ),
    path(
        "recommendations/<int:rec_id>/delete/",
        OrganizationRecommendationDeleteView.as_view(),
        name="recommendation_delete",
    ),
    path("research/", OrganizationResearchListView.as_view(), name="research_list"),
    path("audit/", OrganizationAuditListView.as_view(), name="audit_list"),
    path("roles/", OrganizationRolesPermissionsView.as_view(), name="roles_permissions"),
    path("reports/", OrganizationReportsView.as_view(), name="reports"),
    path("settings/", OrganizationSettingsListView.as_view(), name="settings_list"),
    # Intelligent Research Analyst Workbench APIs
    path(
        "api/workbench/instruments/meta/",
        WorkbenchInstrumentMetaView.as_view(),
        name="workbench_instrument_meta",
    ),
    path(
        "api/workbench/instruments/search/",
        WorkbenchInstrumentSearchView.as_view(),
        name="workbench_instrument_search",
    ),
    path(
        "api/workbench/instruments/<int:instrument_id>/quote/",
        WorkbenchInstrumentQuoteView.as_view(),
        name="workbench_instrument_quote",
    ),
    path(
        "api/workbench/instruments/<int:instrument_id>/analyze/",
        WorkbenchInstrumentAnalyzeView.as_view(),
        name="workbench_instrument_analyze",
    ),
    path(
        "api/workbench/payoff/",
        WorkbenchPayoffView.as_view(),
        name="workbench_payoff",
    ),
    path(
        "api/workbench/ai-assist/",
        WorkbenchAIAssistView.as_view(),
        name="workbench_ai_assist",
    ),
]
