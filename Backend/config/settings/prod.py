"""Production settings for WiseInvestor."""
from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401, F403
from .base import ENCRYPTION_FALLBACK_KEYS, ENCRYPTION_MASTER_KEY, SECRET_KEY, env
from .production_validation import validate_production_secrets

DEBUG = False

validate_production_secrets(SECRET_KEY, ENCRYPTION_MASTER_KEY, ENCRYPTION_FALLBACK_KEYS)

if not ALLOWED_HOSTS:  # noqa: F405
    raise ImproperlyConfigured(
        "DJANGO_ALLOWED_HOSTS must be configured in production."
    )

# Security hardening
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Restrict OpenAPI documentation endpoints in production to authenticated staff/admins
SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = [  # noqa: F405
    "common.permissions.IsAdminRole",
]
