"""URL routing for `/api/v1/users/`."""
from django.urls import path

from apps.users.views import MyProfileView

app_name = "users"

urlpatterns = [
    path("profile/", MyProfileView.as_view(), name="profile"),
]
