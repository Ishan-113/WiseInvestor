"""Broker catalog, connected accounts, lifecycle events, and auth session models."""
from datetime import datetime, timezone

from django.conf import settings
from django.db import models
from django.db.models import Q

from common.utilities import decrypt_secret, encrypt_secret


class Broker(models.Model):
    """Supported broker providers configured on WiseInvestor.

    A row with ``organization=None`` is a platform-wide catalog entry. An
    organization row is a tenant-specific override of the same broker code
    (for example, a different login URL or allow-list).
    """

    class ConnectionMode(models.TextChoices):
        OAUTH = "OAUTH", "OAuth redirect"
        REDIRECT = "REDIRECT", "Broker-hosted redirect"
        CREDENTIALS = "CREDENTIALS", "Credential exchange"
        DEMO = "DEMO", "Simulated / demo"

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
    tagline = models.CharField(max_length=200, blank=True, default="")
    description = models.TextField(blank=True, default="")
    logo_url = models.URLField(max_length=500, blank=True, default="")
    docs_url = models.URLField(max_length=500, blank=True, default="")
    api_base_url = models.URLField(max_length=500, blank=True, default="")
    login_url = models.URLField(max_length=500, blank=True, default="")
    connection_mode = models.CharField(
        max_length=20,
        choices=ConnectionMode.choices,
        default=ConnectionMode.OAUTH,
    )
    supported_exchanges = models.JSONField(default=list, blank=True)
    supported_products = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    is_public = models.BooleanField(default=True)
    supports_orders = models.BooleanField(default=True)
    supports_quotes = models.BooleanField(default=True)
    supports_websocket = models.BooleanField(default=False)
    supports_funds = models.BooleanField(default=True)
    supports_holdings = models.BooleanField(default=True)
    supports_positions = models.BooleanField(default=True)
    display_order = models.PositiveIntegerField(default=100)
    configuration = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "brokers"
        ordering = ["display_order", "broker_name", "id"]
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
        indexes = [
            models.Index(fields=["is_active", "display_order"], name="idx_broker_active_order"),
        ]

    def __str__(self) -> str:
        return f"{self.broker_name} ({self.broker_code})"

    @property
    def effective_connection_mode(self) -> str:
        # Legacy mock catalog rows may still be marked as hosted OAuth.
        if self.broker_code.strip().upper() == "MOCK":
            return self.ConnectionMode.DEMO
        return self.connection_mode

    def get_effective_connection_mode_display(self) -> str:
        mode = self.effective_connection_mode
        return dict(self.ConnectionMode.choices).get(mode, mode)

    @property
    def adapter_ready(self) -> bool:
        from integrations.brokers.factory import BrokerAdapterFactory

        return BrokerAdapterFactory.is_registered(self.broker_code)

    @property
    def is_configured(self) -> bool:
        from integrations.brokers.factory import BrokerAdapterFactory

        if not self.adapter_ready:
            return False
        adapter_cls = BrokerAdapterFactory.get_adapter_class(self.broker_code)
        return bool(adapter_cls.is_configured(self.configuration))

    @property
    def is_available_for_connection(self) -> bool:
        return bool(self.is_active and self.adapter_ready and self.is_configured)

    @property
    def effective_capabilities(self) -> dict[str, bool]:
        """Intersect persisted catalog flags with adapter-enforced capabilities."""
        from integrations.brokers.factory import BrokerAdapterFactory

        if not self.adapter_ready:
            return {
                "orders": self.supports_orders,
                "quotes": self.supports_quotes,
                "websocket": self.supports_websocket,
                "funds": self.supports_funds,
                "holdings": self.supports_holdings,
                "positions": self.supports_positions,
            }
        caps = BrokerAdapterFactory.get_adapter_class(self.broker_code).get_capabilities(
            self.configuration
        )
        return {
            "orders": bool(self.supports_orders and caps.orders),
            "quotes": bool(self.supports_quotes and caps.quotes),
            "websocket": bool(self.supports_websocket and caps.websocket),
            "funds": bool(self.supports_funds and caps.funds),
            "holdings": bool(self.supports_holdings and caps.holdings),
            "positions": bool(self.supports_positions and caps.positions),
        }

    def get_setup_schema(self) -> list[dict]:
        """Return safe field descriptors for dynamic broker setup forms.

        Descriptors may describe sensitive inputs (via `field_type="password"`
        or sensitive key names) so the UI renders masked fields, while actual
        default values and raw server configuration secrets are never exposed.
        """
        sensitive_tokens = (
            "secret",
            "password",
            "pin",
            "totp",
            "token",
            "api_key",
        )
        configured = (
            self.configuration.get("setup_fields")
            if isinstance(self.configuration, dict)
            else None
        )
        if isinstance(configured, list) and configured:
            sanitized = []
            allowed_types = {"text", "password", "url"}
            for raw in configured:
                if not isinstance(raw, dict):
                    continue
                key = str(raw.get("key") or "").strip()
                if not key:
                    continue
                raw_type = str(raw.get("field_type") or "text").strip().lower()
                field_type = raw_type if raw_type in allowed_types else "text"
                is_sensitive = (
                    bool(raw.get("is_sensitive", False))
                    or field_type == "password"
                    or any(tok in key.lower() for tok in sensitive_tokens)
                )
                sanitized.append(
                    {
                        "key": key,
                        "label": str(raw.get("label") or key.replace("_", " ").title()),
                        "field_type": field_type,
                        "is_sensitive": is_sensitive,
                        "required": bool(raw.get("required", False)),
                        "placeholder": str(raw.get("placeholder") or ""),
                        "help_text": str(raw.get("help_text") or ""),
                        "default_value": (
                            ""
                            if is_sensitive
                            else str(raw.get("default_value") or "")
                        ),
                    }
                )
            if sanitized:
                return sanitized

        client_id_label = {
            self.ConnectionMode.DEMO: "Sandbox Client ID",
            self.ConnectionMode.OAUTH: f"{self.broker_name} Client ID",
            self.ConnectionMode.REDIRECT: "Broker Client Code / UCC",
            self.ConnectionMode.CREDENTIALS: f"{self.broker_name} Client ID",
        }.get(self.effective_connection_mode, f"{self.broker_name} Client ID")

        client_id_help = (
            "Optional identifier used to separate multiple sandbox accounts."
            if self.effective_connection_mode == self.ConnectionMode.DEMO
            else "Optional UCC / client ID hint; verified with the broker on callback."
        )

        return [
            {
                "key": "account_alias",
                "label": "Account Alias",
                "field_type": "text",
                "is_sensitive": False,
                "required": False,
                "placeholder": "e.g. Primary Equity, Family Account",
                "help_text": "Friendly display name when linking multiple broker accounts.",
                "default_value": "",
            },
            {
                "key": "broker_client_id",
                "label": client_id_label,
                "field_type": "text",
                "is_sensitive": False,
                "required": False,
                "placeholder": "Optional client ID / UCC",
                "help_text": client_id_help,
                "default_value": "",
            },
        ]


