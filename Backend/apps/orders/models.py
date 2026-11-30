"""BrokerOrder, BrokerOrderFill, and BrokerOrderEvent models."""
from django.db import models
from django.db.models import Q


class BrokerOrder(models.Model):
    class OrderStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        OPEN = "OPEN", "Open"
        PARTIAL = "PARTIAL", "Partially Filled"
        COMPLETE = "COMPLETE", "Complete"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.BigAutoField(primary_key=True)
    trade_execution_leg = models.ForeignKey(
        "executions.TradeExecutionLeg",
        on_delete=models.PROTECT,
        related_name="broker_orders",
    )
    user_broker_account = models.ForeignKey(
        "brokers.UserBrokerAccount",
        on_delete=models.PROTECT,
        related_name="broker_orders",
    )
    broker_order_id = models.CharField(max_length=100, blank=True, default="")
    exchange_order_id = models.CharField(max_length=100, blank=True, default="")
    order_tag = models.CharField(max_length=100, blank=True, default="")
    trading_symbol = models.CharField(max_length=100)
    transaction_type = models.CharField(max_length=10)
    order_type = models.CharField(max_length=16, default="MARKET")
    product_type = models.CharField(max_length=16, default="MIS")
    quantity = models.PositiveIntegerField()
    filled_quantity = models.PositiveIntegerField(default=0)
    pending_quantity = models.PositiveIntegerField(default=0)
    price = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    trigger_price = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True
    )
    average_price = models.DecimalField(max_digits=16, decimal_places=4, default=0)
    order_status = models.CharField(
        max_length=20, choices=OrderStatus.choices, default=OrderStatus.PENDING
    )
    rejection_reason = models.TextField(blank=True, default="")
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "broker_orders"
        ordering = ["-submitted_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user_broker_account", "broker_order_id"],
                condition=Q(broker_order_id__isnull=False) & ~Q(broker_order_id=""),
                name="uq_broker_order_acct_order_id",
            )
        ]
        indexes = [
            models.Index(
                fields=["user_broker_account", "broker_order_id"],
                name="idx_bo_acct_order_id",
            ),
            models.Index(fields=["order_status"], name="idx_bo_status"),
            models.Index(fields=["submitted_at"], name="idx_bo_submitted_at"),
        ]

    def __str__(self) -> str:
        return f"{self.broker_order_id or self.id} ({self.order_status})"


class BrokerOrderFill(models.Model):
    """Individual trade fill against a BrokerOrder."""

    id = models.BigAutoField(primary_key=True)
    broker_order = models.ForeignKey(
        BrokerOrder,
        on_delete=models.CASCADE,
        related_name="fills",
    )
    broker_trade_id = models.CharField(max_length=100)
    fill_quantity = models.PositiveIntegerField()
    fill_price = models.DecimalField(max_digits=16, decimal_places=4)
    exchange_timestamp = models.DateTimeField()
    brokerage = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    charges = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "broker_order_fills"
        ordering = ["exchange_timestamp"]
        constraints = [
            models.UniqueConstraint(
                fields=["broker_order", "broker_trade_id"],
                name="uq_broker_order_fill_trade",
            )
        ]
        indexes = [
            models.Index(
                fields=["broker_order", "exchange_timestamp"],
                name="idx_bof_order_ts",
            )
        ]


class BrokerOrderEvent(models.Model):
    """Immutable raw audit trail for order submissions and broker updates."""

    id = models.BigAutoField(primary_key=True)
    broker_order = models.ForeignKey(
        BrokerOrder,
        on_delete=models.CASCADE,
        related_name="events",
    )
    event_type = models.CharField(max_length=40)
    previous_status = models.CharField(max_length=20, blank=True, default="")
    new_status = models.CharField(max_length=20)
    raw_response = models.JSONField(default=dict)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "broker_order_events"
        ordering = ["received_at"]
