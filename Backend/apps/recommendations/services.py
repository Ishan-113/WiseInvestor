"""Recommendation business logic, versioning, status workflow, and CSV/Excel import."""
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import io
from zipfile import ZipFile

from django.conf import settings

from django.db import transaction

from apps.instruments.models import Exchange, Instrument
from apps.recommendations.models import (
    Recommendation,
    RecommendationHistory,
    RecommendationLeg,
    RecommendationOutcome,
)
from common.exceptions import ValidationError
from common.utilities import generate_reference_code

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    Recommendation.Status.DRAFT: {
        Recommendation.Status.REVIEW,
        Recommendation.Status.PUBLISHED,
        Recommendation.Status.CANCELLED,
    },
    Recommendation.Status.REVIEW: {
        Recommendation.Status.DRAFT,
        Recommendation.Status.PUBLISHED,
        Recommendation.Status.CANCELLED,
    },
    Recommendation.Status.PUBLISHED: {
        Recommendation.Status.ACTIVE,
        Recommendation.Status.PAUSED,
        Recommendation.Status.CLOSED,
        Recommendation.Status.CANCELLED,
    },
    Recommendation.Status.ACTIVE: {
        Recommendation.Status.PAUSED,
        Recommendation.Status.CLOSED,
        Recommendation.Status.CANCELLED,
    },
    Recommendation.Status.PAUSED: {
        Recommendation.Status.ACTIVE,
        Recommendation.Status.CLOSED,
        Recommendation.Status.CANCELLED,
    },
    Recommendation.Status.CLOSED: set(),
    Recommendation.Status.CANCELLED: set(),
}

DEFAULT_MAX_RECOMMENDATION_LEGS = 10


def _get_max_legs(organization=None) -> int:
    try:
        from apps.configuration.models import SystemSetting

        setting = None
        if organization is not None:
            setting = SystemSetting.objects.filter(
                organization=organization,
                setting_key="max_recommendation_legs",
            ).first()
        if setting is None:
            setting = SystemSetting.objects.filter(
                organization__isnull=True,
                setting_key="max_recommendation_legs",
            ).first()
        if setting and isinstance(setting.setting_value, dict):
            return int(setting.setting_value.get("value", DEFAULT_MAX_RECOMMENDATION_LEGS))
    except Exception:
        pass
    return DEFAULT_MAX_RECOMMENDATION_LEGS


def serialize_recommendation_snapshot(rec: Recommendation) -> dict:
    """Create a JSON-serializable immutable snapshot of a recommendation and its legs."""
    legs = [
        {
            "id": leg.id,
            "leg_number": leg.leg_number,
            "instrument_id": leg.instrument_id,
            "trading_symbol": leg.instrument.trading_symbol,
            "exchange_code": leg.instrument.exchange.exchange_code,
            "lot_size": leg.instrument.lot_size,
            "tick_size": str(leg.instrument.tick_size),
            "transaction_type": leg.transaction_type,
            "product_type": leg.product_type,
            "quantity_type": (
                RecommendationLeg.QuantityType.UNITS
                if rec.category == Recommendation.Category.EQUITY
                or leg.instrument.instrument_type == Instrument.InstrumentType.EQ
                else leg.quantity_type
            ),
            "recommended_quantity": leg.recommended_quantity,
            "entry_price_min": str(leg.entry_price_min)
            if leg.entry_price_min is not None
            else None,
            "entry_price_max": str(leg.entry_price_max)
            if leg.entry_price_max is not None
            else None,
            "target_price": str(leg.target_price)
            if leg.target_price is not None
            else None,
            "stop_loss_price": str(leg.stop_loss_price)
            if leg.stop_loss_price is not None
            else None,
            "leg_status": leg.leg_status,
            "notes": leg.notes,
        }
        for leg in rec.legs.select_related("instrument__exchange").order_by("leg_number")
    ]
    return {
        "recommendation_code": rec.recommendation_code,
        "investor_defined_quantity": rec.investor_defined_quantity,
        "title": rec.title,
        "description": rec.description,
        "strategy_type": rec.strategy_type,
        "category": rec.category,
        "underlying_symbol": rec.underlying_symbol,
        "exchange_code": rec.exchange.exchange_code,
        "expiry_date": rec.expiry_date.isoformat() if rec.expiry_date else None,
        "target_value": str(rec.target_value) if rec.target_value is not None else None,
        "stop_loss_value": str(rec.stop_loss_value)
        if rec.stop_loss_value is not None
        else None,
        "risk_level": rec.risk_level,
        "estimated_capital": str(rec.estimated_capital)
        if rec.estimated_capital is not None
        else None,
        "validity": rec.validity,
        "recommendation_type": rec.recommendation_type,
        "visibility": rec.visibility,
        "status": rec.status,
        "version": rec.version,
        "legs": legs,
    }


