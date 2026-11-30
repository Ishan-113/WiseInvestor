"""URL routing for `/api/v1/config/`."""
from django.urls import path

from apps.configuration.views import AcceptDisclosureView, ActiveDisclosureListView

app_name = "configuration"

urlpatterns = [
    path("disclosures/", ActiveDisclosureListView.as_view(), name="disclosure-list"),
    path(
        "disclosures/<int:disclosure_id>/accept/",
        AcceptDisclosureView.as_view(),
        name="disclosure-accept",
    ),
]
