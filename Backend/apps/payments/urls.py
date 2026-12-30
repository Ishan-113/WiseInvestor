"""URL routing for `/api/v1/payments/`."""
from django.urls import path

from apps.payments.views import PaymentWebhookView, RazorpayWebhookView

from apps.payments.manual_qr_views import ManualQRStart, ManualQRInvestorProof, ManualQRAdminConfiguration, ManualQRAdminReview, ManualQRAdminQueue

app_name = "payments"

urlpatterns = [
    path("manual-qr/start/", ManualQRStart.as_view(), name="manual-qr-start"),
    path("manual-qr/proof/<uuid:reference>/", ManualQRInvestorProof.as_view(), name="manual-qr-proof"),
    path("manual-qr/configure/", ManualQRAdminConfiguration.as_view(), name="manual-qr-configure"),
    path("manual-qr/review/", ManualQRAdminQueue.as_view(), name="manual-qr-queue"),
    path("manual-qr/review/<uuid:reference>/", ManualQRAdminReview.as_view(), name="manual-qr-review"),
    path("razorpay/webhook/", RazorpayWebhookView.as_view(), name="razorpay-webhook"),
    path("webhook/", PaymentWebhookView.as_view(), name="payment-webhook"),
]
