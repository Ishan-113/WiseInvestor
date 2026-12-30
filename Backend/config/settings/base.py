"""
Base Django settings for Intuvane.

All environment-specific overrides belong in config/settings/dev.py or
config/settings/prod.py.
"""
from datetime import timedelta
import os
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, []),
    CORS_ALLOWED_ORIGINS=(list, []),
    CSRF_TRUSTED_ORIGINS=(list, []),
    DB_CONN_MAX_AGE=(int, 60),
    JWT_ACCESS_TOKEN_LIFETIME_MINUTES=(int, 15),
    JWT_REFRESH_TOKEN_LIFETIME_DAYS=(int, 7),
    EMAIL_PORT=(int, 587),
    EMAIL_USE_TLS=(bool, True),
    EMAIL_USE_SSL=(bool, False),
    EMAIL_TIMEOUT=(int, 15),
    OTP_LENGTH=(int, 6),
    OTP_EXPIRY_SECONDS=(int, 300),
    OTP_MAX_ATTEMPTS=(int, 5),
    OTP_RESEND_COOLDOWN_SECONDS=(int, 60),
    FEATURE_AUTOMATED_EXECUTION_ENABLED=(bool, False),
    MOCK_BROKER_ENABLED=(bool, True),
    BROKER_DEFAULT_MAX_ACCOUNTS=(int, 9999),
    BROKER_AUTH_STATE_TTL_SECONDS=(int, 600),
    BROKER_ALLOW_STATELESS_CALLBACK=(bool, False),
    CELERY_TASK_ALWAYS_EAGER=(bool, False),
)

env_file = BASE_DIR / ".env"
# The isolated test settings must never import a developer's local credentials.
# Development and production retain their existing environment loading behavior.
if env_file.exists() and os.environ.get("DJANGO_SETTINGS_MODULE") != "config.settings.test":
    environ.Env.read_env(str(env_file))

SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default="insecure-dev-only-secret-key-change-before-production",
)
DEBUG = env.bool("DJANGO_DEBUG", default=False)
HYBRID_TRADE_REVIEW_ENABLED = env.bool("HYBRID_TRADE_REVIEW_ENABLED", default=False)
HYBRID_OWNER_PREVIEW_ENABLED = env.bool("HYBRID_OWNER_PREVIEW_ENABLED", default=False)
HYBRID_OWNER_PREVIEW_ALLOWLIST = env.list("HYBRID_OWNER_PREVIEW_ALLOWLIST", default=[])
HYBRID_LATE_ENTRY_RESEARCH_ENABLED = env.bool("HYBRID_LATE_ENTRY_RESEARCH_ENABLED", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])

# ------------------------------------------------------------------------------
# Application Definition
# ------------------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
    "drf_spectacular",
    "channels",
    "django_celery_beat",
]

# Enable apps incrementally as each domain batch is added.
LOCAL_APPS = [
    "apps.accounts",
    "apps.organizations",
    "apps.users",
    "apps.brokers",
    "apps.instruments",
    "apps.marketdata",
    "apps.recommendations",
    "apps.executions",
    "apps.orders",
    "apps.portfolio",
    "apps.analytics",
    "apps.subscriptions",
    "apps.payments",
    "apps.notifications",
    "apps.research",
    "apps.reports",
    "apps.audit",
    "apps.configuration",
    "apps.information",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["apps.accounts.backends.TenantIdentityBackend"]
# Non-unique email is deliberate: the backend resolves organization + email.
SILENCED_SYSTEM_CHECKS = ["auth.W004"]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "common.middleware.RequestCorrelationMiddleware",
    "common.middleware.NativeAdminTimeZoneMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "common.portal_login_throttle.PortalLoginThrottleMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ------------------------------------------------------------------------------
# Native HTML login POST protection (DRF throttles do not cover these routes).
PORTAL_LOGIN_ATTEMPTS = env.int("PORTAL_LOGIN_ATTEMPTS", default=10)
PORTAL_LOGIN_WINDOW_SECONDS = env.int("PORTAL_LOGIN_WINDOW_SECONDS", default=60)
# Opt-in only for verified direct clients; do not interpret arbitrary X-Forwarded-For.
PORTAL_LOGIN_DIRECT_PEER_ATTEMPTS = env.int("PORTAL_LOGIN_DIRECT_PEER_ATTEMPTS", default=0)

# Database (SQLite by default for local ease; PostgreSQL via DATABASE_URL or DB_ENGINE=postgresql)
# ------------------------------------------------------------------------------
DB_ENGINE = env("DB_ENGINE", default="sqlite3").lower()

if env("DATABASE_URL", default=None):
    DATABASES = {
        "default": env.db("DATABASE_URL"),
    }
    DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
elif DB_ENGINE in ("postgres", "postgresql"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", default="wiseinvestor"),
            "USER": env("POSTGRES_USER", default="wiseinvestor_user"),
            "PASSWORD": env("POSTGRES_PASSWORD", default=""),
            "HOST": env("POSTGRES_HOST", default="localhost"),
            "PORT": env("POSTGRES_PORT", default="5432"),
            "CONN_MAX_AGE": env.int("DB_CONN_MAX_AGE", default=60),
            "OPTIONS": {
                "options": "-c timezone=UTC",
            },
        }
    }
