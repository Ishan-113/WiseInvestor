"""Serializers for portfolio positions, holdings, and strategy P&L."""
from rest_framework import serializers

from apps.portfolio.models import Holding, PortfolioSnapshot, Position, StrategyPnL


class PositionSerializer(serializers.ModelSerializer):
    trading_symbol = serializers.CharField(source="instrument.trading_symbol", read_only=True)
    exchange_code = serializers.CharField(
        source="instrument.exchange.exchange_code", read_only=True
    )
    broker_code = serializers.CharField(
        source="user_broker_account.broker.broker_code", read_only=True
    )

    class Meta:
        model = Position
        fields = [
            "id",
            "user_broker_account",
            "broker_code",
            "instrument",
            "trading_symbol",
            "exchange_code",
            "product_type",
            "net_quantity",
            "average_buy_price",
            "average_sell_price",
            "realized_pnl",
            "unrealized_pnl",
            "last_market_price",
            "last_synced_at",
        ]


class HoldingSerializer(serializers.ModelSerializer):
    trading_symbol = serializers.CharField(source="instrument.trading_symbol", read_only=True)
    exchange_code = serializers.CharField(
        source="instrument.exchange.exchange_code", read_only=True
    )
    broker_code = serializers.CharField(
        source="user_broker_account.broker.broker_code", read_only=True
    )

    class Meta:
        model = Holding
        fields = [
            "id",
            "user_broker_account",
            "broker_code",
            "instrument",
            "trading_symbol",
            "exchange_code",
            "quantity",
            "average_price",
            "current_price",
            "investment_value",
            "current_value",
            "unrealized_pnl",
            "last_synced_at",
        ]


class PortfolioSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = PortfolioSnapshot
        fields = [
            "id",
            "snapshot_date",
            "invested_value",
            "current_value",
            "realized_pnl",
            "unrealized_pnl",
            "total_pnl",
            "broker_count",
            "created_at",
        ]


class StrategyPnLSerializer(serializers.ModelSerializer):
    execution_code = serializers.CharField(
        source="trade_execution.execution_code", read_only=True
    )
    recommendation_code = serializers.CharField(
        source="trade_execution.recommendation.recommendation_code", read_only=True
    )
    execution_status = serializers.CharField(
        source="trade_execution.execution_status", read_only=True
    )

    class Meta:
        model = StrategyPnL
        fields = [
            "id",
            "trade_execution",
            "execution_code",
            "recommendation_code",
            "execution_status",
            "gross_realized_pnl",
            "brokerage",
            "exchange_charges",
            "stt",
            "gst",
            "stamp_duty",
            "other_charges",
            "net_realized_pnl",
            "unrealized_pnl",
            "calculated_at",
        ]
