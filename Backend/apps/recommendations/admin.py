"""Admin registrations for recommendation models."""
from django.contrib import admin

from apps.organizations.admin_mixins import TenantAdminMixin
from apps.recommendations.models import (
    Recommendation,
    RecommendationHistory,
    RecommendationLeg,
    RecommendationOutcome,
)


class RecommendationLegInline(admin.TabularInline):
    model = RecommendationLeg
    extra = 0


@admin.register(Recommendation)
class RecommendationAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = [
        "id",
        "organization",
        "recommendation_code",
        "title",
        "recommendation_type",
        "visibility",
        "status",
        "version",
        "published_at",
    ]
    list_filter = ["organization", "recommendation_type", "visibility", "status", "category"]
    search_fields = ["recommendation_code", "title", "underlying_symbol"]
    inlines = [RecommendationLegInline]


admin.site.register(RecommendationHistory)
admin.site.register(RecommendationOutcome)
