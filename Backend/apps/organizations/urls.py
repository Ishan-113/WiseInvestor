"""URL routing for `/api/v1/organizations/`."""
from django.urls import path

from apps.organizations.views import (
    MyOrganizationsView,
    PublicOrganizationListView,
    SetDefaultOrganizationView,
)

app_name = "organizations"

urlpatterns = [
    path("", PublicOrganizationListView.as_view(), name="organization-list"),
    path("my/", MyOrganizationsView.as_view(), name="my-organizations"),
    path(
        "<int:org_id>/set-default/",
        SetDefaultOrganizationView.as_view(),
        name="set-default-organization",
    ),
]

