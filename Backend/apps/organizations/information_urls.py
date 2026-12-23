"""Shared information portal routes with explicit platform or tenant scope."""
from django.urls import path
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


def information_urlpatterns(*, platform_scope=False):
    return [
        path("information/", OrganizationInformationIndexView.as_view(platform_scope=platform_scope), name="information"),
        path(
            "information/pages/<slug:slug>/",
            OrganizationInformationPageView.as_view(platform_scope=platform_scope),
            name="information_page",
        ),
        path(
            "information/pages/<slug:slug>/<str:action>/",
            OrganizationInformationPageActionView.as_view(platform_scope=platform_scope),
            name="information_page_action",
        ),
        path(
            "information/faqs/",
            OrganizationInformationFAQListView.as_view(platform_scope=platform_scope),
            name="information_faq_list",
        ),
        path(
            "information/faqs/<int:item_id>/edit/",
            OrganizationInformationFAQEditView.as_view(platform_scope=platform_scope),
            name="information_faq_edit",
        ),
        path(
            "information/faqs/<int:item_id>/<str:action>/",
            OrganizationInformationFAQActionView.as_view(platform_scope=platform_scope),
            name="information_faq_action",
        ),
        path(
            "information/announcements/",
            OrganizationInformationAnnouncementListView.as_view(platform_scope=platform_scope),
            name="information_announcement_list",
        ),
        path(
            "information/announcements/<int:item_id>/edit/",
            OrganizationInformationAnnouncementEditView.as_view(platform_scope=platform_scope),
            name="information_announcement_edit",
        ),
        path(
            "information/announcements/<int:item_id>/<str:action>/",
            OrganizationInformationAnnouncementActionView.as_view(platform_scope=platform_scope),
            name="information_announcement_action",
        ),
        path(
            "information/risk-disclosure/",
            OrganizationInformationRiskDisclosureListView.as_view(platform_scope=platform_scope),
            name="information_risk_disclosure_list",
        ),
        path(
            "information/risk-disclosure/<int:item_id>/edit/",
            OrganizationInformationRiskDisclosureEditView.as_view(platform_scope=platform_scope),
            name="information_risk_disclosure_edit",
        ),
        path(
            "information/risk-disclosure/<int:item_id>/toggle/",
            OrganizationInformationRiskDisclosureToggleView.as_view(platform_scope=platform_scope),
            name="information_risk_disclosure_toggle",
        ),
    ]
