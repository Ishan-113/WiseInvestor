"""TradeExecution and TradeExecutionLeg models with immutable snapshots and idempotency."""
from django.conf import settings
from django.db import models


class TradeExecution(models.Model):
    class ExecutionMode(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        ASSISTED = "ASSISTED", "Broker-Assisted"
        AUTOMATED = "AUTOMATED", "Automated"

    class ExecutionStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SUBMITTED = "SUBMITTED", "Submitted"
        PARTIAL = "PARTIAL", "Partially Executed"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.BigAutoField(primary_key=True)
    execution_code = models.CharField(max_length=40, unique=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trade_executions",
    )
    recommendation = models.ForeignKey(
        "recommendations.Recommendation",
        on_delete=models.PROTECT,
        related_name="executions",
    )
    user_broker_account = models.ForeignKey(
        "brokers.UserBrokerAccount",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="executions",
    )
    execution_mode = models.CharField(
        max_length=16, choices=ExecutionMode.choices, default=ExecutionMode.ASSISTED
    )
    total_legs = models.PositiveIntegerField(default=1)
    total_lots = models.PositiveIntegerField(default=1)
    execution_status = models.CharField(
        max_length=20, choices=ExecutionStatus.choices, default=ExecutionStatus.PENDING
    )
    # Immutable snapshot of recommendation terms at execution time (BR-006)
    recommendation_snapshot = models.JSONField(default=dict)
    idempotency_key = models.CharField(max_length=128)
    initiated_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    remarks = models.TextField(blank=True, default="")

    class Meta:
        db_table = "trade_executions"
        ordering = ["-initiated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "idempotency_key"],
                name="uq_trade_exec_user_idempotency",
            )
        ]
        indexes = [
            models.Index(fields=["user", "initiated_at"], name="idx_exec_user_init"),
            models.Index(fields=["recommendation"], name="idx_exec_recommendation"),
            models.Index(fields=["user_broker_account"], name="idx_exec_broker_acct"),
        ]

    def __str__(self) -> str:
        return f"{self.execution_code} ({self.execution_status})"


class TradeExecutionLeg(models.Model):
    class LegExecutionStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PARTIAL = "PARTIAL", "Partial"
        FILLED = "FILLED", "Filled"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.BigAutoField(primary_key=True)
    trade_execution = models.ForeignKey(
        TradeExecution,
        on_delete=models.CASCADE,
        related_name="legs",
    )
    recommendation_leg = models.ForeignKey(
        "recommendations.RecommendationLeg",
        on_delete=models.PROTECT,
        related_name="execution_legs",
    )
    leg_number = models.PositiveIntegerField()
    instrument = models.ForeignKey(
        "instruments.Instrument",
        on_delete=models.PROTECT,
        related_name="execution_legs",
    )
    transaction_type = models.CharField(max_length=10)
    product_type = models.CharField(max_length=10, default="MIS")
    order_type = models.CharField(max_length=10, default="MARKET")
    requested_quantity = models.PositiveIntegerField()
    filled_quantity = models.PositiveIntegerField(default=0)
    average_fill_price = models.DecimalField(
        max_digits=16, decimal_places=4, default=0
    )
    limit_price = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True
    )
    execution_status = models.CharField(
        max_length=20,
        choices=LegExecutionStatus.choices,
        default=LegExecutionStatus.PENDING,
    )
    leg_snapshot = models.JSONField(default=dict)
    executed_at = models.DateTimeField(null=True, blank=True)
    remarks = models.TextField(blank=True, default="")

    class Meta:
        db_table = "trade_execution_legs"
        ordering = ["trade_execution", "leg_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["trade_execution", "leg_number"],
                name="uq_exec_leg_number",
            )
        ]
        indexes = [
            models.Index(
                fields=["trade_execution", "leg_number"],
                name="idx_exec_leg_num",
            ),
            models.Index(fields=["execution_status"], name="idx_exec_leg_status"),
        ]

    def __str__(self) -> str:
        return (
            f"{self.trade_execution.execution_code} Leg#{self.leg_number} "
            f"({self.filled_quantity}/{self.requested_quantity})"
        )

class DailyEntryBudget(models.Model):
    """Conservative per-investor, per-IST-day new-entry authorization ledger."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    day = models.DateField()
    committed = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "day"], name="unique_daily_entry_budget")]


class StrategyQuantityLimit(models.Model):
    """Organization admin's maximum initial shares or lots per strategy entry."""
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE)
    strategy_code = models.SlugField(max_length=60)
    max_quantity = models.PositiveIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "strategy_code"], name="unique_strategy_quantity_limit")]