def _validate_legs_payload(
    legs_data: list[dict], organization=None, category: str | None = None
) -> None:
    if not legs_data:
        raise ValidationError(
            message="Every recommendation must contain at least one leg (BR-001).",
            code="EMPTY_LEGS",
        )
    max_legs = _get_max_legs(organization=organization)
    if len(legs_data) > max_legs:
        raise ValidationError(
            message=f"Recommendation cannot exceed {max_legs} legs (BR-002).",
            code="MAX_LEGS_EXCEEDED",
        )
    seen_numbers = set()
    for idx, leg in enumerate(legs_data, start=1):
        leg_num = leg.get("leg_number") or idx
        if leg_num in seen_numbers:
            raise ValidationError(
                message=f"Duplicate leg_number {leg_num}.",
                code="DUPLICATE_LEG_NUMBER",
            )
        seen_numbers.add(leg_num)
        inst = leg.get("instrument")
        if category == Recommendation.Category.EQUITY or (
            inst is not None
            and getattr(inst, "instrument_type", None) == Instrument.InstrumentType.EQ
        ):
            leg["quantity_type"] = RecommendationLeg.QuantityType.UNITS
        p_min = leg.get("entry_price_min")
        p_max = leg.get("entry_price_max")
        if p_min is not None and p_max is not None and p_min > p_max:
            raise ValidationError(
                message=f"Leg {leg_num}: entry_price_min cannot exceed entry_price_max.",
                code="INVALID_ENTRY_RANGE",
            )


def create_recommendation(
    *,
    created_by,
    validated_data: dict,
    legs_data: list[dict],
    organization=None,
    scanner_hybrid=False,
) -> Recommendation:
    _validate_legs_payload(
        legs_data,
        organization=organization,
        category=validated_data.get("category"),
    )

    rec_type = validated_data.get(
        "recommendation_type", Recommendation.RecommendationType.LIVE
    )
    requested_status = validated_data.get("status", Recommendation.Status.DRAFT)
    if (
        rec_type == Recommendation.RecommendationType.HISTORICAL
        and requested_status in {Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE}
    ):
        raise ValidationError(
            message="Historical recommendations cannot be published as live recommendations (BR-009).",
            code="HISTORICAL_LIVE_FORBIDDEN",
        )

    code = validated_data.get("recommendation_code") or generate_reference_code("REC")
    from .hybrid_v55.review import HYBRID_PREFIX
    if code.upper().startswith(HYBRID_PREFIX) and (
        not scanner_hybrid or requested_status != Recommendation.Status.DRAFT
    ):
        raise ValidationError(message="Hybrid recommendations are created by the scanner.",
                              code="HYBRID_SCANNER_REQUIRED")
    now = datetime.now(timezone.utc)

    with transaction.atomic():
        rec = Recommendation.objects.create(
            organization=organization,
            recommendation_code=code,
            created_by=created_by,
            published_at=now
            if requested_status
            in {Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE}
            else None,
            **{k: v for k, v in validated_data.items() if k != "recommendation_code"},
        )
        for idx, leg_item in enumerate(legs_data, start=1):
            leg_fields = dict(leg_item)
            leg_fields.setdefault("leg_number", idx)
            RecommendationLeg.objects.create(recommendation=rec, **leg_fields)

    return rec


