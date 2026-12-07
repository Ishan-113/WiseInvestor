"""Signal handlers for organization lifecycle cleanup and Django Admin synchronization."""
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver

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
    from apps.brokers.models import Broker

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
