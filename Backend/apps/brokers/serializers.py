"""Serializers for the broker catalog, connected accounts, and audit events."""
import re

from rest_framework import serializers

from django.conf import settings

from apps.brokers.account_capabilities import account_capabilities
from integrations.brokers.hosted_login import UpstoxBrokerAdapter
from integrations.brokers.upstox_personal import REDIRECT as UPSTOX_PERSONAL_REDIRECT, is_personal_upstox
from integrations.brokers.zerodha_order_egress import assigned_egress_endpoint, route_is_enforced
from apps.brokers.models import (
    Broker,
    BrokerAuthSession,
    BrokerConnectionEvent,
    UserBrokerAccount,
)


class BrokerSerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )
    connection_mode = serializers.CharField(
        source="effective_connection_mode", read_only=True
    )
    connection_mode_label = serializers.CharField(
        source="get_effective_connection_mode_display", read_only=True
    )
    adapter_ready = serializers.BooleanField(read_only=True)
    is_configured = serializers.BooleanField(read_only=True)
    is_available_for_connection = serializers.BooleanField(read_only=True)
    supports_orders = serializers.SerializerMethodField()
    supports_quotes = serializers.SerializerMethodField()
    supports_websocket = serializers.SerializerMethodField()
    supports_funds = serializers.SerializerMethodField()
    supports_holdings = serializers.SerializerMethodField()
    supports_positions = serializers.SerializerMethodField()
    setup_fields = serializers.SerializerMethodField()
    setup_redirect_url = serializers.SerializerMethodField()
    execution_ip = serializers.SerializerMethodField()
    authentication_route_ready = serializers.SerializerMethodField()
    personal_upstox_available = serializers.SerializerMethodField()

    class Meta:
        model = Broker
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "broker_code",
            "broker_name",
            "tagline",
            "description",
            "logo_url",
            "docs_url",
            "connection_mode",
            "connection_mode_label",
            "supported_exchanges",
            "supported_products",
            "setup_fields",
            "setup_redirect_url",
            "execution_ip",
            "authentication_route_ready",
            "personal_upstox_available",
            "is_active",
            "is_public",
            "adapter_ready",
            "is_configured",
            "is_available_for_connection",
            "supports_orders",
            "supports_quotes",
            "supports_websocket",
            "supports_funds",
            "supports_holdings",
            "supports_positions",
            "display_order",
        ]
        read_only_fields = fields

    def get_personal_upstox_available(self, obj: Broker) -> bool:
        return bool(obj.broker_code == "UPSTOX" and obj.is_public and obj.organization_id is not None
                    and self.context.get("upstox_personal_org_id") == obj.organization_id)

    def get_setup_redirect_url(self, obj: Broker) -> str | None:
        if self.get_personal_upstox_available(obj):
            return UPSTOX_PERSONAL_REDIRECT
        if obj.broker_code == "UPSTOX":
            return UpstoxBrokerAdapter._redirect() or None
        return None

    def get_execution_ip(self, obj: Broker) -> str | None:
        if obj.broker_code in {"ZERODHA", "DHAN", "SHOONYA", "ANGELONE", "UPSTOX", "GROWW"}:
            return self.context.get("execution_ip")
        return None

    def get_authentication_route_ready(self, obj: Broker) -> bool | None:
        if obj.broker_code == "SHOONYA" and (obj.configuration or {}).get("personal_oauth") is True:
            return self.context.get("shoonya_auth_route_ready")
        return None

    def get_supports_orders(self, obj: Broker) -> bool:
        return obj.effective_capabilities["orders"]

    def get_supports_quotes(self, obj: Broker) -> bool:
        return obj.effective_capabilities["quotes"]

    def get_supports_websocket(self, obj: Broker) -> bool:
        return obj.effective_capabilities["websocket"]

    def get_supports_funds(self, obj: Broker) -> bool:
        return obj.effective_capabilities["funds"]

    def get_supports_holdings(self, obj: Broker) -> bool:
        return obj.effective_capabilities["holdings"]

    def get_supports_positions(self, obj: Broker) -> bool:
        return obj.effective_capabilities["positions"]

    def get_setup_fields(self, obj: Broker) -> list[dict]:
        return obj.get_setup_schema()


