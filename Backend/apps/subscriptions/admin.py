"""Admin registrations for subscriptions."""
from django.contrib import admin

from apps.organizations.admin_mixins import TenantAdminMixin
from apps.subscriptions.models import SubscriptionPlan, UserSubscription


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = [
        "id",
        "organization",
        "plan_code",
        "plan_name",
        "billing_cycle",
        "price",
        "currency",
        "is_active",
    ]
    list_filter = ["organization", "billing_cycle", "is_active"]
    search_fields = ["plan_code", "plan_name"]


admin.site.register(UserSubscription)
