"""Serializers for exchanges and instruments."""
from rest_framework import serializers

from apps.instruments.models import BrokerInstrument, Exchange, Instrument


class ExchangeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Exchange
        fields = ["id", "exchange_code", "exchange_name", "is_active"]
        read_only_fields = fields


class InstrumentSerializer(serializers.ModelSerializer):
    exchange_code = serializers.CharField(source="exchange.exchange_code", read_only=True)

    class Meta:
        model = Instrument
        fields = [
            "id",
            "exchange",
            "exchange_code",
            "instrument_token",
            "trading_symbol",
            "underlying_symbol",
            "instrument_type",
            "segment",
            "expiry_date",
            "strike_price",
            "option_type",
            "lot_size",
            "tick_size",
            "is_active",
        ]


class BrokerInstrumentSerializer(serializers.ModelSerializer):
    broker_code = serializers.CharField(source="broker.broker_code", read_only=True)

    class Meta:
        model = BrokerInstrument
        fields = [
            "id",
            "broker",
            "broker_code",
            "instrument",
            "broker_instrument_token",
            "broker_trading_symbol",
            "effective_from",
            "effective_to",
            "is_active",
        ]
