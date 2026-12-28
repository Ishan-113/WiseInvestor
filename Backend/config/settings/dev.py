"""Development settings for WiseInvestor."""
from .base import *  # noqa: F401, F403
from .base import BASE_DIR, EMAIL_HOST_USER, env

DEBUG = env.bool("DJANGO_DEBUG", default=True)
# Only direct-local development requests may see a verified private research report.
V55_MATCHED_REPORT_LOCAL = env.bool("V55_MATCHED_REPORT_LOCAL", default=True)
PUBLIC_FRONTEND_BASE_URL = PUBLIC_FRONTEND_BASE_URL or "http://127.0.0.1:5173"
# Company data is restricted to one explicitly authorized local workspace.
KITE_MARKET_DATA_ORG_ID = env.int('KITE_MARKET_DATA_ORG_ID', default=0)
KITE_LOCAL_QUOTE_SESSION_FILE = BASE_DIR / ".tmp" / "kite-instrument-session"
V55_AUTO_SCAN_ENABLED = env.bool("V55_AUTO_SCAN_ENABLED", default=True)
V55_KITE_PUBLISHER_API_KEY = env.str("V55_KITE_PUBLISHER_API_KEY", default="")
# Explicit broker/provider permission for tenant customer-facing signals.
RADAR_APPROVED_LIVE_ORGANIZATIONS = env.list("RADAR_APPROVED_LIVE_ORGANIZATIONS", default=[])
# Independent, explicit local-only opt-ins. Never set as a side effect of scanner start.
V55_AUTO_REVIEW_ORGANIZATIONS = env.list("V55_AUTO_REVIEW_ORGANIZATIONS", default=[])
HYBRID_AUTO_PUBLISH_ORGANIZATIONS = env.list("HYBRID_AUTO_PUBLISH_ORGANIZATIONS", default=[])
HYBRID_ASSISTED_REVIEW_ORGANIZATIONS = env.list("HYBRID_ASSISTED_REVIEW_ORGANIZATIONS", default=[])
# Extra closures can only narrow the reviewed 2026 and 2027 NSE CM calendars.
V55_NSE_EXTRA_HOLIDAYS = env.list("V55_NSE_EXTRA_HOLIDAYS", default=[])
# No account can route orders until its assigned proxy is verified and enrolled.
ZERODHA_LOCAL_DATABASE_EGRESS = True
# Dedicated key avoids rotating or weakening the existing broker-token encryption.
ZERODHA_PROXY_ENCRYPTION_KEY = env.str("ZERODHA_PROXY_ENCRYPTION_KEY", default="")
# Opt-in for one developer-owned Kite account on a private local instance.
# Set the proxy URL using a process secret; never commit it or put it in org forms.
ZERODHA_LOCAL_EGRESS_REQUIRED = env.bool("ZERODHA_LOCAL_EGRESS_REQUIRED", default=False)
# Set only after confirming the proxy's actual outgoing IP matches Kite.
ZERODHA_LOCAL_EGRESS_VERIFIED = env.bool("ZERODHA_LOCAL_EGRESS_VERIFIED", default=False)
ZERODHA_LOCAL_EGRESS_ACCOUNT_ID = env.int("ZERODHA_LOCAL_EGRESS_ACCOUNT_ID", default=0)
ZERODHA_LOCAL_EGRESS_PUBLIC_IP = env.str("ZERODHA_LOCAL_EGRESS_PUBLIC_IP", default="")
ZERODHA_LOCAL_EGRESS_PROXY_URL = env.str("ZERODHA_LOCAL_EGRESS_PROXY_URL", default="")
# Optional operator-managed routes keyed by broker account ID. Keep URLs secret.
ZERODHA_LOCAL_EGRESS_ROUTES = env.json("ZERODHA_LOCAL_EGRESS_ROUTES", default={})
# Physical-device development requires DJANGO_ALLOWED_HOSTS to include the
# host's LAN address and runserver to bind to 0.0.0.0.
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=[
        "localhost",
        "127.0.0.1",
        "10.0.2.2",
        "0.0.0.0",
        "[::1]",
        "testserver",
    ],
)
if "10.0.2.2" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append("10.0.2.2")

CORS_ALLOW_ALL_ORIGINS = env.bool("CORS_ALLOW_ALL_ORIGINS", default=True)
CORS_ALLOWED_ORIGIN_REGEXES = env.list(
    "CORS_ALLOWED_ORIGIN_REGEXES",
    default=[
        r"^https?://localhost(:\d+)?$",
        r"^https?://127\.0\.0\.1(:\d+)?$",
    ],
)

# Allow zero-setup local development without requiring a running Redis daemon
USE_REDIS = env.bool("USE_REDIS", default=False)
if not USE_REDIS:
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
    OTP_USE_DJANGO_CACHE = env.bool("OTP_USE_DJANGO_CACHE", default=True)
    CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=True)
    CELERY_TASK_EAGER_PROPAGATES = True

# Fall back to console email backend in dev only when Gmail credentials aren't set
if not EMAIL_HOST_USER and not env("EMAIL_BACKEND", default=None):
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Allow browsing OpenAPI docs cleanly in dev
SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = [  # noqa: F405
    "rest_framework.permissions.AllowAny",
]

# Enable SessionAuthentication in local dev so browser users logged into
# /django-admin/ or /api-auth/login/ can browse & test DRF API links directly.
LOGIN_URL = "/api-auth/login/"
LOGIN_REDIRECT_URL = "/api/v1/auth/me/"
LOGOUT_REDIRECT_URL = "/api/docs/"

REST_FRAMEWORK = {  # noqa: F405
    **REST_FRAMEWORK,  # noqa: F405
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
}


# Private local account-holder Upstox pilot; one membership only, disabled by default.
UPSTOX_PERSONAL_LOCAL_DEV = True
UPSTOX_PERSONAL_PILOT_MEMBERSHIP_ID = env.int("UPSTOX_PERSONAL_PILOT_MEMBERSHIP_ID", default=0)

PAYMENT_CHECKOUT_MODE = env("PAYMENT_CHECKOUT_MODE", default="DEMO").strip().upper()
