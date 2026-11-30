"""Serializers for watchlists and price alerts."""
from rest_framework import serializers

from apps.marketdata.models import PriceAlert, UserWatchlist, WatchlistInstrument


class WatchlistInstrumentSerializer(serializers.ModelSerializer):
    trading_symbol = serializers.CharField(source="instrument.trading_symbol", read_only=True)
    exchange_code = serializers.CharField(
        source="instrument.exchange.exchange_code", read_only=True
    )

    class Meta:
        model = WatchlistInstrument
        fields = ["id", "instrument", "trading_symbol", "exchange_code", "sequence", "added_at"]
        read_only_fields = ["id", "added_at"]


class UserWatchlistSerializer(serializers.ModelSerializer):
    items = WatchlistInstrumentSerializer(many=True, read_only=True)

    class Meta:
        model = UserWatchlist
        fields = ["id", "name", "items", "created_at"]
        read_only_fields = ["id", "created_at"]


class PriceAlertSerializer(serializers.ModelSerializer):
    trading_symbol = serializers.CharField(source="instrument.trading_symbol", read_only=True)

    class Meta:
        model = PriceAlert
        fields = [
            "id",
            "instrument",
            "trading_symbol",
            "condition",
            "threshold",
            "status",
            "triggered_at",
            "created_at",
        ]
        read_only_fields = ["id", "status", "triggered_at", "created_at"]
