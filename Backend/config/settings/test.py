"""
Isolated test settings for WiseInvestor.

Uses in-memory SQLite, LocMemCache, and eager Celery execution so automated
tests can run without external PostgreSQL or Redis services.
"""
from .base import *  # noqa: F401, F403
import base64
from cryptography.fernet import Fernet

ZERODHA_PROXY_ENCRYPTION_KEY = Fernet.generate_key().decode("ascii")

DEBUG = True
PUBLIC_FRONTEND_BASE_URL = PUBLIC_FRONTEND_BASE_URL or "http://127.0.0.1:5173"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
ENCRYPTION_MASTER_KEY = base64.urlsafe_b64encode(
    b"wiseinvestor-test-master-key-32b"
).decode("ascii")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}

OTP_USE_DJANGO_CACHE = True
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_USE_SSL = False
EMAIL_HOST_USER = "otp-sender@wiseinvestor.test"
EMAIL_HOST_PASSWORD = "testapppassword1"
DEFAULT_FROM_EMAIL = "WiseInvestor <otp-sender@wiseinvestor.test>"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
GOOGLE_OAUTH_CLIENT_IDS = ["test-client-id.apps.googleusercontent.com"]

PAYMENT_CHECKOUT_MODE = "DEMO"
