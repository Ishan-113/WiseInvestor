"""Entry-only risk controls. No broker communication or order cancellation."""
from django.db import transaction
from common.exceptions import ValidationError
from apps.audit.models import AdminAuditLog
from .models import TradingPause

PLATFORM = "platform"


def org_key(org_id):
    return f"org:{org_id}"


def strategy_key(org_id):
    return f"v55:{org_id}"


def self_key(user_id):
    return f"self:{user_id}"


def member_key(org_id, user_id):
    return f"member:{org_id}:{user_id}"


def blocked_scopes(user_id, org_ids=(), *, v55=False):
    keys = [PLATFORM, self_key(user_id)]
    for org_id in set(filter(None, org_ids)):
        keys.extend((org_key(org_id), member_key(org_id, user_id)))
        if v55:
            keys.append(strategy_key(org_id))
    return list(TradingPause.objects.filter(key__in=keys, active=True).values_list("key", flat=True))


def require_entries_enabled(user_id, org_ids=(), *, v55=False):
    if blocked_scopes(user_id, org_ids, v55=v55):
        raise ValidationError(message="New entries are paused by Risk Controls. Existing positions and order cancellation remain available.",
                              code="TRADING_PAUSED")


def set_pause(*, key, active, reason, actor, organization=None, investor=None):
    if not isinstance(active, bool) or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 240:
        raise ValueError("A reason (1-240 characters) and explicit action are required.")
    reason = reason.strip()
    with transaction.atomic():
        row, _ = TradingPause.objects.select_for_update().get_or_create(
            key=key, defaults={"organization":organization,"investor":investor})
        if row.organization_id != getattr(organization,"pk",None) or row.investor_id != getattr(investor,"pk",None):
            raise ValueError("Scope mismatch.")
        before = {"active": row.active}
        row.active, row.reason, row.updated_by = active, reason, actor
        row.save(update_fields=["active","reason","updated_by","updated_at"])
        AdminAuditLog.objects.create(organization=organization, actor=actor,
            action="TRADING_PAUSE" if active else "TRADING_RESUME",
            entity_type="trading_pause", entity_id=key,
            before_data=before, after_data={"active":active,"reason":reason})
        return row


def state_for(user, organization=None):
    org_ids = [organization.pk] if organization else []
    blocked = blocked_scopes(user.pk, org_ids, v55=True)
    return {
        "self_paused": self_key(user.pk) in blocked,
        "platform_paused": PLATFORM in blocked,
        "organization_paused": any(x.startswith("org:") for x in blocked),
        "admin_paused": any(x.startswith("member:") for x in blocked),
        "v55_paused": any(x.startswith("v55:") for x in blocked),
    }
