"""Admin registrations for payments."""
from django.contrib import admin

from apps.payments.models import Payment, PaymentWebhookEvent, SubscriptionPaymentRegister
from common.permissions import is_platform_super_admin

admin.site.register(Payment)
admin.site.register(PaymentWebhookEvent)


@admin.register(SubscriptionPaymentRegister)
class SubscriptionPaymentRegisterAdmin(admin.ModelAdmin):
    list_display = ("reference", "membership", "tier", "amount", "currency", "gateway", "status", "created_at")
    list_filter = ("tier", "status", "membership__organization")
    list_select_related = ("membership__organization", "membership__user", "membership__role")
    search_fields = ("reference", "membership__user__email", "membership__organization__name")
    readonly_fields = ("reference", "membership", "tier", "amount", "currency", "gateway", "status", "provider_link_id", "provider_payment_id", "paid_at", "created_at")
    date_hierarchy = "created_at"

    def has_module_permission(self, request):
        return is_platform_super_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return is_platform_super_admin(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
