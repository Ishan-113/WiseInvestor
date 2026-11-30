"""Market data, watchlists, and price alerts models."""
from django.conf import settings
from django.db import models


class MarketIndex(models.Model):
    id = models.BigAutoField(primary_key=True)
    symbol = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=120)
    exchange = models.ForeignKey(
        "instruments.Exchange",
        on_delete=models.PROTECT,
        related_name="market_indices",
    )
    provider_mapping = models.JSONField(default=dict, blank=True)
    last_value = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    change = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    change_percent = models.DecimalField(max_digits=8, decimal_places=4, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "market_indices"
        ordering = ["symbol"]

    def __str__(self) -> str:
        return self.symbol


class MarketQuote(models.Model):
    id = models.BigAutoField(primary_key=True)
    instrument = models.OneToOneField(
        "instruments.Instrument",
        on_delete=models.CASCADE,
        related_name="latest_quote",
    )
    last_price = models.DecimalField(max_digits=16, decimal_places=4)
    bid_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    ask_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    open_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    high_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    low_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    close_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    volume = models.BigIntegerField(default=0)
    provider = models.CharField(max_length=50, default="MOCK_FEED")
    quote_timestamp = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "market_quotes"

    def __str__(self) -> str:
        return f"{self.instrument.trading_symbol}@{self.last_price}"


class MarketCandle(models.Model):
    class Timeframe(models.TextChoices):
        M1 = "1m", "1 Minute"
        M5 = "5m", "5 Minutes"
        M15 = "15m", "15 Minutes"
        H1 = "1h", "1 Hour"
        D1 = "1d", "1 Day"

    id = models.BigAutoField(primary_key=True)
    instrument = models.ForeignKey(
        "instruments.Instrument",
        on_delete=models.CASCADE,
        related_name="candles",
    )
    timeframe = models.CharField(max_length=10, choices=Timeframe.choices)
    candle_timestamp = models.DateTimeField()
    open_price = models.DecimalField(max_digits=16, decimal_places=4)
    high_price = models.DecimalField(max_digits=16, decimal_places=4)
    low_price = models.DecimalField(max_digits=16, decimal_places=4)
    close_price = models.DecimalField(max_digits=16, decimal_places=4)
    volume = models.BigIntegerField(default=0)
    source = models.CharField(max_length=50, default="MOCK_FEED")

    class Meta:
        db_table = "market_candles"
        ordering = ["candle_timestamp"]
        constraints = [
            models.UniqueConstraint(
                fields=["instrument", "timeframe", "candle_timestamp"],
                name="uq_market_candle_inst_tf_ts",
            )
        ]
        indexes = [
            models.Index(
                fields=["instrument", "timeframe", "candle_timestamp"],
                name="idx_candle_inst_tf_ts",
            )
        ]


class TechnicalIndicator(models.Model):
    class IndicatorType(models.TextChoices):
        RSI = "RSI", "RSI"
        MACD = "MACD", "MACD"
        EMA = "EMA", "EMA"
        SMA = "SMA", "SMA"

    id = models.BigAutoField(primary_key=True)
    instrument = models.ForeignKey(
        "instruments.Instrument",
        on_delete=models.CASCADE,
        related_name="indicators",
    )
    candle = models.ForeignKey(
        MarketCandle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="indicators",
    )
    timeframe = models.CharField(max_length=10, default="5m")
    indicator_type = models.CharField(max_length=20, choices=IndicatorType.choices)
    parameters = models.JSONField(default=dict, blank=True)
    value = models.JSONField(default=dict, blank=True)
    calculated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "technical_indicators"
        ordering = ["-calculated_at"]
        indexes = [
            models.Index(
                fields=["instrument", "indicator_type", "timeframe"],
                name="idx_ti_inst_type_tf",
            )
        ]


class UserWatchlist(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="watchlists",
    )
    name = models.CharField(max_length=80)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_watchlists"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "name"], name="uq_user_watchlist_name"
            )
        ]


class WatchlistInstrument(models.Model):
    id = models.BigAutoField(primary_key=True)
    watchlist = models.ForeignKey(
        UserWatchlist,
        on_delete=models.CASCADE,
        related_name="items",
    )
    instrument = models.ForeignKey(
        "instruments.Instrument",
        on_delete=models.CASCADE,
        related_name="watchlist_entries",
    )
    sequence = models.PositiveIntegerField(default=1)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "watchlist_instruments"
        ordering = ["sequence", "added_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["watchlist", "instrument"],
                name="uq_watchlist_instrument",
            )
        ]


class PriceAlert(models.Model):
    class Condition(models.TextChoices):
        ABOVE = "ABOVE", "Price Above"
        BELOW = "BELOW", "Price Below"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        TRIGGERED = "TRIGGERED", "Triggered"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="price_alerts",
    )
    instrument = models.ForeignKey(
        "instruments.Instrument",
        on_delete=models.CASCADE,
        related_name="price_alerts",
    )
    condition = models.CharField(max_length=16, choices=Condition.choices)
    threshold = models.DecimalField(max_digits=16, decimal_places=4)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.ACTIVE
    )
    triggered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "price_alerts"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "status"], name="idx_price_alert_user_status")
        ]
