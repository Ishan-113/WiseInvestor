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

# Targeted test-only isolation of portal throttle counters between test cases.
TEST_RUNNER = "common.test_runner.PortalCacheIsolatedRunner"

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

# Fail closed for any inherited service credential. Tests that exercise an
# adapter explicitly supply fixture values through override_settings and mocks.
FEATURE_FLAGS = {"AUTOMATED_EXECUTION_ENABLED": False, "MOCK_BROKER_ENABLED": True}
V55_AUTO_SCAN_ENABLED = False
KITE_LOCAL_QUOTE_SESSION_FILE = None
V55_KITE_PUBLISHER_API_KEY = ""
INSTRUMENT_API_KEY = INSTRUMENT_API_SECRET = ""
ZERODHA_API_KEY = ZERODHA_API_SECRET = ZERODHA_REDIRECT_URL = ""
UPSTOX_API_KEY = UPSTOX_API_SECRET = UPSTOX_REDIRECT_URL = ""
ANGELONE_API_KEY = ANGELONE_REDIRECT_URL = ""
ANGELONE_CLIENT_LOCAL_IP = ANGELONE_CLIENT_PUBLIC_IP = ANGELONE_MAC_ADDRESS = ""
SHOONYA_API_KEY = SHOONYA_API_SECRET = SHOONYA_REDIRECT_URL = ""
UPSTOX_APPROVED_ORDER_ACCOUNT_IDS = ANGELONE_APPROVED_ORDER_ACCOUNT_IDS = SHOONYA_APPROVED_ORDER_ACCOUNT_IDS = ""
RAZORPAY_KEY_ID = RAZORPAY_KEY_SECRET = RAZORPAY_WEBHOOK_SECRET = RAZORPAY_ACCOUNT_ID = ""
ZERODHA_AMO_ENABLED = False
WORKBENCH_QUOTE_PROVIDER = ""
ENCRYPTION_FALLBACK_KEYS = []