else:
    sqlite_path = env("SQLITE_PATH", default=str(BASE_DIR / "db.sqlite3"))
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": sqlite_path,
            "OPTIONS": {
                "timeout": 20,
            },
        }
    }

# Explicit transaction control per service rather than wrapping every HTTP view
DATABASES["default"]["ATOMIC_REQUESTS"] = False

# ------------------------------------------------------------------------------
# Redis Cache & Channels
# ------------------------------------------------------------------------------
REDIS_URL = env("REDIS_URL", default="redis://localhost:6379/0")
CACHE_REDIS_URL = env("CACHE_REDIS_URL", default="redis://localhost:6379/1")
CHANNEL_LAYERS_REDIS_URL = env(
    "CHANNEL_LAYERS_REDIS_URL", default="redis://localhost:6379/2"
)

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": CACHE_REDIS_URL,
        "KEY_PREFIX": "wiseinvestor",
    }
}

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [CHANNEL_LAYERS_REDIS_URL],
        },
    },
}

# ------------------------------------------------------------------------------
# Password Validation & Internationalization
# ------------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "apps.accounts.password_validators.CurrentPasswordReuseValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Canonical scheme+host used when building external tenant portal URLs (e.g. https://app.wiseinvestor.in)
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL", default="").strip().rstrip("/")
# Investor-facing site origin (can differ from Django portal origin).
PUBLIC_FRONTEND_BASE_URL = env("PUBLIC_FRONTEND_BASE_URL", default="").strip().rstrip("/")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ------------------------------------------------------------------------------
# CORS & CSRF
# ------------------------------------------------------------------------------
CSRF_FAILURE_VIEW = "apps.organizations.portal_utils.csrf_failure_view"
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
CORS_ALLOW_HEADERS = [
    "accept",
    "authorization",
    "content-type",
    "origin",
    "user-agent",
    "x-csrftoken",
    "x-requested-with",
    "x-request-id",
    "x-organization-id",
    "x-organization-slug",
    "idempotency-key",
]
CORS_EXPOSE_HEADERS = ["X-Request-ID"]

# ------------------------------------------------------------------------------
# Django REST Framework & JWT
# ------------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_PAGINATION_CLASS": "common.pagination.StandardPageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "common.exceptions.custom_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "300/min",
        "auth_login": "10/min",
        "auth_register": "10/min",
        "otp_request": "5/min",
        "otp_verify": "10/min",
        "otp_delivery_status": "60/min",
        "auth_google": "20/min",
        "order_execute": "30/min",
    },
    "DATETIME_FORMAT": "%Y-%m-%dT%H:%M:%S.%fZ",
    "COERCE_DECIMAL_TO_STRING": True,
}

SIMPLE_JWT = {
    "AUTH_TOKEN_CLASSES": ("apps.accounts.session_tokens.SessionAccessToken",),
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=env.int("JWT_ACCESS_TOKEN_LIFETIME_MINUTES", default=15)
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=env.int("JWT_REFRESH_TOKEN_LIFETIME_DAYS", default=7)
    ),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

