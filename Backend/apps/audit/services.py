"""Helper services to write immutable audit and user activity logs."""
from apps.audit.models import AdminAuditLog, UserActivityLog


def log_admin_action(
    *,
    actor,
    action: str,
    entity_type: str,
    entity_id: str,
    organization=None,
    before_data: dict | None = None,
    after_data: dict | None = None,
    ip_address: str | None = None,
) -> AdminAuditLog:
    return AdminAuditLog.objects.create(
        organization=organization,
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        before_data=before_data or {},
        after_data=after_data or {},
        ip_address=ip_address,
    )


def log_user_activity(
    *, user, activity_type: str, metadata: dict | None = None
) -> UserActivityLog:
    return UserActivityLog.objects.create(
        user=user,
        activity_type=activity_type,
        metadata=metadata or {},
    )
