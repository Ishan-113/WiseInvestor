from django.urls import path

from apps.information.web_views import (
    InformationFAQView,
    InformationIndexView,
    InformationPageView,
    PublicAnnouncementDetailView,
    PublicAnnouncementListView,
    PublicRiskDisclosureView,
)

app_name = "information_web"

urlpatterns = [
    path("", InformationIndexView.as_view(), name="index"),
    path("faqs/", InformationFAQView.as_view(), name="faqs"),
    path("announcements/", PublicAnnouncementListView.as_view(), name="announcements"),
    path(
        "announcements/<int:announcement_id>/",
        PublicAnnouncementDetailView.as_view(),
        name="announcement-detail",
    ),
    path("risk-disclosure/", PublicRiskDisclosureView.as_view(), name="risk-disclosure"),
    path("<slug:slug>/", InformationPageView.as_view(), name="page"),
]
