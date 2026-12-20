"""App-wide Zerodha login and instrument-catalog synchronization."""
from __future__ import annotations

import csv
import hashlib
import io
import re
import secrets
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from apps.brokers.models import Broker
from apps.instruments.models import (
    BrokerInstrument,
    Exchange,
    Instrument,
    ZerodhaInstrumentSync,
)
from apps.organizations.portal_utils import is_valid_superadmin_user
from common.exceptions import BrokerIntegrationError
from integrations.brokers.exceptions import (
    BrokerConfigurationError,
    BrokerSessionExpiredError,
)
from integrations.brokers.zerodha import compute_zerodha_token_expiry
from integrations.brokers.zerodha_client import ZerodhaKiteClient

AUTH_STATE_PREFIX = "wi_instrument_sync:"
AUTH_STATE_SALT = "wiseinvestor.zerodha.instrument-sync"
AUTH_STATE_MAX_AGE_SECONDS = 600
SYNC_STATE_ID = 1
IMPORT_BATCH_SIZE = 500

EXCHANGE_NAMES = {
    "NSE": "National Stock Exchange",
    "BSE": "Bombay Stock Exchange",
    "NFO": "NSE Futures & Options",
    "BFO": "BSE Futures & Options",
    "CDS": "Currency Derivatives",
    "MCX": "Multi Commodity Exchange",
    "BCD": "BSE Currency Derivatives",
    "MF": "Mutual Funds",
}

REQUIRED_CSV_COLUMNS = {
    "instrument_token",
    "exchange_token",
    "tradingsymbol",
    "name",
    "last_price",
    "expiry",
    "strike",
    "tick_size",
    "lot_size",
    "instrument_type",
    "segment",
    "exchange",
}


def has_zerodha_app_credentials() -> bool:
    api_key = str(getattr(settings, "ZERODHA_API_KEY", "") or "").strip()
    api_secret = str(getattr(settings, "ZERODHA_API_SECRET", "") or "").strip()
    return bool(
        api_key
        and not api_key.lower().startswith("replace-with-")
        and not any(char.isspace() for char in api_key)
        and api_secret
        and not api_secret.lower().startswith("replace-with-")
        and not any(char.isspace() for char in api_secret)
    )


def _client() -> ZerodhaKiteClient:
    if not has_zerodha_app_credentials():
        raise BrokerConfigurationError(
            message="Set the app-wide Zerodha API key and secret in Backend/.env.",
            code="BROKER_CREDENTIALS_REQUIRED",
        )
    api_key = str(settings.ZERODHA_API_KEY).strip()
    api_secret = str(settings.ZERODHA_API_SECRET).strip()
    return ZerodhaKiteClient(
        api_key=api_key,
        api_secret=api_secret,
        api_base_url=getattr(settings, "ZERODHA_API_BASE_URL", "https://api.kite.trade"),
        login_url=getattr(
            settings, "ZERODHA_LOGIN_URL", "https://kite.zerodha.com/connect/login"
        ),
        timeout_seconds=getattr(settings, "ZERODHA_TIMEOUT_SECONDS", 10.0),
        rate_limit_rps=getattr(settings, "ZERODHA_RATE_LIMIT_RPS", 10),
    )


def get_zerodha_sync_state() -> ZerodhaInstrumentSync:
    state, _ = ZerodhaInstrumentSync.objects.get_or_create(pk=SYNC_STATE_ID)
    return state


def is_zerodha_instrument_auth_state(state: str) -> bool:
    return (state or "").startswith(AUTH_STATE_PREFIX)


def start_zerodha_instrument_authorization(user) -> str:
    client = _client()
    payload = {
        "user_id": user.pk,
        "nonce": secrets.token_urlsafe(24),
    }
    state = AUTH_STATE_PREFIX + signing.dumps(payload, salt=AUTH_STATE_SALT)
    sync_state = get_zerodha_sync_state()
    sync_state.pending_state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    sync_state.pending_state_expires_at = timezone.now() + timedelta(
        seconds=AUTH_STATE_MAX_AGE_SECONDS
    )
    sync_state.pending_started_by = user
    sync_state.save(
        update_fields=[
            "pending_state_hash",
            "pending_state_expires_at",
            "pending_started_by",
            "updated_at",
        ]
    )
    return client.build_login_url(state=state)


