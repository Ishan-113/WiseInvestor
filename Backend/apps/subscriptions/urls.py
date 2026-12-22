"""URL routing for `/api/v1/subscriptions/`."""
from django.urls import path

from apps.subscriptions.views import (
    MySubscriptionsView,
    SignupPlanView,
    SubscribeView,
    SubscriptionPlanListView,
)

app_name = "subscriptions"

urlpatterns = [
    path("plans/", SubscriptionPlanListView.as_view(), name="plan-list"),
    path("me/", MySubscriptionsView.as_view(), name="my-subscriptions"),
    path("signup-plan/", SignupPlanView.as_view(), name="signup-plan"),
    path("subscribe/", SubscribeView.as_view(), name="subscribe"),
]
