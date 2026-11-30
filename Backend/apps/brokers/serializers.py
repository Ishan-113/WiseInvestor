"""Serializers for brokers and connected user broker accounts."""
from rest_framework import serializers

from apps.brokers.models import Broker, BrokerAuthSession, UserBrokerAccount


class BrokerSerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )

    class Meta:
        model = Broker
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "broker_code",
            "broker_name",
            "is_active",
            "supports_orders",
            "supports_quotes",
            "supports_websocket",
        ]
        read_only_fields = fields


class BrokerConnectSerializer(serializers.Serializer):
    broker_code = serializers.CharField(max_length=32)
    account_alias = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    broker_client_id = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )


class BrokerCallbackSerializer(serializers.Serializer):
    state = serializers.CharField(required=False, allow_blank=True, default="")
    broker_code = serializers.CharField(required=False, allow_blank=True, default="")
    request_token = serializers.CharField(required=False, allow_blank=True, default="")
    client_id = serializers.CharField(required=False, allow_blank=True, default="")
    account_alias = serializers.CharField(required=False, allow_blank=True, default="")


class UserBrokerAccountSerializer(serializers.ModelSerializer):
    broker = BrokerSerializer(read_only=True)
    is_token_expired = serializers.SerializerMethodField()

    class Meta:
        model = UserBrokerAccount
        fields = [
            "id",
            "broker",
            "broker_client_id",
            "account_alias",
            "is_connected",
            "token_expiry",
            "is_token_expired",
            "last_authenticated_at",
            "last_sync_at",
            "created_at",
        ]
        read_only_fields = fields

    def get_is_token_expired(self, obj: UserBrokerAccount) -> bool:
        from datetime import datetime, timezone

        if obj.token_expiry is None:
            return False
        return obj.token_expiry <= datetime.now(timezone.utc)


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
