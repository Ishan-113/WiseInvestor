"""Signal handlers for organization lifecycle cleanup and Django Admin synchronization."""
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver
from django.db import transaction
from django.db.models.deletion import Collector, ProtectedError

from apps.organizations.models import Organization, OrganizationMembership


@receiver(pre_delete, sender=Organization)
def cleanup_organization_brokers_before_delete(sender, instance, using, **kwargs):
    """
    Remove tenant-owned Broker records before Django's Collector applies
    `on_delete=SET_NULL` on `Broker.organization`.

    Leaving `Broker.organization` as `SET_NULL` when deleting an organization
    causes SQLite/DB `IntegrityError` against `uq_broker_global_code` (shared
    catalog brokers where `organization IS NULL`) or leaves orphaned brokers.
    Global/shared brokers (`organization__isnull=True`) and brokers belonging
    to other organizations are never touched. Any protected `UserBrokerAccount`
    referencing a tenant broker raises `ProtectedError` inside the deletion
    transaction and rolls back cleanly.
    """
    from apps.accounts.models import User
    from apps.brokers.models import Broker
    from common.permissions import is_platform_super_admin

    # Membership rows disappear before post_delete. Snapshot only actual
    # members, and preserve platform identities before role-sync can change them.
    instance._tenant_user_ids = [] if instance.is_platform_org else [
        user.pk for user in User.objects.using(using).filter(
            organization_memberships__organization_id=instance.pk
        ).distinct() if not is_platform_super_admin(user)
    ]

    Broker.objects.using(using).filter(organization_id=instance.pk).delete()


@receiver(post_save, sender=OrganizationMembership)
def sync_membership_permissions_on_save(sender, instance, **kwargs):
    """Keep user auth groups, staff flags, and UserRole in sync on any membership save."""
    from apps.organizations.services import sync_user_role_groups

    if instance.user_id:
        sync_user_role_groups(instance.user)


@receiver(post_delete, sender=OrganizationMembership)
def sync_membership_permissions_on_delete(sender, instance, **kwargs):
    """Re-sync user auth groups when a membership is deleted (e.g. via Django Admin)."""
    from apps.accounts.models import User
    from apps.organizations.services import sync_user_role_groups

    if instance.user_id and User.objects.filter(pk=instance.user_id).exists():
        sync_user_role_groups(instance.user)



def _has_retained_user_history(user, using):
    from apps.brokers.models import UserBrokerAccount
    from apps.executions.models import TradeExecution
    from apps.payments.models import Payment
    from apps.subscriptions.models import UserSubscription
    from apps.recommendations.models import PaperFill

    # Finance or broker history that remains after the tenant deletion cannot
    # safely be assumed to belong to the deleted organization.
    for model in (UserBrokerAccount, TradeExecution, Payment, UserSubscription, PaperFill):
        if model.objects.using(using).filter(user_id=user.pk).exists():
            return True
    if Organization.objects.using(using).filter(created_by_id=user.pk).exists():
        return True
    try:
        collector = Collector(using=using)
        collector.collect([user])
    except ProtectedError:
        return True
    # Preserve a user referenced by records in an existing tenant. Audit
    # history itself keeps its normal SET_NULL behavior.
    for (field, _), groups in collector.field_updates.items():
        if field.model._meta.app_label == "audit":
            continue
        org_fields = [f for f in field.model._meta.fields if f.is_relation and f.related_model is Organization]
        for group in groups:
            for org_field in org_fields:
                if hasattr(group, "filter"):
                    if group.filter(**{org_field.name + "__isnull": False}).exists():
                        return True
                elif any(getattr(row, org_field.attname) is not None for row in group):
                    return True
    return False


@receiver(post_delete, sender=Organization)
def remove_exclusive_organization_users(sender, instance, using, **kwargs):
    """Remove unshared ordinary members only after successful tenant deletion."""
    from apps.accounts.models import User
    from common.permissions import is_platform_super_admin

    for pk in getattr(instance, "_tenant_user_ids", []):
        with transaction.atomic(using=using):
            user = User.objects.using(using).select_for_update().filter(pk=pk).first()
            if user is None or is_platform_super_admin(user):
                continue
            if user.organization_memberships.using(using).exists():
                continue
            if _has_retained_user_history(user, using):
                continue
            user.delete(using=using)
