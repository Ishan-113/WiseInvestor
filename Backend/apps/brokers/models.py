"""Broker, encrypted UserBrokerAccount, and BrokerAuthSession models."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from common.utilities import decrypt_secret, encrypt_secret


class Broker(models.Model):
    """Supported broker providers configured on WiseInvestor."""

    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="brokers",
    )
    broker_code = models.CharField(max_length=32)
    broker_name = models.CharField(max_length=120)
    api_base_url = models.URLField(max_length=500, blank=True, default="")
    login_url = models.URLField(max_length=500, blank=True, default="")
    is_active = models.BooleanField(default=True)
    supports_orders = models.BooleanField(default=True)
    supports_quotes = models.BooleanField(default=True)
    supports_websocket = models.BooleanField(default=False)
    configuration = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "brokers"
        ordering = ["broker_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "broker_code"],
                condition=Q(organization__isnull=False),
                name="uq_broker_org_code",
            ),
            models.UniqueConstraint(
                fields=["broker_code"],
                condition=Q(organization__isnull=True),
                name="uq_broker_global_code",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.broker_name} ({self.broker_code})"


class UserBrokerAccount(models.Model):
    """
    A user's connected broker account.
    Security: Tokens are stored envelope-encrypted; never store plain-text PINs,
    passwords, TOTP secrets, or API secrets.
    """

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="broker_accounts",
    )
    broker = models.ForeignKey(
        Broker,
        on_delete=models.PROTECT,
        related_name="user_accounts",
    )
    broker_client_id = models.CharField(max_length=100)
    account_alias = models.CharField(max_length=100, blank=True, default="")
    access_token_encrypted = models.TextField(blank=True, default="")
    refresh_token_encrypted = models.TextField(blank=True, default="")
    token_expiry = models.DateTimeField(null=True, blank=True)
    is_connected = models.BooleanField(default=False)
    last_authenticated_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_broker_accounts"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "broker", "broker_client_id"],
                name="uq_user_broker_client",
            )
        ]
        indexes = [
            models.Index(fields=["user", "is_connected"], name="idx_uba_user_connected"),
        ]

    def __str__(self) -> str:
        label = self.account_alias or self.broker_client_id
        return f"{self.user.email} - {self.broker.broker_code} ({label})"

    def set_encrypted_tokens(
        self, *, access_token: str, refresh_token: str | None = None
    ) -> None:
        self.access_token_encrypted = encrypt_secret(access_token)
        self.refresh_token_encrypted = (
            encrypt_secret(refresh_token) if refresh_token else ""
        )

    def clear_tokens(self) -> None:
        self.access_token_encrypted = ""
        self.refresh_token_encrypted = ""
        self.is_connected = False

    def get_access_token(self) -> str:
        if not self.access_token_encrypted:
            return ""
        return decrypt_secret(self.access_token_encrypted)

    def get_refresh_token(self) -> str:
        if not self.refresh_token_encrypted:
            return ""
        return decrypt_secret(self.refresh_token_encrypted)


class BrokerAuthSession(models.Model):
    """Audit and lifecycle tracking of broker authentication sessions."""

    class AuthStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        AUTHENTICATED = "AUTHENTICATED", "Authenticated"
        EXPIRED = "EXPIRED", "Expired"
        FAILED = "FAILED", "Failed"

    id = models.BigAutoField(primary_key=True)
    user_broker_account = models.ForeignKey(
        UserBrokerAccount,
        on_delete=models.CASCADE,
        related_name="auth_sessions",
    )
    session_date = models.DateField()
    authentication_status = models.CharField(
        max_length=20,
        choices=AuthStatus.choices,
        default=AuthStatus.PENDING,
    )
    token_reference = models.CharField(max_length=128, blank=True, default="")
    expires_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "broker_auth_sessions"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["user_broker_account", "session_date"],
                name="idx_bas_account_date",
            )
        ]

    def __str__(self) -> str:
        return f"BrokerAuthSession<{self.user_broker_account_id}:{self.authentication_status}>"
