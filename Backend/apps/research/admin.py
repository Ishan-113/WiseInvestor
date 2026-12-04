"""Admin registrations for research articles and recommendations."""
from django.contrib import admin

from apps.organizations.admin_mixins import TenantAdminMixin
from apps.recommendations.models import Recommendation, RecommendationLeg
from apps.research.models import ResearchArticle, ResearchAttachment


@admin.register(ResearchArticle)
class ResearchArticleAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ["id", "organization", "title", "author", "visibility", "status", "published_at"]
    list_filter = ["organization", "visibility", "status"]
    search_fields = ["title", "author__email", "organization__name"]


class RecommendationLegInline(admin.TabularInline):
    model = RecommendationLeg
    extra = 0


@admin.register(Recommendation)
class RecommendationAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = [
        "recommendation_code",
        "title",
        "created_by",
        "organization",
        "visibility",
        "status",
        "version",
        "published_at",
    ]
    list_filter = ["organization", "visibility", "status", "recommendation_type", "category"]
    search_fields = ["recommendation_code", "title", "underlying_symbol", "created_by__email", "organization__name"]
    inlines = [RecommendationLegInline]


admin.site.register(ResearchAttachment)