class UserBrokerAccount(models.Model):
    """A user's linked broker account and its lifecycle state.

    Security: tokens are stored envelope-encrypted. Plain-text PINs, passwords,
    TOTP secrets, and API secrets must never be stored here. ``last_error`` and
    event details must not contain credentials or raw provider payloads.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Connection pending"
        CONNECTED = "CONNECTED", "Connected"
        RECONNECT_REQUIRED = "RECONNECT_REQUIRED", "Reconnect required"
        DISCONNECTED = "DISCONNECTED", "Disconnected"
        ERROR = "ERROR", "Connection error"

    class SyncStatus(models.TextChoices):
        NEVER = "NEVER", "Never synced"
        OK = "OK", "Synced successfully"
        FAILED = "FAILED", "Sync failed"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="broker_accounts",
    )
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="broker_accounts",
    )
    broker = models.ForeignKey(
        Broker,
        on_delete=models.PROTECT,
        related_name="user_accounts",
    )
    broker_client_id = models.CharField(max_length=100)
    account_alias = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.PENDING,
    )
    status_changed_at = models.DateTimeField(null=True, blank=True)
    api_key_encrypted = models.TextField(blank=True, default="")
    api_secret_encrypted = models.TextField(blank=True, default="")
    credential_version = models.PositiveIntegerField(default=0)
    credentials_configured_at = models.DateTimeField(null=True, blank=True)
    access_token_encrypted = models.TextField(blank=True, default="")
    refresh_token_encrypted = models.TextField(blank=True, default="")
    token_expiry = models.DateTimeField(null=True, blank=True)
    is_connected = models.BooleanField(default=False)
    is_primary = models.BooleanField(default=False)
    sync_enabled = models.BooleanField(default=True)
    last_sync_status = models.CharField(
        max_length=16,
        choices=SyncStatus.choices,
        default=SyncStatus.NEVER,
    )
    last_sync_error = models.TextField(blank=True, default="")
    last_error = models.TextField(blank=True, default="")
    last_error_code = models.CharField(max_length=64, blank=True, default="")
    last_authenticated_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    disconnected_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_broker_accounts"
        ordering = ["-is_primary", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "broker", "broker_client_id"],
                name="uq_user_broker_client",
            )
        ]
        indexes = [
            models.Index(fields=["user", "is_connected"], name="idx_uba_user_connected"),
            models.Index(fields=["user", "status"], name="idx_uba_user_status"),
            models.Index(fields=["organization", "status"], name="idx_uba_org_status"),
        ]

    def __str__(self) -> str:
        label = self.account_alias or self.broker_client_id
        return f"{self.user.email} - {self.broker.broker_code} ({label})"

    @property
    def is_token_expired(self) -> bool:
        if self.token_expiry is None:
            return False
        expiry = self.token_expiry
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        return expiry <= datetime.now(timezone.utc)

    @property
    def is_usable(self) -> bool:
        """True only when the linked session can be used for orders/sync."""
        return bool(
            self.is_connected
            and self.status == self.Status.CONNECTED
            and not self.is_token_expired
        )

    def matches_connected_session(self, snapshot) -> bool:
        return (
            self.is_connected
            and self.status == self.Status.CONNECTED
            and self.access_token_encrypted == snapshot.access_token_encrypted
            and self.last_authenticated_at == snapshot.last_authenticated_at
            and self.credential_version == snapshot.credential_version
        )

    REMOVED_CONNECTION_KEY = "removed_from_connections"

    @property
    def is_removed_from_connections(self) -> bool:
        return (
            self.status == self.Status.DISCONNECTED
            and (self.metadata or {}).get(self.REMOVED_CONNECTION_KEY) is True
        )

    @property
    def has_credentials(self) -> bool:
        """True when per-account API key and secret have been saved."""
        return bool(self.api_key_encrypted and self.api_secret_encrypted)

    @property
    def masked_api_key(self) -> str:
        """Return a safely masked API key for display; never returns the full key or secret."""
        if not self.api_key_encrypted:
            return ""
        try:
            key = self.get_api_key().strip()
        except Exception:
            return "****"
        if not key:
            return ""
        if len(key) <= 4:
            return "****"
        if len(key) <= 8:
            return f"{key[:1]}****{key[-1:]}"
        return f"{key[:3]}****{key[-3:]}"

    def set_encrypted_credentials(self, *, api_key: str, api_secret: str) -> None:
        cleaned_key = (api_key or "").strip()
        cleaned_secret = (api_secret or "").strip()
        if not cleaned_key or any(ch.isspace() for ch in cleaned_key):
            raise ValueError("API key must be non-empty and contain no whitespace.")
        if not cleaned_secret or any(ch.isspace() for ch in cleaned_secret):
            raise ValueError("API secret must be non-empty and contain no whitespace.")
        now = datetime.now(timezone.utc)
        self.api_key_encrypted = encrypt_secret(cleaned_key)
        self.api_secret_encrypted = encrypt_secret(cleaned_secret)
        self.credential_version = (self.credential_version or 0) + 1
        self.credentials_configured_at = now
        self._invalidate_tokens_for_credential_rotation(now=now)

    def update_encrypted_credentials(
        self, *, api_key: str = "", api_secret: str = ""
    ) -> bool:
        """Save or selectively replace API key/secret; blank inputs preserve saved values.

        Returns True when stored credentials changed (requiring fresh OAuth login),
        or False when existing saved credentials were preserved unchanged.
        """
        cleaned_key = (api_key or "").strip()
        cleaned_secret = (api_secret or "").strip()
        if cleaned_key and any(ch.isspace() for ch in cleaned_key):
            raise ValueError("API key must not contain whitespace.")
        if cleaned_secret and any(ch.isspace() for ch in cleaned_secret):
            raise ValueError("API secret must not contain whitespace.")

        if not self.has_credentials:
            self.set_encrypted_credentials(
                api_key=cleaned_key, api_secret=cleaned_secret
            )
            return True

        if not cleaned_key and not cleaned_secret:
            return False

        now = datetime.now(timezone.utc)
        if cleaned_key:
            self.api_key_encrypted = encrypt_secret(cleaned_key)
        if cleaned_secret:
            self.api_secret_encrypted = encrypt_secret(cleaned_secret)
        self.credential_version = (self.credential_version or 0) + 1
        self.credentials_configured_at = now
        self._invalidate_tokens_for_credential_rotation(now=now)
        return True

    def _invalidate_tokens_for_credential_rotation(self, *, now: datetime) -> None:
        if (
            self.access_token_encrypted
            or self.refresh_token_encrypted
            or self.is_connected
            or self.status != self.Status.PENDING
        ):
            self.clear_tokens()
            self.token_expiry = None
            self.is_connected = False
            self.status = self.Status.PENDING
            self.status_changed_at = now
            self.last_error = ""
            self.last_error_code = ""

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

    def mark_pending(self) -> None:
        self.status = self.Status.PENDING
        self.status_changed_at = datetime.now(timezone.utc)
        self.last_error = ""
        self.last_error_code = ""

    def mark_connected(
        self,
        *,
        access_token: str,
        refresh_token: str | None,
        expires_at: datetime | None,
        account_alias: str | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        self.set_encrypted_tokens(
            access_token=access_token, refresh_token=refresh_token
        )
        self.token_expiry = expires_at
        self.is_connected = True
        self.status = self.Status.CONNECTED
        self.status_changed_at = now
        self.last_authenticated_at = now
        self.last_sync_at = now
        self.disconnected_at = None
        if self.REMOVED_CONNECTION_KEY in (self.metadata or {}):
            self.metadata = dict(self.metadata)
            self.metadata.pop(self.REMOVED_CONNECTION_KEY)
        self.last_error = ""
        self.last_error_code = ""
        if account_alias:
            self.account_alias = account_alias

    def mark_reconnect_required(self, *, reason: str = "", code: str = "") -> None:
        self.is_connected = True
        self.status = self.Status.RECONNECT_REQUIRED
        self.status_changed_at = datetime.now(timezone.utc)
        self.last_error = reason
        self.last_error_code = code

    def mark_disconnected(self) -> None:
        now = datetime.now(timezone.utc)
        self.clear_tokens()
        self.is_connected = False
        self.is_primary = False
        self.status = self.Status.DISCONNECTED
        self.status_changed_at = now
        self.disconnected_at = now
        self.sync_enabled = False
        self.last_error = ""
        self.last_error_code = ""

    def mark_error(self, *, reason: str, code: str = "") -> None:
        self.status = self.Status.ERROR
        self.status_changed_at = datetime.now(timezone.utc)
        self.last_error = reason
        self.last_error_code = code

    def mark_sync_success(self, when: datetime | None = None) -> None:
        self.last_sync_at = when or datetime.now(timezone.utc)
        self.last_sync_status = self.SyncStatus.OK
        self.last_sync_error = ""

    def mark_sync_failure(self, *, reason: str) -> None:
        self.last_sync_status = self.SyncStatus.FAILED
        self.last_sync_error = reason

    def refresh_status(self) -> bool:
        """Move an expired connected session to RECONNECT_REQUIRED.

        Returns True when the in-memory instance changed and needs saving.
        """
        if self.status == self.Status.CONNECTED and self.is_token_expired:
            self.mark_reconnect_required(
                reason="Broker session expired. Reconnect to continue.",
                code="BROKER_SESSION_EXPIRED",
            )
            return True
        return False

    def get_api_key(self) -> str:
        if not self.api_key_encrypted:
            return ""
        return decrypt_secret(self.api_key_encrypted)

    def get_api_secret(self) -> str:
        if not self.api_secret_encrypted:
            return ""
        return decrypt_secret(self.api_secret_encrypted)

    def get_access_token(self) -> str:
        if not self.access_token_encrypted:
            return ""
        return decrypt_secret(self.access_token_encrypted)

    def get_refresh_token(self) -> str:
        if not self.refresh_token_encrypted:
            return ""
        return decrypt_secret(self.refresh_token_encrypted)


class BrokerConnectionEvent(models.Model):
    """Append-only audit trail for broker connection lifecycle actions."""

    class EventType(models.TextChoices):
        CONNECTION_INITIATED = "CONNECTION_INITIATED", "Connection initiated"
        CALLBACK_SUCCEEDED = "CALLBACK_SUCCEEDED", "Callback succeeded"
        CALLBACK_FAILED = "CALLBACK_FAILED", "Callback failed"
        ACCOUNT_CONNECTED = "ACCOUNT_CONNECTED", "Account connected"
        ACCOUNT_RECONNECTED = "ACCOUNT_RECONNECTED", "Account reconnected"
        ACCOUNT_DISCONNECTED = "ACCOUNT_DISCONNECTED", "Account disconnected"
        STATUS_CHANGED = "STATUS_CHANGED", "Status changed"
        ACCOUNT_SYNCED = "ACCOUNT_SYNCED", "Account synced"
        SYNC_FAILED = "SYNC_FAILED", "Sync failed"
        SETTINGS_UPDATED = "SETTINGS_UPDATED", "Settings updated"
        CREDENTIALS_UPDATED = "CREDENTIALS_UPDATED", "Credentials updated"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="broker_connection_events",
    )
    user_broker_account = models.ForeignKey(
        UserBrokerAccount,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="events",
    )
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="broker_connection_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="broker_connection_events_acted",
    )
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    detail = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "broker_connection_events"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["user_broker_account", "created_at"],
                name="idx_bce_account_created",
            ),
            models.Index(
                fields=["user", "created_at"], name="idx_bce_user_created"
            ),
        ]

    def __str__(self) -> str:
        return f"BrokerConnectionEvent<{self.event_type}:{self.user_broker_account_id}>"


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
