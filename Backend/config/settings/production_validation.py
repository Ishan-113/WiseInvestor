"""Fail closed on unusable production signing and encryption configuration."""
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured


def validate_production_secrets(secret_key, master_key, fallback_keys):
    """Validate configured values without logging them or replacing any keys."""
    # Match Django's deployment check (length/distinct characters/insecure prefix),
    # and reject the checked-in sample prefix as well.
    if (
        not secret_key
        or len(secret_key) < 50
        or len(set(secret_key)) < 5
        or secret_key.lower().startswith(
            ("insecure-", "django-insecure-", "replace-with-")
        )
    ):
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be set to a secure random value in production."
        )

    def require_fernet(value, setting_name, *, reject_placeholder=False):
        try:
            # Runtime encryption reserves this prefix for the primary key only.
            if reject_placeholder and value.startswith("replace-with-"):
                raise ValueError
            Fernet(value.encode("utf-8"))
        except (ValueError, TypeError, AttributeError):
            raise ImproperlyConfigured(
                f"{setting_name} must contain a valid Fernet key in production."
            ) from None

    require_fernet(master_key, "ENCRYPTION_MASTER_KEY", reject_placeholder=True)
    # Match the encryption utility: empty optional entries are ignored.
    for key in fallback_keys or []:
        if key:
            require_fernet(key, "ENCRYPTION_FALLBACK_KEYS")
