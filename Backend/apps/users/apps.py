"""Users app configuration and automatic UserProfile creation."""
from django.apps import AppConfig
from django.conf import settings
from django.db.models.signals import post_save


def _ensure_user_profile(sender, instance, created, **kwargs):
    if created:
        from apps.users.models import UserProfile

        UserProfile.objects.get_or_create(user=instance)


class UsersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.users"
    verbose_name = "User Profiles & Preferences"

    def ready(self) -> None:
        post_save.connect(_ensure_user_profile, sender=settings.AUTH_USER_MODEL)
