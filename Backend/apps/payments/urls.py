"""URL routing for `/api/v1/payments/`."""
from django.urls import path

from apps.payments.views import PaymentWebhookView, RazorpayWebhookView

app_name = "payments"

urlpatterns = [
    path("razorpay/webhook/", RazorpayWebhookView.as_view(), name="razorpay-webhook"),
    path("webhook/", PaymentWebhookView.as_view(), name="payment-webhook"),
]
