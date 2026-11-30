"""URL routing for `/api/v1/notifications/`."""
from django.urls import path

from apps.notifications.views import (
    NotificationListView,
    NotificationMarkReadView,
    NotificationPreferenceListUpdateView,
)

app_name = "notifications"

urlpatterns = [
    path("", NotificationListView.as_view(), name="notification-list"),
    path(
        "<int:notification_id>/read/",
        NotificationMarkReadView.as_view(),
        name="notification-read",
    ),
    path(
        "preferences/",
        NotificationPreferenceListUpdateView.as_view(),
        name="notification-preferences",
    ),
]
