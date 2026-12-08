from django.urls import path

from apps.information.views import (
    InformationFAQListView,
    InformationPageDetailView,
    InformationPageListView,
    PublicAnnouncementListView,
    PublicRiskDisclosureListView,
)

app_name = "information_api"

urlpatterns = [
    path("pages/", InformationPageListView.as_view(), name="page-list"),
    path("pages/<slug:slug>/", InformationPageDetailView.as_view(), name="page-detail"),
    path("faqs/", InformationFAQListView.as_view(), name="faq-list"),
    path("announcements/", PublicAnnouncementListView.as_view(), name="announcement-list"),
    path("risk-disclosure/", PublicRiskDisclosureListView.as_view(), name="risk-disclosure"),
]
