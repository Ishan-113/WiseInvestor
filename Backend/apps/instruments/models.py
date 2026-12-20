"""Exchange, Instrument, and BrokerInstrument models."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from common.utilities import decrypt_secret, encrypt_secret


class Exchange(models.Model):
    """Canonical securities exchanges (NSE, BSE, NFO)."""

    class ExchangeCode(models.TextChoices):
        NSE = "NSE", "NSE"
        BSE = "BSE", "BSE"
        NFO = "NFO", "NFO"
        BFO = "BFO", "BFO"
        CDS = "CDS", "CDS"
        MCX = "MCX", "MCX"
        BCD = "BCD", "BCD"
        MF = "MF", "MF"

    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exchanges",
    )
    exchange_code = models.CharField(
        max_length=16, choices=ExchangeCode.choices, unique=True
    )
    exchange_name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "exchanges"
        ordering = ["exchange_code"]

    def __str__(self) -> str:
        return self.exchange_code


class Instrument(models.Model):
    """Broker-independent canonical tradable instrument definition."""

    class InstrumentType(models.TextChoices):
        EQ = "EQ", "Equity"
        FUT = "FUT", "Futures"
        CE = "CE", "Call Option"
        PE = "PE", "Put Option"
        INDEX = "INDEX", "Index"

    class OptionType(models.TextChoices):
        CE = "CE", "Call (CE)"
        PE = "PE", "Put (PE)"

    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="instruments",
    )
    exchange = models.ForeignKey(
        Exchange,
        on_delete=models.PROTECT,
        related_name="instruments",
    )
    instrument_token = models.CharField(max_length=64, blank=True, default="")
    trading_symbol = models.CharField(max_length=80)
    underlying_symbol = models.CharField(max_length=50)
    company_name = models.CharField(max_length=160, blank=True, default="")
    series = models.CharField(max_length=16, blank=True, default="")
    security_code = models.CharField(max_length=32, blank=True, default="")
    isin = models.CharField(max_length=20, blank=True, default="")
    instrument_type = models.CharField(
        max_length=10, choices=InstrumentType.choices, default=InstrumentType.EQ
    )
    segment = models.CharField(max_length=32, blank=True, default="EQUITY")
    expiry_date = models.DateField(null=True, blank=True)
    strike_price = models.DecimalField(
        max_digits=14, decimal_places=4, null=True, blank=True
    )
    option_type = models.CharField(
        max_length=4, choices=OptionType.choices, blank=True, default=""
    )
    lot_size = models.PositiveIntegerField(default=1)
    tick_size = models.DecimalField(
        max_digits=10, decimal_places=4, default=Decimal("0.0500")
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "instruments"
        ordering = ["exchange", "trading_symbol"]
        constraints = [
            models.UniqueConstraint(
                fields=["exchange", "trading_symbol"],
                name="uq_instruments_exchange_symbol",
            ),
            models.CheckConstraint(
                check=Q(lot_size__gte=1),
                name="chk_instruments_lot_size_positive",
            ),
            models.CheckConstraint(
                check=Q(tick_size__gt=Decimal("0")),
                name="chk_instruments_tick_size_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=["underlying_symbol", "instrument_type"],
                name="idx_inst_underlying_type",
            ),
            models.Index(fields=["expiry_date"], name="idx_inst_expiry"),
        ]

    def __str__(self) -> str:
        return f"{self.exchange.exchange_code}:{self.trading_symbol}"


class BrokerInstrument(models.Model):
    """
    Effective-dated mapping from canonical WiseInvestor `Instrument` to
    broker-specific tokens and trading symbols.
    """

    id = models.BigAutoField(primary_key=True)
    broker = models.ForeignKey(
        "brokers.Broker",
        on_delete=models.CASCADE,
        related_name="broker_instruments",
    )
    instrument = models.ForeignKey(
        Instrument,
        on_delete=models.CASCADE,
        related_name="broker_mappings",
    )
    broker_instrument_token = models.CharField(max_length=100)
    broker_exchange_token = models.CharField(max_length=100, blank=True, default="")
    broker_trading_symbol = models.CharField(max_length=100)
    # Retained for existing databases only; quote reads and master imports ignore it.
    last_price = models.DecimalField(
        max_digits=16, decimal_places=4, null=True, blank=True
    )
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "broker_instruments"
        ordering = ["-effective_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["broker", "instrument", "effective_from"],
                name="uq_broker_instrument_effective",
            )
        ]
        indexes = [
            models.Index(
                fields=["broker", "broker_instrument_token"],
                name="idx_bi_broker_token",
            )
        ]

    def __str__(self) -> str:
        return f"{self.broker.broker_code}:{self.broker_trading_symbol}"


class ZerodhaInstrumentSync(models.Model):
    class SyncStatus(models.TextChoices):
        NEVER = "NEVER", "Never synced"
        SUCCESS = "SUCCESS", "Successful"
        FAILED = "FAILED", "Failed"

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    access_token_encrypted = models.TextField(blank=True, default="")
    token_expires_at = models.DateTimeField(null=True, blank=True)
    zerodha_user_id = models.CharField(max_length=64, blank=True, default="")
    authorized_at = models.DateTimeField(null=True, blank=True)
    authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="zerodha_instrument_authorizations",
    )
    pending_state_hash = models.CharField(max_length=64, blank=True, default="")
    pending_state_expires_at = models.DateTimeField(null=True, blank=True)
    pending_started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="zerodha_instrument_auth_attempts",
    )
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_sync_status = models.CharField(
        max_length=16, choices=SyncStatus.choices, default=SyncStatus.NEVER
    )
    last_sync_count = models.PositiveIntegerField(default=0)
    last_sync_error = models.CharField(max_length=240, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "zerodha_instrument_sync"

    @property
    def has_valid_token(self) -> bool:
        return bool(
            self.access_token_encrypted
            and self.token_expires_at
            and self.token_expires_at > timezone.now()
        )

    def set_access_token(self, access_token: str) -> None:
        self.access_token_encrypted = encrypt_secret(access_token)

    def get_access_token(self) -> str:
        return decrypt_secret(self.access_token_encrypted)