def _claim_authorization_state(state: str):
    if not is_zerodha_instrument_auth_state(state):
        raise BrokerIntegrationError(
            message="Invalid Zerodha instrument authorization state.",
            code="BROKER_AUTHENTICATION_FAILED",
        )
    try:
        payload = signing.loads(
            state[len(AUTH_STATE_PREFIX) :],
            salt=AUTH_STATE_SALT,
            max_age=AUTH_STATE_MAX_AGE_SECONDS,
        )
    except signing.BadSignature as exc:
        raise BrokerIntegrationError(
            message="Zerodha instrument authorization expired. Start login again.",
            code="BROKER_AUTHENTICATION_FAILED",
        ) from exc

    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    with transaction.atomic():
        sync_state = (
            ZerodhaInstrumentSync.objects.select_for_update()
            .filter(pk=SYNC_STATE_ID)
            .select_related("pending_started_by")
            .first()
        )
        if (
            sync_state is None
            or not sync_state.pending_state_hash
            or not secrets.compare_digest(sync_state.pending_state_hash, state_hash)
            or sync_state.pending_state_expires_at is None
            or sync_state.pending_state_expires_at <= timezone.now()
            or not isinstance(payload, dict)
            or str(payload.get("user_id")) != str(sync_state.pending_started_by_id)
            or not payload.get("nonce")
        ):
            raise BrokerIntegrationError(
                message="Zerodha instrument authorization expired. Start login again.",
                code="BROKER_AUTHENTICATION_FAILED",
            )
        operator = sync_state.pending_started_by
        sync_state.pending_state_hash = ""
        sync_state.pending_state_expires_at = None
        sync_state.pending_started_by = None
        sync_state.save(
            update_fields=[
                "pending_state_hash",
                "pending_state_expires_at",
                "pending_started_by",
                "updated_at",
            ]
        )

    if not is_valid_superadmin_user(operator):
        raise BrokerIntegrationError(
            message="The authorizing Super Admin account is no longer active.",
            code="BROKER_AUTHENTICATION_FAILED",
        )
    return operator


def cancel_zerodha_instrument_authorization(state: str) -> None:
    _claim_authorization_state(state)


def complete_zerodha_instrument_authorization(
    *, state: str, request_token: str
) -> ZerodhaInstrumentSync:
    operator = _claim_authorization_state(state)
    response = _client().exchange_request_token(request_token=request_token)
    access_token = str(response.get("access_token") or "").strip()
    if not access_token:
        raise BrokerIntegrationError(
            message="Zerodha authorization did not return an access token.",
            code="BROKER_AUTHENTICATION_FAILED",
        )

    sync_state = get_zerodha_sync_state()
    sync_state.set_access_token(access_token)
    sync_state.token_expires_at = compute_zerodha_token_expiry()
    sync_state.zerodha_user_id = str(response.get("user_id") or "").strip()[:64]
    sync_state.authorized_at = timezone.now()
    sync_state.authorized_by = operator
    sync_state.last_sync_error = ""
    sync_state.save(
        update_fields=[
            "access_token_encrypted",
            "token_expires_at",
            "zerodha_user_id",
            "authorized_at",
            "authorized_by",
            "last_sync_error",
            "updated_at",
        ]
    )
    return sync_state


def _decimal(value: str, *, column: str, allow_zero: bool = True) -> Decimal:
    try:
        result = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise BrokerIntegrationError(
            message=f"Zerodha instrument dump has an invalid {column} value.",
            code="BROKER_MALFORMED_RESPONSE",
        ) from exc
    if not result.is_finite() or result < 0 or (not allow_zero and result == 0):
        raise BrokerIntegrationError(
            message=f"Zerodha instrument dump has an invalid {column} value.",
            code="BROKER_MALFORMED_RESPONSE",
        )
    return result


def _underlying_symbol(trading_symbol: str, instrument_type: str) -> str:
    if instrument_type in {Instrument.InstrumentType.EQ, Instrument.InstrumentType.INDEX}:
        return trading_symbol
    match = re.search(r"\d{2}[A-Z]{3}|\d{6}", trading_symbol.upper())
    return trading_symbol[: match.start()].rstrip("-_") if match else trading_symbol