def update_recommendation(
    *,
    recommendation: Recommendation,
    updated_by,
    validated_data: dict,
    legs_data: list[dict] | None = None,
    change_reason: str = "",
) -> Recommendation:
    if recommendation.status in {
        Recommendation.Status.CLOSED,
        Recommendation.Status.CANCELLED,
    }:
        raise ValidationError(
            message="Closed or cancelled recommendations cannot be edited.",
            code="RECOMMENDATION_IMMUTABLE",
        )

    from .hybrid_v55.review import HYBRID_PREFIX
    code = recommendation.recommendation_code
    new_code = validated_data.get("recommendation_code", code)
    if new_code != code and any(str(value).upper().startswith(HYBRID_PREFIX) for value in (code, new_code)):
        raise ValidationError(message="Hybrid recommendation identity cannot change.", code="RECOMMENDATION_IMMUTABLE")

    previous_snapshot = serialize_recommendation_snapshot(recommendation)

    caller_rec = recommendation
    with transaction.atomic():
        for field, value in validated_data.items():
            setattr(recommendation, field, value)

        if legs_data is not None:
            effective_category = validated_data.get("category", recommendation.category)
            _validate_legs_payload(
                legs_data,
                organization=recommendation.organization,
                category=effective_category,
            )
            recommendation.legs.all().delete()
            for idx, leg_item in enumerate(legs_data, start=1):
                leg_fields = dict(leg_item)
                leg_fields.setdefault("leg_number", idx)
                RecommendationLeg.objects.create(
                    recommendation=recommendation, **leg_fields
                )

        recommendation.version += 1
        recommendation.save()
        if caller_rec is not recommendation:
            caller_rec.version = recommendation.version
            caller_rec.status = recommendation.status
            caller_rec.published_at = recommendation.published_at
            caller_rec.closed_at = recommendation.closed_at

        updated_snapshot = serialize_recommendation_snapshot(recommendation)
        RecommendationHistory.objects.create(
            recommendation=recommendation,
            version_number=recommendation.version,
            previous_data=previous_snapshot,
            updated_data=updated_snapshot,
            change_reason=change_reason or "Recommendation updated",
            changed_by=updated_by,
        )

    return recommendation


def transition_recommendation_status(
    *,
    recommendation: Recommendation,
    target_status: str,
    actor,
    reason: str = "",
) -> Recommendation:
    current = recommendation.status
    if target_status == current:
        return recommendation

    allowed = ALLOWED_STATUS_TRANSITIONS.get(current, set())
    if target_status not in allowed:
        raise ValidationError(
            message=f"Invalid status transition from {current} to {target_status}.",
            code="INVALID_STATUS_TRANSITION",
        )

    if (
        recommendation.recommendation_type == Recommendation.RecommendationType.HISTORICAL
        and target_status in {Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE}
    ):
        raise ValidationError(
            message="Historical recommendations cannot be published as live recommendations (BR-009).",
            code="HISTORICAL_LIVE_FORBIDDEN",
        )

    if target_status in {Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE}:
        if not recommendation.legs.exists():
            raise ValidationError(
                message="Cannot publish a recommendation with zero legs (BR-001).",
                code="EMPTY_LEGS",
            )

    previous_snapshot = serialize_recommendation_snapshot(recommendation)
    now = datetime.now(timezone.utc)

    caller_rec = recommendation
    with transaction.atomic():
        from .hybrid_v55 import review as hybrid
        if (target_status in {Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE}
                and recommendation.recommendation_code.upper().startswith(hybrid.HYBRID_PREFIX)):
            from .v55.portal import _analyst_kite_membership
            recommendation = Recommendation.objects.select_for_update().get(pk=recommendation.pk)
            now = hybrid.paper.now()
            if (not getattr(settings, "HYBRID_KITE_PIPELINE_ENABLED", False)
                    or recommendation.status != current or not recommendation.organization_id
                    or not _analyst_kite_membership(actor, recommendation.organization)
                    or not hybrid.publication_is_current(recommendation, now)):
                raise ValidationError(message="A verified analyst and a current Hybrid scanner observation are required.",
                                      code="HYBRID_PUBLICATION_UNAVAILABLE")
            previous_snapshot = serialize_recommendation_snapshot(recommendation)
        recommendation.status = target_status
        if (
            target_status in {Recommendation.Status.PUBLISHED, Recommendation.Status.ACTIVE}
            and recommendation.published_at is None
        ):
            recommendation.published_at = now
            recommendation.legs.filter(
                leg_status=RecommendationLeg.LegStatus.PENDING
            ).update(leg_status=RecommendationLeg.LegStatus.ACTIVE)
        elif target_status in {Recommendation.Status.CLOSED, Recommendation.Status.CANCELLED}:
            recommendation.closed_at = now
            leg_target = (
                RecommendationLeg.LegStatus.CLOSED
                if target_status == Recommendation.Status.CLOSED
                else RecommendationLeg.LegStatus.CANCELLED
            )
            recommendation.legs.exclude(
                leg_status__in=[
                    RecommendationLeg.LegStatus.CLOSED,
                    RecommendationLeg.LegStatus.CANCELLED,
                ]
            ).update(leg_status=leg_target)

        recommendation.version += 1
        recommendation.save()
        if caller_rec is not recommendation:
            caller_rec.version = recommendation.version
            caller_rec.status = recommendation.status
            caller_rec.published_at = recommendation.published_at
            caller_rec.closed_at = recommendation.closed_at

        RecommendationHistory.objects.create(
            recommendation=recommendation,
            version_number=recommendation.version,
            previous_data=previous_snapshot,
            updated_data=serialize_recommendation_snapshot(recommendation),
            change_reason=reason or f"Status transition {current} -> {target_status}",
            changed_by=actor,
        )

    return recommendation


