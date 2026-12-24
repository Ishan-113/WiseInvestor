"""URL routing for `/api/v1/organizations/`."""
from django.urls import path
from apps.organizations.enquiries import PublicEnquiryView
from apps.organizations.landing_branding import public_landing_logo
from apps.organizations.risk_views import PersonalRiskControlView

from apps.organizations.views import (
    MemberExecutionIPView,
    MyOrganizationsView,
    PublicOrganizationListView,
    SetDefaultOrganizationView,
)

app_name = "organizations"

urlpatterns = [
    path("risk-controls/", PersonalRiskControlView.as_view(), name="risk-controls"),
    path("enquiries/", PublicEnquiryView.as_view(), name="enquiry-create"),
    path("", PublicOrganizationListView.as_view(), name="organization-list"),
    path("<slug:slug>/landing-logo/", public_landing_logo, name="landing-logo"),
    path("execution-ip/", MemberExecutionIPView.as_view(), name="execution-ip"),
    path("my/", MyOrganizationsView.as_view(), name="my-organizations"),
    path(
        "<int:org_id>/set-default/",
        SetDefaultOrganizationView.as_view(),
        name="set-default-organization",
    ),
]

