"""Signal handlers for organization lifecycle cleanup."""
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from apps.organizations.models import Organization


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