SPECTACULAR_SETTINGS = {
    "ENUM_NAME_OVERRIDES": {
        "PaidTierEnum": ["SILVER", "GOLD", "PLATINUM"],
        "RecommendationStatusEnum": "apps.recommendations.models.Recommendation.Status",
        "RecommendationVisibilityEnum": "apps.recommendations.models.Recommendation.Visibility",
        "ArticleStatusEnum": "apps.research.models.ResearchArticle.Status",
        "ArticleVisibilityEnum": "apps.research.models.ResearchArticle.Visibility",
    },
    "TITLE": "Intuvane API",
    "DESCRIPTION": (
        "Multi-broker stock trading recommendation, execution, and portfolio analytics platform."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "SECURITY": [{"BearerAuth": []}],
    "APPEND_COMPONENTS": {
        "securitySchemes": {
            "BearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",
            }
        }
    },
}

# ------------------------------------------------------------------------------
# Email / Gmail SMTP
# ------------------------------------------------------------------------------
EMAIL_BACKEND = env(
    "EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend"
).strip()
EMAIL_HOST = env("EMAIL_HOST", default="smtp.gmail.com").strip()
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="").strip()
_raw_email_password = env("EMAIL_HOST_PASSWORD", default="")
# Google App Passwords are displayed in 4-char space-separated groups; strip spaces for Gmail SMTP.
EMAIL_HOST_PASSWORD = (
    _raw_email_password.strip().replace(" ", "")
    if EMAIL_HOST == "smtp.gmail.com"
    else _raw_email_password
)
DEFAULT_FROM_EMAIL = (
    env(
        "DEFAULT_FROM_EMAIL",
        default=EMAIL_HOST_USER or "Intuvane <noreply@wiseinvestor.in>",
    ).strip()
    or EMAIL_HOST_USER
    or "Intuvane <noreply@wiseinvestor.in>"
)
# Keep the configured sender address; update only the legacy display name.
if DEFAULT_FROM_EMAIL.startswith("WiseInvestor <"):
    DEFAULT_FROM_EMAIL = "Intuvane" + DEFAULT_FROM_EMAIL[len("WiseInvestor"):]
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=15)

# ------------------------------------------------------------------------------
# Google OAuth2 & OTP Configuration
# ------------------------------------------------------------------------------
GOOGLE_OAUTH_CLIENT_IDS = env.list("GOOGLE_OAUTH_CLIENT_IDS", default=[])

OTP_LENGTH = env.int("OTP_LENGTH", default=6)
OTP_EXPIRY_SECONDS = env.int("OTP_EXPIRY_SECONDS", default=300)
OTP_MAX_ATTEMPTS = env.int("OTP_MAX_ATTEMPTS", default=5)
OTP_RESEND_COOLDOWN_SECONDS = env.int("OTP_RESEND_COOLDOWN_SECONDS", default=60)
OTP_USE_DJANGO_CACHE = False

# ------------------------------------------------------------------------------
# Envelope Encryption & Feature Flags
# ------------------------------------------------------------------------------
ENCRYPTION_MASTER_KEY = env("ENCRYPTION_MASTER_KEY", default="")
ENCRYPTION_FALLBACK_KEYS = env.list("ENCRYPTION_FALLBACK_KEYS", default=[])

FEATURE_FLAGS = {
    # Keep AUTOMATED execution disabled until legal/regulatory/broker sign-off.
    "AUTOMATED_EXECUTION_ENABLED": env.bool(
        "FEATURE_AUTOMATED_EXECUTION_ENABLED", default=False
    ),
    "MOCK_BROKER_ENABLED": env.bool("MOCK_BROKER_ENABLED", default=True),
}

# ------------------------------------------------------------------------------
# Broker Provider Configurations (Server-Side Only)
# ------------------------------------------------------------------------------
# Dedicated read-only instrument import configuration.
INSTRUMENT_API_KEY = env("INSTRUMENT_API_KEY", default="").strip()
INSTRUMENT_API_SECRET = env("INSTRUMENT_API_SECRET", default="").strip()
WORKBENCH_QUOTE_PROVIDER = env("WORKBENCH_QUOTE_PROVIDER", default="").strip()

