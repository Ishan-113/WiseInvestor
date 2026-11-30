"""Admin registrations for broker models."""
from django.contrib import admin

from apps.brokers.models import Broker, BrokerAuthSession, UserBrokerAccount


@admin.register(Broker)
class BrokerAdmin(admin.ModelAdmin):
    list_display = ["id", "broker_code", "broker_name", "is_active", "supports_orders", "supports_quotes"]
    list_filter = ["is_active"]
    search_fields = ["broker_code", "broker_name"]


@admin.register(UserBrokerAccount)
class UserBrokerAccountAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "broker", "broker_client_id", "account_alias", "is_connected", "last_authenticated_at"]
    list_filter = ["broker", "is_connected"]
    search_fields = ["user__email", "broker_client_id", "account_alias"]
    readonly_fields = ["access_token_encrypted", "refresh_token_encrypted"]


@admin.register(BrokerAuthSession)
class BrokerAuthSessionAdmin(admin.ModelAdmin):
    list_display = ["id", "user_broker_account", "session_date", "authentication_status", "expires_at", "created_at"]
    list_filter = ["authentication_status", "session_date"]
