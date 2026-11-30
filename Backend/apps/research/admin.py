"""Admin registrations for research articles."""
from django.contrib import admin

from apps.organizations.admin_mixins import TenantAdminMixin
from apps.research.models import ResearchArticle, ResearchAttachment


@admin.register(ResearchArticle)
class ResearchArticleAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ["id", "organization", "title", "author", "visibility", "status", "published_at"]
    list_filter = ["organization", "visibility", "status"]
    search_fields = ["title", "author__email", "organization__name"]


admin.site.register(ResearchAttachment)
