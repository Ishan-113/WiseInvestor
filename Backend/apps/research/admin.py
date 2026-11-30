"""Admin registrations for research articles."""
from django.contrib import admin

from apps.research.models import ResearchArticle, ResearchAttachment

admin.site.register(ResearchArticle)
admin.site.register(ResearchAttachment)
