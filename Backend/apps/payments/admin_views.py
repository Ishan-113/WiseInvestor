"""Payment setup readiness for the platform owner; never render secret values."""
from django.conf import settings
from django.shortcuts import render
from django.utils.cache import patch_cache_control
from django.views import View

from apps.organizations.portal_utils import SuperAdminRequiredMixin
from apps.payments.signup_checkout import checkout_mode
from apps.payments import manual_qr
from apps.organizations.models import Organization


class PaymentGatewaySetupView(SuperAdminRequiredMixin, View):
    def get(self, request):
        manual_mode = settings.PAYMENT_CHECKOUT_MODE == manual_qr.MODE
        org_rows = []
        for org in Organization.objects.filter(is_platform_org=False, is_active=True).order_by("name", "pk"):
            configured = bool(manual_qr.configured(org, include_image=False)) if manual_mode else False
            org_rows.append({"organization": org, "configured": configured})
        available = any(row["configured"] for row in org_rows)
        effective_mode = (manual_qr.MODE if available else "DISABLED") if manual_mode else checkout_mode(request)
        response = render(request, "superadmin/payment_gateway.html", {
            "manual_mode": manual_mode, "org_rows": org_rows,
            "active_nav": "payment_gateway",
            "page_title": "Payment Gateway",
            "mode": effective_mode,
            "configured_mode": settings.PAYMENT_CHECKOUT_MODE,
            "placeholders": [(name, bool(getattr(settings, name, ""))) for name in (
                "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET", "RAZORPAY_ACCOUNT_ID"
            )],
            "webhook_url": request.build_absolute_uri("/api/v1/payments/razorpay/webhook/"),
        })
        patch_cache_control(response, private=True, no_store=True)
        return response
