"""Admin registrations for recommendation models."""
from django.contrib import admin

from apps.recommendations.models import (
    RecommendationHistory,
    RecommendationOutcome,
)

admin.site.register(RecommendationHistory)
admin.site.register(RecommendationOutcome)