def _parse_decimal(val, default=None) -> Decimal | None:
    if val is None or str(val).strip() == "":
        return default
    try:
        value = Decimal(str(val).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(f"Invalid decimal value: {val}") from exc
    if not value.is_finite():
        raise ValidationError("Numeric values must be finite.")
    return value


# These limits are deployment-overridable Django settings. The ordinary upload
# importer is not intended for archival-scale ingestion.
def _import_limit(name, default):
    return getattr(settings, f"HISTORICAL_IMPORT_MAX_{name}", default)


def _import_too_large():
    return ValidationError(
        "Historical import exceeds the file, workbook or table limits.",
        code="IMPORT_LIMIT_EXCEEDED",
    )


def _invalid_import():
    return ValidationError(
        "Upload a valid UTF-8 CSV or XLSX workbook.",
        code="INVALID_IMPORT_FILE",
    )


def _bounded_import_bytes(uploaded_file, max_bytes):
    # Do not rely on the declared multipart size or a caller-provided size.
    if getattr(uploaded_file, "size", 0) > max_bytes:
        raise _import_too_large()
    buffer = bytearray()
    while True:
        chunk = uploaded_file.read(min(64 * 1024, max_bytes + 1 - len(buffer)))
        if not chunk:
            return bytes(buffer)
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise _import_too_large()


def _read_tabular_rows(uploaded_file) -> list[dict]:
    filename = (getattr(uploaded_file, "name", "") or "").lower()
    if not filename.endswith((".csv", ".xlsx")):
        raise ValidationError(
            "Historical imports require a .csv or .xlsx file.",
            code="UNSUPPORTED_IMPORT_FILE",
        )
    max_rows = _import_limit("ROWS", 20_000)
    max_columns = _import_limit("COLUMNS", 128)
    max_cells = _import_limit("CELLS", 500_000)

    def check_row(index, values, total_cells):
        if index > max_rows or len(values) > max_columns or total_cells > max_cells:
            raise _import_too_large()

    # The parser may raise several different exceptions for damaged data or
    # malformed workbook XML. Convert parser errors only, not import writes.
    try:
        raw_bytes = _bounded_import_bytes(uploaded_file, _import_limit("BYTES", 8 * 1024 * 1024))
        if filename.endswith(".xlsx"):
            # Check ZIP expansion and member count before openpyxl parses XML.
            with ZipFile(io.BytesIO(raw_bytes)) as archive:
                members = archive.infolist()
                if (len(members) > _import_limit("ZIP_ENTRIES", 256)
                        or sum(member.file_size for member in members)
                        > _import_limit("ZIP_BYTES", 64 * 1024 * 1024)):
                    raise _import_too_large()
                if any(member.flag_bits & 1 for member in members):
                    raise _invalid_import()

            # Excel support remains lazy; never evaluate formulas, preserve
            # existing cached-value/blank-row semantics and close on errors.
            import openpyxl

            wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
            try:
                ws = wb.active
                if ((ws.max_column or 0) > max_columns
                        or (ws.max_row or 0) > max_rows + 1):
                    raise _import_too_large()
                rows_iter = ws.iter_rows(values_only=True)
                header = next(rows_iter, ())
                if not header:
                    return []
                total_cells = len(header)
                check_row(0, header, total_cells)
                headers = [str(h).strip() if h is not None else "" for h in header]
                rows = []
                for index, row_vals in enumerate(rows_iter, 1):
                    total_cells += len(row_vals)
                    check_row(index, row_vals, total_cells)
                    if not any(row_vals):
                        continue
                    rows.append(dict(zip(headers, row_vals)))
                return rows
            finally:
                wb.close()

        text = raw_bytes.decode("utf-8-sig")
        if "\x00" in text:
            raise _invalid_import()
        reader = csv.DictReader(io.StringIO(text), strict=True)
        header = reader.fieldnames or []
        total_cells = len(header)
        check_row(0, header, total_cells)
        rows = []
        for index, row in enumerate(reader, 1):
            # DictReader collects surplus fields under None. Count and bound
            # those fields rather than silently truncating an over-wide row.
            width = len(header) + len(row.get(None, ()))
            total_cells += width
            if index > max_rows or width > max_columns or total_cells > max_cells:
                raise _import_too_large()
            rows.append(dict(row))
        return rows
    except ValidationError:
        raise
    except (MemoryError, RecursionError):
        # Resource exhaustion should not be disguised as a successful import.
        raise _import_too_large() from None
    except Exception:
        raise _invalid_import() from None


def bulk_import_historical_recommendations(*, uploaded_file, actor, organization=None) -> dict:
    """
    Bulk import historical recommendations and multi-leg outcomes from CSV or XLSX.
    Rows sharing the same `recommendation_code` are grouped into one multi-leg
    HISTORICAL recommendation.
    """
    rows = _read_tabular_rows(uploaded_file)
    if not rows:
        raise ValidationError(
            message="Uploaded import file contains no data rows.",
            code="EMPTY_IMPORT_FILE",
        )

    grouped: dict[str, list[dict]] = {}
    for idx, row in enumerate(rows, start=2):
        code = str(row.get("recommendation_code") or "").strip()
        if not code:
            raise ValidationError(
                message=f"Row {idx}: `recommendation_code` is required.",
                code="IMPORT_ROW_ERROR",
            )
        grouped.setdefault(code, []).append(row)

    created_codes: list[str] = []
    now = datetime.now(timezone.utc)

    with transaction.atomic():
        for code, group_rows in grouped.items():
            if Recommendation.objects.filter(recommendation_code=code).exists():
                raise ValidationError(
                    message=f"Recommendation code '{code}' already exists.",
                    code="DUPLICATE_RECOMMENDATION_CODE",
                )
            head = group_rows[0]
            exch_code = str(head.get("exchange_code") or "NSE").strip().upper()
            exchange, _ = Exchange.objects.get_or_create(
                exchange_code=exch_code,
                defaults={"exchange_name": exch_code},
            )
            outcome_date_raw = str(head.get("outcome_date") or now.date().isoformat()).strip()[:10]
            outcome_date = datetime.strptime(outcome_date_raw, "%Y-%m-%d").date()

            rec = Recommendation.objects.create(
                organization=organization,
                recommendation_code=code,
                title=str(head.get("title") or code).strip(),
                description=str(head.get("description") or "").strip(),
                strategy_type=str(head.get("strategy_type") or "CUSTOM").strip().upper(),
                category=str(head.get("category") or "OPTIONS").strip().upper(),
                underlying_symbol=str(head.get("underlying_symbol") or "").strip().upper(),
                exchange=exchange,
                risk_level=str(head.get("risk_level") or "MEDIUM").strip().upper(),
                validity=str(head.get("validity") or "INTRADAY").strip().upper(),
                recommendation_type=Recommendation.RecommendationType.HISTORICAL,
                visibility=str(head.get("visibility") or "FREE").strip().upper(),
                status=Recommendation.Status.CLOSED,
                published_at=now,
                closed_at=now,
                created_by=actor,
            )

            for leg_idx, r in enumerate(group_rows, start=1):
                leg_exch_code = str(r.get("exchange_code") or exch_code).strip().upper()
                leg_exch, _ = Exchange.objects.get_or_create(
                    exchange_code=leg_exch_code,
                    defaults={"exchange_name": leg_exch_code},
                )
                symbol = str(r.get("trading_symbol") or "").strip().upper()
                if not symbol:
                    raise ValidationError(
                        message=f"Recommendation {code} leg {leg_idx}: `trading_symbol` is required.",
                        code="IMPORT_ROW_ERROR",
                    )
                inst, _ = Instrument.objects.get_or_create(
                    exchange=leg_exch,
                    trading_symbol=symbol,
                    defaults={
                        "underlying_symbol": rec.underlying_symbol or symbol,
                        "instrument_type": str(r.get("instrument_type") or "EQ").strip().upper(),
                        "lot_size": int(r.get("lot_size") or 1),
                    },
                )
                RecommendationLeg.objects.create(
                    recommendation=rec,
                    leg_number=int(r.get("leg_number") or leg_idx),
                    instrument=inst,
                    transaction_type=str(r.get("transaction_type") or "BUY").strip().upper(),
                    product_type=str(r.get("product_type") or "MIS").strip().upper(),
                    quantity_type=(
                        RecommendationLeg.QuantityType.UNITS
                        if rec.category == Recommendation.Category.EQUITY
                        or inst.instrument_type == Instrument.InstrumentType.EQ
                        else str(r.get("quantity_type") or "LOTS").strip().upper()
                    ),
                    recommended_quantity=int(r.get("recommended_quantity") or 1),
                    entry_price_min=_parse_decimal(r.get("entry_price_min")),
                    entry_price_max=_parse_decimal(r.get("entry_price_max")),
                    target_price=_parse_decimal(r.get("target_price")),
                    stop_loss_price=_parse_decimal(r.get("stop_loss_price")),
                    leg_status=RecommendationLeg.LegStatus.CLOSED,
                    notes=str(r.get("notes") or "").strip(),
                )

            gross_pnl = _parse_decimal(head.get("gross_pnl"), Decimal("0.00"))
            net_pnl = _parse_decimal(head.get("net_pnl"), gross_pnl)
            outcome_type = str(head.get("outcome_type") or "").strip().upper()
            if not outcome_type:
                if net_pnl > 0:
                    outcome_type = RecommendationOutcome.OutcomeType.PROFIT
                elif net_pnl < 0:
                    outcome_type = RecommendationOutcome.OutcomeType.LOSS
                else:
                    outcome_type = RecommendationOutcome.OutcomeType.BREAKEVEN

            RecommendationOutcome.objects.create(
                recommendation=rec,
                outcome_type=outcome_type,
                actual_entry_value=_parse_decimal(head.get("actual_entry_value"), Decimal("0.00")),
                actual_exit_value=_parse_decimal(head.get("actual_exit_value"), Decimal("0.00")),
                gross_pnl=gross_pnl,
                net_pnl=net_pnl,
                outcome_date=outcome_date,
                verification_status=RecommendationOutcome.VerificationStatus.HISTORICAL_REPORTED,
                source=str(head.get("source") or "BULK_IMPORT").strip(),
                notes=str(head.get("outcome_notes") or "").strip(),
            )
            created_codes.append(rec.recommendation_code)

    return {
        "imported_count": len(created_codes),
        "recommendation_codes": created_codes,
    }
