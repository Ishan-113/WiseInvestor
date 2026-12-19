"""Serializers for exchanges and instruments."""
from rest_framework import serializers

from apps.instruments.models import BrokerInstrument, Exchange, Instrument


class ExchangeSerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )

    class Meta:
        model = Exchange
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "exchange_code",
            "exchange_name",
            "is_active",
        ]
        read_only_fields = fields


class InstrumentSerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )
    exchange_code = serializers.CharField(source="exchange.exchange_code", read_only=True)

    class Meta:
        model = Instrument
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "exchange",
            "exchange_code",
            "instrument_token",
            "trading_symbol",
            "underlying_symbol",
            "company_name",
            "series",
            "security_code",
            "isin",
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
            "broker_exchange_token",
            "broker_trading_symbol",
            "last_price",
            "effective_from",
            "effective_to",
            "is_active",
        ]
