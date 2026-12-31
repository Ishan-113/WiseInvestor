"""Serializers for recommendations, legs, version history, and outcomes."""
from rest_framework import serializers

from apps.recommendations.models import (
    CATEGORY_ALLOWED_INSTRUMENT_TYPES,
    CATEGORY_EXCHANGES,
    Recommendation,
    RecommendationHistory,
    RecommendationLeg,
    RecommendationOutcome,
)


class RecommendationLegSerializer(serializers.ModelSerializer):
    trading_symbol = serializers.CharField(source="instrument.trading_symbol", read_only=True)
    exchange_code = serializers.CharField(
        source="instrument.exchange.exchange_code", read_only=True
    )
    lot_size = serializers.IntegerField(source="instrument.lot_size", read_only=True)
    tick_size = serializers.DecimalField(
        source="instrument.tick_size", max_digits=10, decimal_places=4, read_only=True
    )

    class Meta:
        model = RecommendationLeg
        fields = [
            "id",
            "leg_number",
            "instrument",
            "trading_symbol",
            "exchange_code",
            "lot_size",
            "tick_size",
            "transaction_type",
            "product_type",
            "quantity_type",
            "recommended_quantity",
            "entry_price_min",
            "entry_price_max",
            "target_price",
            "stop_loss_price",
            "leg_status",
            "notes",
        ]

    def validate(self, attrs):
        from .models import product_error
        if attrs.get("instrument") and attrs.get("product_type"):
            error = product_error(attrs["product_type"], attrs["instrument"])
            if error:
                raise serializers.ValidationError({"product_type": error})
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        is_equity = False
        rec = getattr(instance, "recommendation", None)
        inst = getattr(instance, "instrument", None)
        if rec is not None and rec.category == Recommendation.Category.EQUITY:
            is_equity = True
        elif inst is not None and inst.instrument_type == "EQ":
            is_equity = True
        if inst is not None and rec is not None:
            from .models import equity_product
            data["product_type"] = equity_product(instance.product_type, inst, rec.validity)
        if is_equity:
            data["quantity_type"] = RecommendationLeg.QuantityType.UNITS
            data["lot_size"] = 1
        return data


class RecommendationOutcomeSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecommendationOutcome
        fields = [
            "id",
            "outcome_type",
            "actual_entry_value",
            "actual_exit_value",
            "gross_pnl",
            "net_pnl",
            "outcome_date",
            "verification_status",
            "source",
            "notes",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class RecommendationHistorySerializer(serializers.ModelSerializer):
    changed_by_email = serializers.EmailField(
        source="changed_by.email", read_only=True, default=None
    )

    class Meta:
        model = RecommendationHistory
        fields = [
            "id",
            "version_number",
            "previous_data",
            "updated_data",
            "change_reason",
            "changed_by_email",
            "changed_at",
        ]


class RecommendationSummarySerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )
    exchange_code = serializers.CharField(source="exchange.exchange_code", read_only=True)
    leg_count = serializers.IntegerField(source="legs.count", read_only=True)
    is_historical = serializers.SerializerMethodField()
    is_locked = serializers.SerializerMethodField()

    class Meta:
        model = Recommendation
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "recommendation_code",
            "title",
            "strategy_type",
            "category",
            "underlying_symbol",
            "exchange_code",
            "expiry_date",
            "entry_end",
            "updated_at",
            "risk_level",
            "validity",
            "recommendation_type",
            "investor_defined_quantity",
            "is_historical",
            "visibility",
            "required_plan_code",
            "is_locked",
            "status",
            "leg_count",
            "published_at",
            "closed_at",
        ]

    def get_is_historical(self, obj: Recommendation) -> bool:
        return obj.recommendation_type == Recommendation.RecommendationType.HISTORICAL

    def get_is_locked(self, obj: Recommendation) -> bool:
        if obj.visibility == Recommendation.Visibility.FREE:
            return False
        has_access_fn = self.context.get("has_access_fn")
        if has_access_fn is None:
            return True
        return not has_access_fn(obj)


class RecommendationDetailSerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )
    exchange_code = serializers.CharField(source="exchange.exchange_code", read_only=True)
    legs = RecommendationLegSerializer(many=True, read_only=True)
    outcomes = RecommendationOutcomeSerializer(many=True, read_only=True)
    is_historical = serializers.SerializerMethodField()

    class Meta:
        model = Recommendation
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "recommendation_code",
            "title",
            "description",
            "strategy_type",
            "category",
            "underlying_symbol",
            "exchange",
            "exchange_code",
            "expiry_date",
            "entry_start",
            "entry_end",
            "target_value",
            "stop_loss_value",
            "risk_level",
            "estimated_capital",
            "capital_source",
            "capital_updated_at",
            "validity",
            "recommendation_type",
            "investor_defined_quantity",
            "is_historical",
            "visibility",
            "required_plan_code",
            "status",
            "version",
            "published_at",
            "closed_at",
            "created_at",
            "updated_at",
            "legs",
            "outcomes",
        ]

    def get_is_historical(self, obj: Recommendation) -> bool:
        return obj.recommendation_type == Recommendation.RecommendationType.HISTORICAL


class AdminRecommendationWriteSerializer(serializers.ModelSerializer):
    def validate(self, attrs):
        previous_category = getattr(self.instance, "category", None)
        previous_exchange = getattr(self.instance, "exchange", None)
        category = attrs.get("category", previous_category)
        exchange = attrs.get("exchange", previous_exchange)
        if exchange and category in CATEGORY_EXCHANGES and exchange.exchange_code not in CATEGORY_EXCHANGES[category]:
            raise serializers.ValidationError({"exchange": "Choose an exchange compatible with this category."})

        if "legs" in attrs:
            instruments = (leg["instrument"] for leg in attrs["legs"] if "instrument" in leg)
        elif self.instance and (category != previous_category or exchange != previous_exchange):
            instruments = (leg.instrument for leg in self.instance.legs.select_related("instrument"))
        else:
            return attrs

        allowed = CATEGORY_ALLOWED_INSTRUMENT_TYPES.get(category)
        for instrument in instruments:
            if exchange and instrument.exchange_id != exchange.pk:
                raise serializers.ValidationError({"legs": "Select instruments from the chosen exchange."})
            if allowed and instrument.instrument_type not in allowed:
                raise serializers.ValidationError({
                    "legs": f"{instrument.trading_symbol} is not compatible with the {category.title()} category.",
                })
        return attrs

    legs = RecommendationLegSerializer(many=True)
    change_reason = serializers.CharField(
        required=False, allow_blank=True, default="", write_only=True
    )

    class Meta:
        model = Recommendation
        fields = [
            "recommendation_code",
            "title",
            "description",
            "strategy_type",
            "category",
            "underlying_symbol",
            "exchange",
            "expiry_date",
            "entry_start",
            "entry_end",
            "target_value",
            "stop_loss_value",
            "risk_level",
            "estimated_capital",
            "capital_source",
            "validity",
            "recommendation_type",
            "visibility",
            "required_plan_code",
            "status",
            "legs",
            "change_reason",
        ]
        extra_kwargs = {"recommendation_code": {"required": False}}


class RecommendationTransitionSerializer(serializers.Serializer):
    target_status = serializers.ChoiceField(choices=Recommendation.Status.choices)
    reason = serializers.CharField(required=False, allow_blank=True, default="")
