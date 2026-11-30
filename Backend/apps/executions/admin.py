"""Admin registrations for executions."""
from django.contrib import admin

from apps.executions.models import TradeExecution, TradeExecutionLeg


class TradeExecutionLegInline(admin.TabularInline):
    model = TradeExecutionLeg
    extra = 0


@admin.register(TradeExecution)
class TradeExecutionAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "execution_code",
        "user",
        "recommendation",
        "execution_mode",
        "total_lots",
        "execution_status",
        "initiated_at",
    ]
    list_filter = ["execution_mode", "execution_status"]
    search_fields = ["execution_code", "user__email", "idempotency_key"]
    inlines = [TradeExecutionLegInline]
