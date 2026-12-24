"""Payment setup readiness for the platform owner; never render secret values."""
from django.conf import settings
from django.shortcuts import render
from django.utils.cache import patch_cache_control
from django.views import View

from apps.organizations.portal_utils import SuperAdminRequiredMixin
from apps.payments.signup_checkout import checkout_mode


class PaymentGatewaySetupView(SuperAdminRequiredMixin, View):
    def get(self, request):
        response = render(request, "superadmin/payment_gateway.html", {
            "active_nav": "payment_gateway",
            "page_title": "Payment Gateway",
            "mode": checkout_mode(request),
            "configured_mode": settings.PAYMENT_CHECKOUT_MODE,
            "placeholders": [(name, bool(getattr(settings, name, ""))) for name in (
                "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET", "RAZORPAY_ACCOUNT_ID"
            )],
            "webhook_url": request.build_absolute_uri("/api/v1/payments/razorpay/webhook/"),
        })
        patch_cache_control(response, private=True, no_store=True)
        return response
