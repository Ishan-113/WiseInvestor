"""URL routing for `/api/v1/subscriptions/`."""
from django.urls import path

from apps.subscriptions.views import (
    DemoSignupPaymentView,
    MySignupPaymentsView,
    MySubscriptionsView,
    SignupPlanView,
    SignupCheckoutView,
    SubscribeView,
    SubscriptionPlanListView,
)

app_name = "subscriptions"

urlpatterns = [
    path("plans/", SubscriptionPlanListView.as_view(), name="plan-list"),
    path("me/", MySubscriptionsView.as_view(), name="my-subscriptions"),
    path("signup-plan/", SignupPlanView.as_view(), name="signup-plan"),
    path("signup-plan/demo-payment/", DemoSignupPaymentView.as_view(), name="signup-plan-demo-payment"),
    path("signup-plan/checkout/", SignupCheckoutView.as_view(), name="signup-plan-checkout"),
    path("signup-plan/payments/", MySignupPaymentsView.as_view(), name="signup-plan-payments"),
    path("subscribe/", SubscribeView.as_view(), name="subscribe"),
]
