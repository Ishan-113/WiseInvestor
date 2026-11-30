"""Serializers for broker orders, fills, and events."""
from rest_framework import serializers

from apps.orders.models import BrokerOrder, BrokerOrderEvent, BrokerOrderFill


class BrokerOrderFillSerializer(serializers.ModelSerializer):
    class Meta:
        model = BrokerOrderFill
        fields = [
            "id",
            "broker_trade_id",
            "fill_quantity",
            "fill_price",
            "exchange_timestamp",
            "brokerage",
            "charges",
            "created_at",
        ]


class BrokerOrderEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = BrokerOrderEvent
        fields = [
            "id",
            "event_type",
            "previous_status",
            "new_status",
            "raw_response",
            "received_at",
        ]


class BrokerOrderSerializer(serializers.ModelSerializer):
    fills = BrokerOrderFillSerializer(many=True, read_only=True)
    events = BrokerOrderEventSerializer(many=True, read_only=True)
    broker_code = serializers.CharField(
        source="user_broker_account.broker.broker_code", read_only=True
    )

    class Meta:
        model = BrokerOrder
        fields = [
            "id",
            "trade_execution_leg",
            "user_broker_account",
            "broker_code",
            "broker_order_id",
            "exchange_order_id",
            "order_tag",
            "trading_symbol",
            "transaction_type",
            "order_type",
            "product_type",
            "quantity",
            "filled_quantity",
            "pending_quantity",
            "price",
            "trigger_price",
            "average_price",
            "order_status",
            "rejection_reason",
            "submitted_at",
            "updated_at",
            "fills",
            "events",
        ]
        read_only_fields = fields
