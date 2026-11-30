"""Admin registrations for configuration models."""
from django.contrib import admin

from apps.configuration.models import (
    RiskDisclosure,
    SystemSetting,
    UserDisclosureAcceptance,
)

admin.site.register(SystemSetting)
admin.site.register(RiskDisclosure)
admin.site.register(UserDisclosureAcceptance)
