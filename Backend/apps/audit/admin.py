"""Admin registrations for audit logs."""
from django.contrib import admin

from apps.audit.models import AdminAuditLog, UserActivityLog

admin.site.register(AdminAuditLog)
admin.site.register(UserActivityLog)
