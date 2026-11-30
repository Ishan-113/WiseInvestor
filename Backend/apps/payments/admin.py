"""Admin registrations for payments."""
from django.contrib import admin

from apps.payments.models import Payment, PaymentWebhookEvent

admin.site.register(Payment)
admin.site.register(PaymentWebhookEvent)