def parse_zerodha_instrument_dump(csv_text: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO((csv_text or "").lstrip("\ufeff")))
    columns = {str(column or "").strip().lower() for column in (reader.fieldnames or [])}
    if not REQUIRED_CSV_COLUMNS.issubset(columns):
        raise BrokerIntegrationError(
            message="Zerodha instrument dump is missing required columns.",
            code="BROKER_MALFORMED_RESPONSE",
        )

    records: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for line_number, raw in enumerate(reader, start=2):
        if not raw or not any(str(value or "").strip() for value in raw.values()):
            continue
        row = {
            str(key or "").strip().lower(): str(value or "").strip()
            for key, value in raw.items()
            if key is not None
        }
        exchange_code = row["exchange"].upper()
        if exchange_code not in EXCHANGE_NAMES:
            raise BrokerIntegrationError(
                message=(
                    f"Zerodha instrument dump contains unsupported exchange "
                    f"'{exchange_code}' at row {line_number}."
                ),
                code="BROKER_MALFORMED_RESPONSE",
            )
        trading_symbol = row["tradingsymbol"].upper()
        instrument_token = row["instrument_token"]
        if not trading_symbol or not instrument_token:
            raise BrokerIntegrationError(
                message=f"Zerodha instrument dump has an incomplete row at {line_number}.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        key = (exchange_code, trading_symbol)
        if key in seen:
            raise BrokerIntegrationError(
                message="Zerodha instrument dump contains duplicate exchange/symbol rows.",
                code="BROKER_MALFORMED_RESPONSE",
            )
        seen.add(key)

        raw_type = row["instrument_type"].upper()
        segment = row["segment"].upper()
        instrument_type = (
            Instrument.InstrumentType.INDEX
            if raw_type == "EQ" and "INDICES" in segment
            else raw_type
        )
        if instrument_type not in Instrument.InstrumentType.values:
            raise BrokerIntegrationError(
                message=f"Zerodha instrument dump has an unsupported type at row {line_number}.",
                code="BROKER_MALFORMED_RESPONSE",
            )

        expiry_value = row["expiry"]
        try:
            expiry_date = date.fromisoformat(expiry_value) if expiry_value else None
            lot_size = int(row["lot_size"])
        except (ValueError, TypeError) as exc:
            raise BrokerIntegrationError(
                message=f"Zerodha instrument dump has invalid contract data at row {line_number}.",
                code="BROKER_MALFORMED_RESPONSE",
            ) from exc
        if instrument_type == Instrument.InstrumentType.INDEX and lot_size < 1:
            lot_size = 1
        if lot_size < 1:
            raise BrokerIntegrationError(
                message=f"Zerodha instrument dump has an invalid lot size at row {line_number}.",
                code="BROKER_MALFORMED_RESPONSE",
            )

        strike_value = _decimal(row["strike"], column="strike")
        tick_size = _decimal(row["tick_size"], column="tick_size", allow_zero=False)
        last_price = _decimal(row["last_price"], column="last_price")
        underlying = _underlying_symbol(trading_symbol, instrument_type)
        company_name = row["name"][:160] or underlying[:160]
        records.append(
            {
                "exchange_code": exchange_code,
                "exchange_name": EXCHANGE_NAMES[exchange_code],
                "trading_symbol": trading_symbol,
                "underlying_symbol": underlying[:50],
                "company_name": company_name,
                "series": raw_type[:16],
                "instrument_type": instrument_type,
                "segment": segment[:32] or exchange_code,
                "expiry_date": expiry_date,
                "strike_price": strike_value or None,
                "option_type": (
                    instrument_type
                    if instrument_type in {
                        Instrument.InstrumentType.CE,
                        Instrument.InstrumentType.PE,
                    }
                    else ""
                ),
                "lot_size": lot_size,
                "tick_size": tick_size,
                "is_active": True,
                "broker_instrument_token": instrument_token[:100],
                "broker_exchange_token": row["exchange_token"][:100],
                "broker_trading_symbol": trading_symbol[:100],
                "last_price": last_price,
            }
        )

    if not records:
        raise BrokerIntegrationError(
            message="Zerodha instrument dump did not contain any instruments.",
            code="BROKER_MALFORMED_RESPONSE",
        )
    return records


def _close_effective_mapping(mapping: BrokerInstrument, sync_date: date) -> None:
    mapping.is_active = False
    mapping.effective_to = (
        sync_date if mapping.effective_from >= sync_date else sync_date - timedelta(days=1)
    )


def _sync_records(records: list[dict[str, Any]], *, exchange_scope: str | None = None) -> int:
    sync_date = timezone.localdate()
    exchange_codes = sorted({row["exchange_code"] for row in records})
    exchanges = {}
    for code in exchange_codes:
        exchange, _ = Exchange.objects.get_or_create(
            exchange_code=code,
            defaults={"exchange_name": EXCHANGE_NAMES[code], "is_active": True},
        )
        if not exchange.is_active or exchange.exchange_name != EXCHANGE_NAMES[code]:
            exchange.exchange_name = EXCHANGE_NAMES[code]
            exchange.is_active = True
            exchange.save(update_fields=["exchange_name", "is_active"])
        exchanges[code] = exchange

    broker, _ = Broker.objects.get_or_create(
        organization=None,
        broker_code="ZERODHA",
        defaults={
            "broker_name": "Zerodha Kite Connect",
            "connection_mode": Broker.ConnectionMode.OAUTH,
            "is_active": True,
        },
    )

    mapping_qs = BrokerInstrument.objects.filter(broker=broker, is_active=True).only(
        "instrument_id",
        "broker_instrument_token",
        "broker_exchange_token",
        "broker_trading_symbol",
        "effective_from",
        "effective_to",
        "last_price",
    )
    if exchange_scope is not None:
        mapping_qs = mapping_qs.filter(instrument__exchange__exchange_code=exchange_scope)
    active_mappings = list(mapping_qs.order_by("instrument_id", "-effective_from", "-id"))
    mappings_by_instrument: dict[int, BrokerInstrument] = {}
    for mapping in active_mappings:
        mappings_by_instrument.setdefault(mapping.instrument_id, mapping)

    records_by_exchange: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        records_by_exchange.setdefault(record["exchange_code"], []).append(record)

    new_mappings: list[BrokerInstrument] = []
    changed_mappings: list[BrokerInstrument] = []
    current_instrument_ids: set[int] = set()
    kept_mapping_ids: set[int] = set()
    changed_mapping_ids: set[int] = set()

    with transaction.atomic():
        for exchange_code, exchange_records in records_by_exchange.items():
            exchange = exchanges[exchange_code]
            instrument_rows = [
                Instrument(
                    organization=None,
                    exchange=exchange,
                    trading_symbol=row["trading_symbol"],
                    underlying_symbol=row["underlying_symbol"],
                    company_name=row["company_name"],
                    series=row["series"],
                    instrument_type=row["instrument_type"],
                    segment=row["segment"],
                    expiry_date=row["expiry_date"],
                    strike_price=row["strike_price"],
                    option_type=row["option_type"],
                    lot_size=row["lot_size"],
                    tick_size=row["tick_size"],
                    is_active=True,
                )
                for row in exchange_records
            ]
            Instrument.objects.bulk_create(
                instrument_rows,
                update_conflicts=True,
                unique_fields=["exchange", "trading_symbol"],
                update_fields=[
                    "underlying_symbol",
                    "company_name",
                    "series",
                    "instrument_type",
                    "segment",
                    "expiry_date",
                    "strike_price",
                    "option_type",
                    "lot_size",
                    "tick_size",
                    "is_active",
                ],
                batch_size=IMPORT_BATCH_SIZE,
            )

            instrument_ids = dict(
                Instrument.objects.filter(exchange=exchange).order_by()
                .values_list("trading_symbol", "id")
            )
            for row in exchange_records:
                instrument_id = instrument_ids[row["trading_symbol"]]
                current_instrument_ids.add(instrument_id)
                previous = mappings_by_instrument.get(instrument_id)
                identity_changed = previous is not None and (
                    previous.broker_instrument_token
                    != row["broker_instrument_token"]
                    or previous.broker_exchange_token
                    != row["broker_exchange_token"]
                    or previous.broker_trading_symbol
                    != row["broker_trading_symbol"]
                )
                if identity_changed and previous.effective_from < sync_date:
                    _close_effective_mapping(previous, sync_date)
                    changed_mappings.append(previous)
                    changed_mapping_ids.add(previous.id)
                    previous = None
                if previous is None:
                    new_mappings.append(
                        BrokerInstrument(
                            broker=broker,
                            instrument_id=instrument_id,
                            broker_instrument_token=row["broker_instrument_token"],
                            broker_exchange_token=row["broker_exchange_token"],
                            broker_trading_symbol=row["broker_trading_symbol"],
                            last_price=row["last_price"],
                            effective_from=sync_date,
                            is_active=True,
                        )
                    )
                else:
                    kept_mapping_ids.add(previous.id)
                    if (
                        not identity_changed
                        and previous.last_price == row["last_price"]
                        and previous.effective_to is None
                    ):
                        continue
                    previous.broker_instrument_token = row[
                        "broker_instrument_token"
                    ]
                    previous.broker_exchange_token = row["broker_exchange_token"]
                    previous.broker_trading_symbol = row["broker_trading_symbol"]
                    previous.last_price = row["last_price"]
                    previous.is_active = True
                    previous.effective_to = None
                    changed_mappings.append(previous)

        for mapping in active_mappings:
            if mapping.id not in kept_mapping_ids and mapping.id not in changed_mapping_ids:
                _close_effective_mapping(mapping, sync_date)
                changed_mappings.append(mapping)
                changed_mapping_ids.add(mapping.id)
        if changed_mappings:
            BrokerInstrument.objects.bulk_update(
                changed_mappings,
                [
                    "broker_instrument_token",
                    "broker_exchange_token",
                    "broker_trading_symbol",
                    "last_price",
                    "effective_to",
                    "is_active",
                ],
                batch_size=IMPORT_BATCH_SIZE,
            )
        if new_mappings:
            BrokerInstrument.objects.bulk_create(
                new_mappings, batch_size=IMPORT_BATCH_SIZE
            )

        previous_instrument_ids = list({
            mapping.instrument_id for mapping in active_mappings
        } - current_instrument_ids)
        for offset in range(0, len(previous_instrument_ids), IMPORT_BATCH_SIZE):
            candidates = previous_instrument_ids[offset:offset + IMPORT_BATCH_SIZE]
            active_elsewhere = set(
                BrokerInstrument.objects.filter(instrument_id__in=candidates, is_active=True)
                .exclude(broker=broker)
                .values_list("instrument_id", flat=True)
            )
            stale_ids = set(candidates) - active_elsewhere
            if stale_ids:
                Instrument.objects.filter(id__in=stale_ids).update(is_active=False)

    return len(records)


@transaction.atomic
def sync_zerodha_derivatives(csv_text: str) -> int:
    """Refresh just the shared NSE futures/options catalog, not the equity master."""
    records = parse_zerodha_instrument_dump(csv_text)
    expected_types = {"FUT", "CE", "PE"}
    if (
        any(row["exchange_code"] != "NFO" for row in records)
        or {row["instrument_type"] for row in records} != expected_types
    ):
        raise BrokerIntegrationError(
            message="Kite did not return a complete NSE futures and options catalog. Nothing was changed.",
            code="BROKER_MALFORMED_RESPONSE",
        )
    if (
        Exchange.objects.filter(exchange_code="NFO", organization__isnull=False).exists()
        or Instrument.objects.filter(
            exchange__exchange_code="NFO", organization__isnull=False
        ).exists()
    ):
        raise BrokerIntegrationError(
            message="The NSE derivatives master contains organization-owned records. Nothing was changed.",
            code="BROKER_INVALID_CONFIGURATION",
        )
    return _sync_records(records, exchange_scope="NFO")


def sync_zerodha_instruments() -> int:
    sync_state = get_zerodha_sync_state()
    if not sync_state.has_valid_token:
        message = "Zerodha login has expired. Sign in again before syncing instruments."
        sync_state.last_sync_status = ZerodhaInstrumentSync.SyncStatus.FAILED
        sync_state.last_sync_error = message
        sync_state.save(update_fields=["last_sync_status", "last_sync_error", "updated_at"])
        raise BrokerSessionExpiredError(
            message=message,
            code="BROKER_RECONNECT_REQUIRED",
        )

    try:
        csv_text = _client().get_instruments(
            access_token=sync_state.get_access_token()
        )
        records = parse_zerodha_instrument_dump(csv_text)
        imported_count = _sync_records(records)
    except BrokerIntegrationError as exc:
        sync_state.last_sync_status = ZerodhaInstrumentSync.SyncStatus.FAILED
        sync_state.last_sync_error = exc.message[:240]
        if exc.code == "BROKER_RECONNECT_REQUIRED":
            sync_state.token_expires_at = timezone.now()
            sync_state.save(
                update_fields=[
                    "last_sync_status",
                    "last_sync_error",
                    "token_expires_at",
                    "updated_at",
                ]
            )
        else:
            sync_state.save(
                update_fields=["last_sync_status", "last_sync_error", "updated_at"]
            )
        raise

    sync_state.last_sync_at = timezone.now()
    sync_state.last_sync_status = ZerodhaInstrumentSync.SyncStatus.SUCCESS
    sync_state.last_sync_count = imported_count
    sync_state.last_sync_error = ""
    sync_state.save(
        update_fields=[
            "last_sync_at",
            "last_sync_status",
            "last_sync_count",
            "last_sync_error",
            "updated_at",
        ]
    )
    return imported_count
