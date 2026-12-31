"""Recommendation, RecommendationLeg, RecommendationHistory, and RecommendationOutcome models."""
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models import F, Q
from django.utils.deconstruct import deconstructible

from apps.instruments.models import Instrument


@deconstructible
class RecommendationReportStorage(FileSystemStorage):
    """Keep analyst reports outside MEDIA_ROOT so only the scoped view serves them."""

    def __init__(self):
        super().__init__(location=settings.BASE_DIR / "private_uploads")


class Recommendation(models.Model):
    class StrategyType(models.TextChoices):
        BULLISH = "BULLISH", "Bullish"
        BEARISH = "BEARISH", "Bearish"
        NEUTRAL = "NEUTRAL", "Neutral"
        CUSTOM = "CUSTOM", "Custom"

    class Category(models.TextChoices):
        EQUITY = "EQUITY", "Equity"
        INDEX = "INDEX", "Index"
        FUTURES = "FUTURES", "Futures"
        OPTIONS = "OPTIONS", "Options"

    class RiskLevel(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"

    class Validity(models.TextChoices):
        INTRADAY = "INTRADAY", "Intraday"
        POSITIONAL = "POSITIONAL", "Positional"
        SWING = "SWING", "Swing"

    class RecommendationType(models.TextChoices):
        LIVE = "LIVE", "Live"
        HISTORICAL = "HISTORICAL", "Historical"

    class Visibility(models.TextChoices):
        FREE = "FREE", "Free"
        PREMIUM = "PREMIUM", "Premium"
        PLAN = "PLAN", "Plan Specific"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        REVIEW = "REVIEW", "In Review"
        PUBLISHED = "PUBLISHED", "Published"
        ACTIVE = "ACTIVE", "Active"
        PAUSED = "PAUSED", "Paused"
        CLOSED = "CLOSED", "Closed"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="recommendations",
    )
    recommendation_code = models.CharField(max_length=40, unique=True)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    analysis_report = models.FileField(
        upload_to="recommendation_reports/%Y/%m/",
        blank=True,
        max_length=500,
        storage=RecommendationReportStorage(),
    )
    strategy_type = models.CharField(
        max_length=20, choices=StrategyType.choices, default=StrategyType.CUSTOM
    )
    category = models.CharField(
        max_length=20, choices=Category.choices, default=Category.OPTIONS
    )
    underlying_symbol = models.CharField(max_length=50)
    exchange = models.ForeignKey(
        "instruments.Exchange",
        on_delete=models.PROTECT,
        related_name="recommendations",
    )
    expiry_date = models.DateField(null=True, blank=True)
    entry_start = models.DateTimeField(null=True, blank=True)
    entry_end = models.DateTimeField(null=True, blank=True)
    target_value = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True
    )
    stop_loss_value = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True
    )
    risk_level = models.CharField(
        max_length=16, choices=RiskLevel.choices, default=RiskLevel.MEDIUM
    )
    investor_defined_quantity = models.BooleanField(default=False)
    estimated_capital = models.DecimalField(
        max_digits=16, decimal_places=2, null=True, blank=True
    )
    capital_source = models.CharField(max_length=80, blank=True, default="")
    capital_updated_at = models.DateTimeField(null=True, blank=True)
    validity = models.CharField(
        max_length=20, choices=Validity.choices, default=Validity.INTRADAY
    )
    recommendation_type = models.CharField(
        max_length=20,
        choices=RecommendationType.choices,
        default=RecommendationType.LIVE,
    )
    visibility = models.CharField(
        max_length=20, choices=Visibility.choices, default=Visibility.FREE
    )
    required_plan_code = models.CharField(max_length=50, blank=True, default="")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    version = models.PositiveIntegerField(default=1)
    published_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_recommendations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "recommendations"
        ordering = ["-published_at", "-created_at"]
        indexes = [
            models.Index(
                fields=["status", "published_at"],
                name="idx_rec_status_published",
            ),
            models.Index(fields=["recommendation_type"], name="idx_rec_type"),
            models.Index(fields=["visibility"], name="idx_rec_visibility"),
            models.Index(fields=["underlying_symbol"], name="idx_rec_underlying"),
            models.Index(
                fields=["organization", "status", "published_at"],
                name="idx_rec_org_status_pub",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.recommendation_code} - {self.title}"


CATEGORY_EXCHANGES = {
    "EQUITY": ("NSE", "BSE"),
    "FUTURES": ("NFO", "BFO", "MCX", "CDS", "BCD"),
    "OPTIONS": ("NFO", "BFO", "MCX", "CDS", "BCD"),
}


CATEGORY_ALLOWED_INSTRUMENT_TYPES = {
    Recommendation.Category.EQUITY: {Instrument.InstrumentType.EQ},
    Recommendation.Category.FUTURES: {Instrument.InstrumentType.FUT},
    Recommendation.Category.OPTIONS: {
        Instrument.InstrumentType.CE,
        Instrument.InstrumentType.PE,
    },
    Recommendation.Category.INDEX: {Instrument.InstrumentType.INDEX},
}


def product_error(product, instrument):
    if instrument.instrument_type == "EQ" and product not in ("MIS", "CNC"):
        return "Equities require MIS for intraday or CNC for delivery."
    if instrument.instrument_type in ("FUT", "CE", "PE") and product not in ("MIS", "NRML"):
        return "Futures and options require MIS for intraday or NRML for overnight."
    return ""


def equity_product(product, instrument, validity):
    if product == "NRML" and instrument.instrument_type == "EQ":
        if validity == "INTRADAY":
            return "MIS"
        if validity in ("POSITIONAL", "SWING"):
            return "CNC"
    return product


class RecommendationLeg(models.Model):
    class TransactionType(models.TextChoices):
        BUY = "BUY", "Buy"
        SELL = "SELL", "Sell"

    class ProductType(models.TextChoices):
        MIS = "MIS", "MIS (Intraday)"
        NRML = "NRML", "NRML (Carry Forward)"
        CNC = "CNC", "CNC (Delivery)"

    class QuantityType(models.TextChoices):
        LOTS = "LOTS", "Lots"
        UNITS = "UNITS", "Units"

    class LegStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACTIVE = "ACTIVE", "Active"
        PARTIALLY_EXECUTED = "PARTIALLY_EXECUTED", "Partially Executed"
        CLOSED = "CLOSED", "Closed"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.BigAutoField(primary_key=True)
    recommendation = models.ForeignKey(
        Recommendation,
        on_delete=models.CASCADE,
        related_name="legs",
    )
    leg_number = models.PositiveIntegerField()
    instrument = models.ForeignKey(
        "instruments.Instrument",
        on_delete=models.PROTECT,
        related_name="recommendation_legs",
    )
    transaction_type = models.CharField(
        max_length=10, choices=TransactionType.choices
    )
    product_type = models.CharField(
        max_length=10, choices=ProductType.choices, default=ProductType.MIS
    )
    quantity_type = models.CharField(
        max_length=10, choices=QuantityType.choices, default=QuantityType.LOTS
    )
    recommended_quantity = models.PositiveIntegerField()
    entry_price_min = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True
    )
    entry_price_max = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True
    )
    target_price = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True
    )
    stop_loss_price = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True
    )
    leg_status = models.CharField(
        max_length=24, choices=LegStatus.choices, default=LegStatus.PENDING
    )
    notes = models.TextField(blank=True, default="")

    class Meta:
        db_table = "recommendation_legs"
        ordering = ["recommendation", "leg_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["recommendation", "leg_number"],
                name="uq_recommendation_leg_number",
            ),
            models.CheckConstraint(
                check=Q(recommended_quantity__gte=1),
                name="chk_rec_leg_qty_positive",
            ),
            models.CheckConstraint(
                check=(
                    Q(entry_price_min__isnull=True)
                    | Q(entry_price_max__isnull=True)
                    | Q(entry_price_min__lte=F("entry_price_max"))
                ),
                name="chk_rec_leg_entry_min_le_max",
            ),
        ]
        indexes = [
            models.Index(
                fields=["recommendation", "leg_number"],
                name="idx_rec_leg_rec_num",
            ),
            models.Index(fields=["instrument"], name="idx_rec_leg_instrument"),
        ]

    def __str__(self) -> str:
        return (
            f"{self.recommendation.recommendation_code} Leg#{self.leg_number} "
            f"{self.transaction_type} {self.instrument.trading_symbol}"
        )