class BrokerConnectSerializer(serializers.Serializer):
    broker_code = serializers.CharField(max_length=32)
    account_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    account_alias = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    broker_client_id = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )


class ZerodhaCredentialsSerializer(serializers.Serializer):
    account_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    api_key = serializers.CharField(
        max_length=128,
        write_only=True,
        trim_whitespace=True,
        required=False,
        allow_blank=True,
        default="",
    )
    api_secret = serializers.CharField(
        max_length=128,
        write_only=True,
        trim_whitespace=True,
        required=False,
        allow_blank=True,
        default="",
    )
    account_alias = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    broker_client_id = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )

    @staticmethod
    def _validate_credential_value(value: str, *, field_label: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            return ""
        lowered = cleaned.lower()
        if any(ch.isspace() for ch in cleaned):
            raise serializers.ValidationError(
                f"{field_label} must not contain whitespace."
            )
        if (
            lowered.startswith("replace-with-")
            or lowered.startswith("your-")
            or "<" in cleaned
            or ">" in cleaned
        ):
            raise serializers.ValidationError(
                f"Enter a valid Kite Connect {field_label}."
            )
        return cleaned

    def validate_api_key(self, value: str) -> str:
        return self._validate_credential_value(value, field_label="API Key")

    def validate_api_secret(self, value: str) -> str:
        return self._validate_credential_value(value, field_label="API Secret")


class BrokerCredentialsConnectSerializer(serializers.Serializer):
    broker_code = serializers.CharField(max_length=32, default="DHAN")
    account_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    account_alias = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    broker_client_id = serializers.CharField(
        max_length=100,
        trim_whitespace=True,
        required=False,
        allow_blank=True,
        default="",
    )
    access_token = serializers.CharField(max_length=4096, write_only=True, required=False)
    api_key = serializers.CharField(max_length=256, write_only=True, required=False)
    api_secret = serializers.CharField(max_length=512, write_only=True, required=False)
    request_token = serializers.CharField(max_length=2048, write_only=True, required=False)

    broker_pin = serializers.CharField(max_length=4, write_only=True, required=False)
    otp_code = serializers.CharField(max_length=6, write_only=True, required=False)

    def validate(self, attrs):
        code = attrs["broker_code"].strip().upper()
        if code == "ANGELONE":
            if any(field in attrs for field in ("api_secret", "access_token", "request_token")):
                raise serializers.ValidationError("Use the current authenticator code, not a reusable secret or token.")
            fields = {
                "broker_pin": r"[0-9]{4}", "otp_code": r"[0-9]{6}",
                "api_key": r"[A-Za-z0-9_-]{1,256}", "broker_client_id": r"[A-Za-z0-9_-]{1,100}",
            }
            for field, pattern in fields.items():
                if not re.fullmatch(pattern, attrs.get(field, "")):
                    raise serializers.ValidationError({field: "Enter a valid Angel One value."})
            return attrs
        if "broker_pin" in attrs or "otp_code" in attrs:
            raise serializers.ValidationError("These fields are for Angel One only.")
        if code in {"SHOONYA", "ALICEBLUE"}:
            for field in ("api_key", "api_secret", "request_token", "broker_client_id"):
                value = attrs.get(field, "")
                if (
                    not value
                    or any(c.isspace() or not c.isprintable() for c in value)
                    or (field == "request_token" and ("://" in value or any(c in value for c in "?&#")))
                ):
                    raise serializers.ValidationError({field: "Enter the value from Shoonya, not a full URL." if code == "SHOONYA" else "Enter the AliceBlue value, not a full URL."})
            if "access_token" in attrs:
                raise serializers.ValidationError("Use the one-time Shoonya authorization code, not an access token." if code == "SHOONYA" else "Use the one-time AliceBlue authorization code, not an access token.")
        elif "access_token" not in attrs:
            raise serializers.ValidationError({"access_token": "This field is required."})
        elif any(field in attrs for field in ("api_key", "api_secret", "request_token")):
            raise serializers.ValidationError("These credentials are not supported for the selected broker.")
        return attrs

    def validate_broker_client_id(self, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            return ""
        if any(ch.isspace() for ch in cleaned):
            raise serializers.ValidationError(
                "Broker Client ID must not contain whitespace."
            )
        return cleaned

    def validate_access_token(self, value: str) -> str:
        cleaned = (value or "").strip()
        lowered = cleaned.lower()
        if not cleaned or any(ch.isspace() for ch in cleaned):
            raise serializers.ValidationError(
                "Access token must be non-empty and contain no whitespace."
            )
        if (
            lowered.startswith("replace-with-")
            or lowered.startswith("your-")
            or "<" in cleaned
            or ">" in cleaned
        ):
            raise serializers.ValidationError("Enter a valid broker access token.")
        return cleaned


class BrokerCallbackSerializer(serializers.Serializer):
    state = serializers.CharField(required=False, allow_blank=True, default="")
    broker_code = serializers.CharField(required=False, allow_blank=True, default="")
    request_token = serializers.CharField(required=False, allow_blank=True, default="")
    client_id = serializers.CharField(required=False, allow_blank=True, default="")
    account_alias = serializers.CharField(required=False, allow_blank=True, default="")
    status = serializers.CharField(required=False, allow_blank=True, default="")
    action = serializers.CharField(required=False, allow_blank=True, default="")
    error = serializers.CharField(required=False, allow_blank=True, default="")
    error_description = serializers.CharField(
        required=False, allow_blank=True, default=""
    )
    message = serializers.CharField(required=False, allow_blank=True, default="")


class UserBrokerAccountSerializer(serializers.ModelSerializer):
    broker = BrokerSerializer(read_only=True)
    personal_upstox = serializers.SerializerMethodField()
    manual_order_review_allowed = serializers.SerializerMethodField()
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    last_sync_status_label = serializers.CharField(
        source="get_last_sync_status_display", read_only=True
    )
    is_token_expired = serializers.BooleanField(read_only=True)
    is_usable = serializers.BooleanField(read_only=True)
    has_credentials = serializers.BooleanField(read_only=True)
    masked_api_key = serializers.CharField(read_only=True)
    credential_version = serializers.IntegerField(read_only=True)
    credentials_configured_at = serializers.DateTimeField(read_only=True)
    capabilities = serializers.SerializerMethodField()
    execution_ip = serializers.SerializerMethodField()
    profile = serializers.SerializerMethodField()

    class Meta:
        model = UserBrokerAccount
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "broker",
            "broker_client_id",
            "account_alias",
            "status",
            "status_label",
            "status_changed_at",
            "has_credentials",
            "masked_api_key",
            "credential_version",
            "credentials_configured_at",
            "is_connected",
            "is_usable",
            "is_primary",
            "sync_enabled",
            "last_sync_status",
            "last_sync_status_label",
            "last_sync_error",
            "last_error",
            "last_error_code",
            "token_expiry",
            "is_token_expired",
            "last_authenticated_at",
            "last_sync_at",
            "disconnected_at",
            "capabilities",
            "personal_upstox",
            "manual_order_review_allowed",
            "execution_ip",
            "profile",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_personal_upstox(self, obj: UserBrokerAccount) -> bool:
        return is_personal_upstox(obj)

    def get_manual_order_review_allowed(self, obj: UserBrokerAccount) -> bool:
        """Read-only broker portal handoff eligibility, never dispatch permission."""
        request = self.context.get("request")
        user = getattr(request, "user", None)
        org_id = self.context.get("manual_review_organization_id")
        if not (
            user and user.is_authenticated and user.pk == obj.user_id and user.is_active and user.is_verified
            and org_id is not None and org_id == obj.organization_id and obj.is_usable
            and obj.broker.is_active and obj.broker.organization_id in (None, org_id)
            and obj.broker.broker_code in {"ZERODHA", "DHAN", "SHOONYA", "ANGELONE", "GROWW", "ALICEBLUE", "UPSTOX"}
        ):
            return False
        from apps.organizations.models import OrganizationMembership
        from apps.organizations.risk_controls import blocked_scopes
        if not OrganizationMembership.objects.filter(
            organization_id=org_id, organization__is_active=True, user_id=obj.user_id,
            is_active=True, signup_plan__in=("SILVER", "GOLD", "PLATINUM"),
        ).exists():
            return False
        return not blocked_scopes(obj.user_id, (org_id,)) and not account_capabilities(obj).get("orders", False)

    def get_capabilities(self, obj: UserBrokerAccount) -> dict:
        caps = account_capabilities(obj)
        caps["amo"] = bool(
            caps.get("orders") and getattr(obj, "is_usable", False) and obj.broker.broker_code == "ZERODHA"
            and route_is_enforced() and getattr(settings, "ZERODHA_AMO_ENABLED", False)
        )
        return caps

    def get_execution_ip(self, obj: UserBrokerAccount) -> str | None:
        if obj.broker.broker_code not in {"ZERODHA", "DHAN", "SHOONYA", "GROWW", "UPSTOX"}:
            return None
        endpoint = assigned_egress_endpoint(obj)
        return str(endpoint.public_ip) if endpoint else None

    def get_profile(self, obj: UserBrokerAccount) -> dict | None:
        raw_profile = (obj.metadata or {}).get("profile")
        if not isinstance(raw_profile, dict) or not raw_profile:
            return None
        return {
            "user_id": str(raw_profile.get("user_id") or raw_profile.get("client_id") or ""),
            "user_name": str(raw_profile.get("user_name") or raw_profile.get("name") or ""),
            "user_shortname": str(raw_profile.get("user_shortname") or ""),
            "broker": str(raw_profile.get("broker") or obj.broker.broker_code),
            "exchanges": list(raw_profile.get("exchanges") or []),
            "products": list(raw_profile.get("products") or []),
            "login_time": str(raw_profile.get("login_time") or ""),
        }


class BrokerAccountSettingsSerializer(serializers.Serializer):
    account_alias = serializers.CharField(
        max_length=100, required=False, allow_blank=False
    )
    sync_enabled = serializers.BooleanField(required=False)
    is_primary = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                "Provide at least one setting to update."
            )
        return attrs


class BrokerConnectionEventSerializer(serializers.ModelSerializer):
    event_type_label = serializers.CharField(
        source="get_event_type_display", read_only=True
    )
    actor_email = serializers.CharField(
        source="actor.email", read_only=True, default=None
    )

    class Meta:
        model = BrokerConnectionEvent
        fields = [
            "id",
            "event_type",
            "event_type_label",
            "detail",
            "actor_email",
            "created_at",
        ]
        read_only_fields = fields


class BrokerAuthSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = BrokerAuthSession
        fields = [
            "id",
            "session_date",
            "authentication_status",
            "token_reference",
            "expires_at",
            "error_message",
            "created_at",
        ]
        read_only_fields = fields


class BrokerAccountLimitSerializer(serializers.Serializer):
    max_accounts = serializers.IntegerField()
    used_accounts = serializers.IntegerField()
    remaining_accounts = serializers.IntegerField()
    can_connect = serializers.BooleanField()
    plan_code = serializers.CharField(allow_null=True)
    source = serializers.CharField()
