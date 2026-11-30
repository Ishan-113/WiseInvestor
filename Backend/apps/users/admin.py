"""Admin configuration for UserProfile."""
from django.contrib import admin

from apps.users.models import UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "risk_profile", "investment_experience", "city", "updated_at"]
    list_filter = ["risk_profile", "investment_experience"]
    search_fields = ["user__email", "city", "state"]
    autocomplete_fields = ["user"]