class RecommendationHistory(models.Model):
    """Immutable versioned audit snapshot for every recommendation edit."""

    id = models.BigAutoField(primary_key=True)
    recommendation = models.ForeignKey(
        Recommendation,
        on_delete=models.CASCADE,
        related_name="history",
    )
    version_number = models.PositiveIntegerField()
    previous_data = models.JSONField(default=dict)
    updated_data = models.JSONField(default=dict)
    change_reason = models.TextField(blank=True, default="")
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recommendation_changes",
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "recommendation_history"
        ordering = ["-version_number", "-changed_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["recommendation", "version_number"],
                name="uq_rec_history_version",
            )
        ]


class RecommendationOutcome(models.Model):
    """
    Historical / closed recommendation outcome tracking.
    Strictly separated from live user broker executions and actual P&L.
    """

    class OutcomeType(models.TextChoices):
        PROFIT = "PROFIT", "Profit"
        LOSS = "LOSS", "Loss"
        BREAKEVEN = "BREAKEVEN", "Breakeven"

    class VerificationStatus(models.TextChoices):
        HISTORICAL_REPORTED = "HISTORICAL_REPORTED", "Historical Reported"
        UNVERIFIED = "UNVERIFIED", "Unverified"
        VERIFIED = "VERIFIED", "Verified"

    id = models.BigAutoField(primary_key=True)
    recommendation = models.ForeignKey(
        Recommendation,
        on_delete=models.CASCADE,
        related_name="outcomes",
    )
    outcome_type = models.CharField(max_length=16, choices=OutcomeType.choices)
    actual_entry_value = models.DecimalField(
        max_digits=16, decimal_places=2, default=0
    )
    actual_exit_value = models.DecimalField(
        max_digits=16, decimal_places=2, default=0
    )
    gross_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    net_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    outcome_date = models.DateField()
    verification_status = models.CharField(
        max_length=24,
        choices=VerificationStatus.choices,
        default=VerificationStatus.HISTORICAL_REPORTED,
    )
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_outcomes",
    )
    source = models.CharField(max_length=60, blank=True, default="ADMIN_ENTRY")
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "recommendation_outcomes"
        ordering = ["-outcome_date", "-created_at"]


class PaperCall(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE)
    analyst = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    day = models.DateField()
    symbol = models.CharField(max_length=50)
    entry_min = models.DecimalField(max_digits=16, decimal_places=2)
    entry_max = models.DecimalField(max_digits=16, decimal_places=2)
    stop = models.DecimalField(max_digits=16, decimal_places=2)
    target = models.DecimalField(max_digits=16, decimal_places=2)
    note = models.CharField(max_length=500)
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("organization", "day", "symbol")


class PaperFill(models.Model):
    wallet = models.PositiveIntegerField(default=100000)
    settlement = models.JSONField(default=dict, blank=True)
    call = models.ForeignKey(PaperCall, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    price = models.DecimalField(max_digits=16, decimal_places=2)
    quantity = models.PositiveIntegerField()
    placed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("call", "user", "wallet")

# Independent strategy registry; imported for Django model discovery.
from .strategy_models import StrategyDefinition, StrategyAssignment, StrategyScan, StrategyPreference, RadarPaperSession, HybridResearchRun  # noqa: F401

from .v55_nifty.models import NiftyPaperSession  # noqa: F401,E402
