"""Position, Holding, PortfolioSnapshot, and StrategyPnL models."""
from django.conf import settings
from django.db import models


class Position(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="positions",
    )
    user_broker_account = models.ForeignKey(
        "brokers.UserBrokerAccount",
        on_delete=models.CASCADE,
        related_name="positions",
    )
    instrument = models.ForeignKey(
        "instruments.Instrument",
        on_delete=models.PROTECT,
        related_name="positions",
    )
    product_type = models.CharField(max_length=16, default="MIS")
    net_quantity = models.IntegerField(default=0)
    average_buy_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    average_sell_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    realized_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    unrealized_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    last_market_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    last_synced_at = models.DateTimeField()

    class Meta:
        db_table = "positions"
        constraints = [
            models.UniqueConstraint(
                fields=["user_broker_account", "instrument", "product_type"],
                name="uq_position_acct_inst_prod",
            )
        ]
        indexes = [
            models.Index(
                fields=["user", "user_broker_account", "instrument"],
                name="idx_pos_user_acct_inst",
            )
        ]


class Holding(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="holdings",
    )
    user_broker_account = models.ForeignKey(
        "brokers.UserBrokerAccount",
        on_delete=models.CASCADE,
        related_name="holdings",
    )
    instrument = models.ForeignKey(
        "instruments.Instrument",
        on_delete=models.PROTECT,
        related_name="holdings",
    )
    quantity = models.PositiveIntegerField(default=0)
    average_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    current_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    investment_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    current_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    unrealized_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    last_synced_at = models.DateTimeField()

    class Meta:
        db_table = "holdings"
        constraints = [
            models.UniqueConstraint(
                fields=["user_broker_account", "instrument"],
                name="uq_holding_acct_inst",
            )
        ]
        indexes = [
            models.Index(
                fields=["user", "user_broker_account", "instrument"],
                name="idx_hold_user_acct_inst",
            )
        ]


class PortfolioSnapshot(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="portfolio_snapshots",
    )
    snapshot_date = models.DateField()
    invested_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    current_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    realized_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    unrealized_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    broker_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "portfolio_snapshots"
        ordering = ["-snapshot_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "snapshot_date"],
                name="uq_portfolio_snapshot_user_date",
            )
        ]


class StrategyPnL(models.Model):
    """Fill-based strategy-level P&L and itemized Indian statutory charges."""

    id = models.BigAutoField(primary_key=True)
    trade_execution = models.OneToOneField(
        "executions.TradeExecution",
        on_delete=models.CASCADE,
        related_name="strategy_pnl",
    )
    gross_realized_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    brokerage = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    exchange_charges = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    stt = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gst = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    stamp_duty = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    other_charges = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    net_realized_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    unrealized_pnl = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    calculated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "strategy_pnl"
        ordering = ["-calculated_at"]