ZERODHA_AMO_ENABLED = env.bool("ZERODHA_AMO_ENABLED", default=False)
ZERODHA_API_KEY = env("ZERODHA_API_KEY", default="").strip()
ZERODHA_API_SECRET = env("ZERODHA_API_SECRET", default="").strip()
ZERODHA_REDIRECT_URL = env("ZERODHA_REDIRECT_URL", default="").strip()
ZERODHA_API_BASE_URL = (
    env("ZERODHA_API_BASE_URL", default="https://api.kite.trade").strip().rstrip("/")
)
ZERODHA_LOGIN_URL = env(
    "ZERODHA_LOGIN_URL", default="https://kite.zerodha.com/connect/login"
).strip()
ZERODHA_TIMEOUT_SECONDS = env.float("ZERODHA_TIMEOUT_SECONDS", default=10.0)
ZERODHA_RATE_LIMIT_RPS = env.int("ZERODHA_RATE_LIMIT_RPS", default=10)

UPSTOX_API_KEY = env("UPSTOX_API_KEY", default="")
UPSTOX_API_SECRET = env("UPSTOX_API_SECRET", default="")
UPSTOX_REDIRECT_URL = env("UPSTOX_REDIRECT_URL", default="")
UPSTOX_APPROVED_ORDER_ACCOUNT_IDS = env("UPSTOX_APPROVED_ORDER_ACCOUNT_IDS", default="")
ANGELONE_API_KEY = env("ANGELONE_API_KEY", default="")
ANGELONE_REDIRECT_URL = env("ANGELONE_REDIRECT_URL", default="")
ANGELONE_CLIENT_LOCAL_IP = env("ANGELONE_CLIENT_LOCAL_IP", default="")
ANGELONE_CLIENT_PUBLIC_IP = env("ANGELONE_CLIENT_PUBLIC_IP", default="")
ANGELONE_MAC_ADDRESS = env("ANGELONE_MAC_ADDRESS", default="")
ANGELONE_APPROVED_ORDER_ACCOUNT_IDS = env("ANGELONE_APPROVED_ORDER_ACCOUNT_IDS", default="")

SHOONYA_API_KEY = env("SHOONYA_API_KEY", default="")
SHOONYA_API_SECRET = env("SHOONYA_API_SECRET", default="")
SHOONYA_REDIRECT_URL = env("SHOONYA_REDIRECT_URL", default="")
SHOONYA_APPROVED_ORDER_ACCOUNT_IDS = env("SHOONYA_APPROVED_ORDER_ACCOUNT_IDS", default="")

DHAN_API_BASE_URL = (
    env("DHAN_API_BASE_URL", default="https://api.dhan.co").strip().rstrip("/")
)
DHAN_LOGIN_URL = env("DHAN_LOGIN_URL", default="https://auth.dhan.co").strip()
DHAN_TIMEOUT_SECONDS = env.float("DHAN_TIMEOUT_SECONDS", default=10.0)
DHAN_RATE_LIMIT_RPS = env.int("DHAN_RATE_LIMIT_RPS", default=10)

# ------------------------------------------------------------------------------
# Celery Configuration
# ------------------------------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/3")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://localhost:6379/4")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "UTC"
CELERY_ENABLE_UTC = True
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"

# ------------------------------------------------------------------------------
# Logging
# ------------------------------------------------------------------------------
LOG_LEVEL = env("LOG_LEVEL", default="INFO")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_correlation": {
            "()": "common.middleware.RequestCorrelationLogFilter",
        },
        "sensitive_data": {
            "()": "common.middleware.SensitiveDataLogFilter",
        },
    },
    "formatters": {
        "verbose": {
            "format": (
                "%(asctime)s [%(levelname)s] [req=%(request_id)s] "
                "%(name)s:%(lineno)d - %(message)s"
            ),
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["request_correlation", "sensitive_data"],
            "formatter": "verbose",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "django.server": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "apps": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "celery": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}

# Subscription checkout: fail closed until the merchant has configured the gateway.
PAYMENT_CHECKOUT_MODE = env("PAYMENT_CHECKOUT_MODE", default="DISABLED").strip().upper()
MANUAL_QR_OWNERS = env.list("MANUAL_QR_OWNERS", default=[])
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", default="")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", default="")
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", default="")
RAZORPAY_ACCOUNT_ID = env("RAZORPAY_ACCOUNT_ID", default="")
