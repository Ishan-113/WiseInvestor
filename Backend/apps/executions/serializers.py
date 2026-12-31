"""Serializers for trade execution requests, batches, and per-leg statuses."""
from rest_framework import serializers

from apps.executions.models import TradeExecution, TradeExecutionLeg


class LegOverrideInputSerializer(serializers.Serializer):
    leg_number = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, required=False)
    order_type = serializers.ChoiceField(
        choices=["MARKET", "LIMIT", "SL", "SL-M"], required=False, default="MARKET"
    )
    product_type = serializers.ChoiceField(
        choices=["MIS", "NRML", "CNC"], required=False
    )
    limit_price = serializers.DecimalField(
        max_digits=14, decimal_places=4, required=False, allow_null=True
    )
    simulation_mode = serializers.ChoiceField(
        choices=["COMPLETE", "PARTIAL", "OPEN", "REJECT"], required=False
    )


class ManualFillInputSerializer(serializers.Serializer):
    leg_number = serializers.IntegerField(min_value=1)
    filled_quantity = serializers.IntegerField(min_value=0)
    average_fill_price = serializers.DecimalField(max_digits=16, decimal_places=4)


class ExecuteRecommendationSerializer(serializers.Serializer):
    recommendation_version = serializers.IntegerField(required=False)
    order_session = serializers.ChoiceField(choices=["REGULAR", "AMO"], default="REGULAR")
    execution_mode = serializers.ChoiceField(
        choices=TradeExecution.ExecutionMode.choices,
        default=TradeExecution.ExecutionMode.ASSISTED,
    )
    user_broker_account_id = serializers.IntegerField(
        required=False, allow_null=True
    )
    lots = serializers.IntegerField(min_value=1, max_value=2147483647, required=False)
    investor_quantity_confirmed = serializers.BooleanField(required=False, default=False)
    v55_size_ticket = serializers.CharField(required=False, default="", allow_blank=True, max_length=2048)
    idempotency_key = serializers.CharField(
        max_length=128, required=False, allow_blank=True, default=""
    )
    leg_overrides = LegOverrideInputSerializer(many=True, required=False, default=list)
    manual_fills = ManualFillInputSerializer(many=True, required=False, default=list)


class TradeExecutionLegSerializer(serializers.ModelSerializer):
    def to_representation(self, instance):
        data = super().to_representation(instance)
        reason = data.get("remarks") or ""
        if "Trading in REDACTED is not allowed using REDACTED" in reason and "CNC/MIS" in reason:
            data["remarks"] = "Invalid equity product. Use MIS for intraday or CNC for delivery."
        return data

    trading_symbol = serializers.CharField(source="instrument.trading_symbol", read_only=True)
    exchange_code = serializers.CharField(
        source="instrument.exchange.exchange_code", read_only=True
    )

    class Meta:
        model = TradeExecutionLeg
        fields = [
            "id",
            "leg_number",
            "recommendation_leg",
            "instrument",
            "trading_symbol",
            "exchange_code",
            "transaction_type",
            "product_type",
            "order_type",
            "requested_quantity",
            "filled_quantity",
            "average_fill_price",
            "limit_price",
            "execution_status",
            "leg_snapshot",
            "executed_at",
            "remarks",
        ]
        read_only_fields = fields


class TradeExecutionSerializer(serializers.ModelSerializer):
    recommendation_code = serializers.CharField(
        source="recommendation.recommendation_code", read_only=True
    )
    legs = TradeExecutionLegSerializer(many=True, read_only=True)

    class Meta:
        model = TradeExecution
        fields = [
            "id",
            "execution_code",
            "recommendation",
            "recommendation_code",
            "user_broker_account",
            "execution_mode",
            "total_legs",
            "total_lots",
            "execution_status",
            "idempotency_key",
            "recommendation_snapshot",
            "initiated_at",
            "completed_at",
            "remarks",
            "legs",
        ]
        read_only_fields = fields
