"""Admin registrations for recommendation models."""
from django.contrib import admin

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
class RecommendationAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "recommendation_code",
        "title",
        "recommendation_type",
        "visibility",
        "status",
        "version",
        "published_at",
    ]
    list_filter = ["recommendation_type", "visibility", "status", "category"]
    search_fields = ["recommendation_code", "title", "underlying_symbol"]
    inlines = [RecommendationLegInline]


admin.site.register(RecommendationHistory)
admin.site.register(RecommendationOutcome)
