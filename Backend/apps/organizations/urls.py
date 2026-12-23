"""URL routing for `/api/v1/organizations/`."""
from django.urls import path
from apps.organizations.enquiries import PublicEnquiryView

from apps.organizations.views import (
    MemberExecutionIPView,
    MyOrganizationsView,
    PublicOrganizationListView,
    SetDefaultOrganizationView,
)

app_name = "organizations"

urlpatterns = [
    path("enquiries/", PublicEnquiryView.as_view(), name="enquiry-create"),
    path("", PublicOrganizationListView.as_view(), name="organization-list"),
    path("execution-ip/", MemberExecutionIPView.as_view(), name="execution-ip"),
    path("my/", MyOrganizationsView.as_view(), name="my-organizations"),
    path(
        "<int:org_id>/set-default/",
        SetDefaultOrganizationView.as_view(),
        name="set-default-organization",
    ),
]

