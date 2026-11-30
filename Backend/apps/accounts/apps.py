"""Accounts app configuration and automatic RBAC role seeding."""
from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed_default_roles(sender, **kwargs):
    """Ensure the four canonical RBAC roles exist after migrations."""
    from django.db import connection
    from apps.accounts.constants import DEFAULT_ROLE_DESCRIPTIONS
    from apps.accounts.models import Role

    if Role._meta.db_table not in connection.introspection.table_names():
        return

    for role_name in Role.RoleName.values:
        Role.objects.get_or_create(
            role_name=role_name,
            defaults={"description": DEFAULT_ROLE_DESCRIPTIONS.get(role_name, "")},
        )


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"
    verbose_name = "Accounts & Authentication"

    def ready(self) -> None:
        post_migrate.connect(_seed_default_roles, sender=self)
