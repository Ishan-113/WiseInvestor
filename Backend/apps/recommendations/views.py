"""Subscriber and Admin/Analyst API views for recommendations."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.views import APIView

from apps.audit.services import log_admin_action
from apps.executions import services as execution_services
from apps.executions.serializers import ExecuteRecommendationSerializer, TradeExecutionSerializer
from apps.organizations.context import resolve_organization_scope
from apps.organizations.models import OrganizationMembership
from apps.recommendations import services
from apps.recommendations.models import Recommendation, RecommendationOutcome
from apps.recommendations.serializers import (
    AdminRecommendationWriteSerializer,
    RecommendationDetailSerializer,
    RecommendationHistorySerializer,
    RecommendationOutcomeSerializer,
    RecommendationSummarySerializer,
    RecommendationTransitionSerializer,
)
from apps.subscriptions.services import user_has_entitlement
from apps.subscriptions.strategy_access import restricted_strategy_memberships
from common import api_schema as schema
from common.exceptions import NotFoundError, SubscriptionRequiredError, ValidationError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsAdminOrResearchAnalyst, IsVerifiedUser, get_user_roles, is_platform_super_admin
from common.utilities import get_client_ip, success_response


def _check_rec_access(user, rec: Recommendation) -> bool:
    if rec.visibility == Recommendation.Visibility.FREE:
        return True
    return user_has_entitlement(
        user,
        required_plan_code=(
            rec.required_plan_code
            if rec.visibility == Recommendation.Visibility.PLAN
            else None
        ),
        organization_id=rec.organization_id,
    )


def _recommendation_list_access(user):
    """Reuse identical entitlement decisions within one recommendation list request."""
    decisions = {}

    def has_access(rec):
        if rec.visibility == Recommendation.Visibility.FREE:
            return True
        plan_code = rec.required_plan_code if rec.visibility == Recommendation.Visibility.PLAN else None
        # The existing entitlement service treats an empty plan code as general premium access.
        key = (rec.organization_id, plan_code or None)
        if key not in decisions:
            decisions[key] = _check_rec_access(user, rec)
        return decisions[key]

    return has_access


def _get_subscriber_recommendations_qs(request, *, include_scanner_review=False):
    qs = (
        Recommendation.objects.exclude(
            status__in=[Recommendation.Status.DRAFT, Recommendation.Status.REVIEW]
        )
        .select_related("exchange", "organization")
        .prefetch_related("legs")
    )
    from .v55.review import PREFIX, HYBRID_PREFIX, AUTO_REASON
    from .hybrid_v55.order_review import assigned
    from .hybrid_v55.publication import review_enabled
    if not is_platform_super_admin(request.user):
        restricted_orgs = restricted_strategy_memberships(request.user).values("organization_id")
        qs = qs.exclude(recommendation_code__startswith=PREFIX, organization_id__in=restricted_orgs)
    org, _ = resolve_organization_scope(request)
    if not include_scanner_review or not org:
        qs = qs.exclude(recommendation_code__startswith=PREFIX, history__change_reason=AUTO_REASON)
    if org is not None:
        qs=qs.filter(organization=org)
        if not (include_scanner_review and review_enabled(org) and assigned(request.user,org)
                and user_has_entitlement(request.user,organization_id=org.pk)):
            qs=qs.exclude(recommendation_code__startswith=HYBRID_PREFIX)
        return qs
    qs=qs.exclude(recommendation_code__startswith=HYBRID_PREFIX)
    member_orgs = OrganizationMembership.objects.filter(
        user=request.user, is_active=True, organization__is_active=True,
    ).values("organization_id")
    return qs.filter(Q(organization__is_active=True) | Q(organization__isnull=True)).filter(
        ~Q(recommendation_code__startswith=PREFIX) | Q(organization_id__in=member_orgs)
    )


def _get_admin_recommendations_qs(request):
    qs = Recommendation.objects.select_related(
        "exchange", "organization"
    ).prefetch_related("legs__instrument__exchange", "outcomes")
    org = getattr(request, "organization", None)
    if org is not None:
        qs = qs.filter(organization=org)
    return qs


def _get_admin_recommendation(request, rec_id: int) -> Recommendation:
    rec = _get_admin_recommendations_qs(request).filter(id=rec_id).first()
    if rec is None:
        raise NotFoundError("Recommendation not found.", code="RECOMMENDATION_NOT_FOUND")
    return rec


def _retain_recent_recommendations(qs, now):
    """Hide cards seven days after actual expiry without deleting audit or execution records."""
    cutoff = now - timedelta(days=7)
    # Date-only expiry lasts through the NSE calendar day (IST).
    cutoff_day = cutoff.astimezone(ZoneInfo("Asia/Kolkata")).date()
    expired_long_ago = Q(entry_end__lte=cutoff) | Q(expiry_date__lt=cutoff_day)
    # Preserve the explicit Cancelled state, not an expired recommendation card.
    return qs.exclude(expired_long_ago & ~Q(status=Recommendation.Status.CANCELLED))


class RecommendationListView(APIView):
    """Browse recommendations; expired cards remain visible for seven days."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Recommendations"],
        summary="List recommendations",
        responses={200: RecommendationSummarySerializer(many=True)},
    )
    def get(self, request):
        qs = _retain_recent_recommendations(_get_subscriber_recommendations_qs(request), timezone.now())
        rec_type = request.query_params.get("recommendation_type")
        category = request.query_params.get("category")
        strategy_type = request.query_params.get("strategy_type")
        rec_status = request.query_params.get("status")
        visibility = request.query_params.get("visibility")
        underlying = request.query_params.get("underlying")

        if rec_type:
            qs = qs.filter(recommendation_type__iexact=rec_type.strip())
        if category:
            qs = qs.filter(category__iexact=category.strip())
        if strategy_type:
            qs = qs.filter(strategy_type__iexact=strategy_type.strip())
        if rec_status:
            qs = qs.filter(status__iexact=rec_status.strip())
        if visibility:
            qs = qs.filter(visibility__iexact=visibility.strip())
        if underlying:
            qs = qs.filter(underlying_symbol__icontains=underlying.strip())

        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = RecommendationSummarySerializer(
            page,
            many=True,
            context={"has_access_fn": _recommendation_list_access(request.user)},
        )
        return paginator.get_paginated_response(serializer.data)


class RecommendationDetailView(APIView):
    """View full multi-leg strategy details (enforces BR-011 subscription entitlement)."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Recommendations"],
        summary="Get recommendation detail & legs",
        responses={200: RecommendationDetailSerializer},
    )
    def get(self, request, rec_id: int):
        rec = (
            _get_subscriber_recommendations_qs(request,include_scanner_review=True)
            .prefetch_related("legs__instrument__exchange", "outcomes")
            .filter(id=rec_id)
            .first()
        )
        if rec is None:
            raise NotFoundError("Recommendation not found.", code="RECOMMENDATION_NOT_FOUND")

        from .v55 import review
        if rec.recommendation_code.startswith(review.HYBRID_PREFIX) or review.automatic_review(rec):
            if not review.review_is_current(rec, request.user, review.paper.now()):
                raise NotFoundError("Recommendation not found.",code="RECOMMENDATION_NOT_FOUND")

        if not _check_rec_access(request.user, rec):
            raise SubscriptionRequiredError(
                message="An active premium subscription is required to view this recommendation (BR-011).",
                code="PREMIUM_SUBSCRIPTION_REQUIRED",
            )

        if request.query_params.get("preview") == "v55-size":
            from .v55 import sizing
            org, include_unscoped = resolve_organization_scope(request)
            try:
                raw_account = request.query_params.get("account_id", "")
                account_id = int(raw_account) if raw_account.isascii() and raw_account.isdecimal() and len(raw_account) <= 18 else None
            except (TypeError, ValueError):
                account_id = None
            response = success_response(data=sizing.quote(rec, request.user, account_id, org, include_unscoped))
            response["Cache-Control"] = "private, no-store"
            return response
        if request.query_params.get("preview") == "kite-exits":
            from apps.executions.kite_replay import preview
            return success_response(data={"preview": "\n\n".join(preview(leg) for leg in rec.legs.all())})
        response = success_response(data=RecommendationDetailSerializer(rec).data)
        if review.guarded_code(rec.recommendation_code):
            response["Cache-Control"] = "private, no-store"
        return response


class RecommendationExecuteView(APIView):
    """Initiate a multi-leg execution batch for a live recommendation."""

    permission_classes = [IsVerifiedUser]
    throttle_scope = "order_execute"

    @extend_schema(
        tags=["Recommendations", "Executions"],
        summary="Execute a recommendation",
        request=ExecuteRecommendationSerializer,
        responses={201: TradeExecutionSerializer},
    )
    def post(self, request, rec_id: int):
        org, include_unscoped = resolve_organization_scope(request)
        rec = _get_subscriber_recommendations_qs(request,include_scanner_review=True).filter(id=rec_id).first()
        if rec is None:
            raise NotFoundError("Recommendation not found.", code="RECOMMENDATION_NOT_FOUND")

        serializer = ExecuteRecommendationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        idem_key = (
            request.headers.get("Idempotency-Key") or data.get("idempotency_key") or ""
        ).strip()

        if data.get("recommendation_version", rec.version) != rec.version:
            raise ValidationError(message="The recommendation changed. Refresh and review the new prices.",
                                  code="RECOMMENDATION_CHANGED")
        execution, created = execution_services.initiate_execution(
            user=request.user,
            recommendation=rec,
            idempotency_key=idem_key,
            execution_mode=data["execution_mode"],
            order_session=data["order_session"],
            user_broker_account_id=data.get("user_broker_account_id"),
            lots=data.get("lots", 1),
            leg_overrides=data.get("leg_overrides", []),
            manual_fills=data.get("manual_fills", []),
            organization=org,
            include_unscoped=include_unscoped,
            standalone_only=(org is None and not is_platform_super_admin(request.user)),
            v55_size_ticket=data.get("v55_size_ticket", ""),
        )
        return success_response(
            data=TradeExecutionSerializer(execution).data,
            message="Execution batch initiated."
            if created
            else "Idempotent replay: returning existing execution batch.",
            status_code=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


# ==============================================================================
# Admin & Research Analyst Views (BR-010, Multi-Organization Scoped)
# ==============================================================================


class AdminRecommendationListCreateView(APIView):
    permission_classes = [IsAdminOrResearchAnalyst]

    @extend_schema(
        tags=["Admin - Recommendations"],
        summary="List all recommendations (Admin/Analyst)",
        responses={200: RecommendationDetailSerializer(many=True)},
    )
    def get(self, request):
        qs = _get_admin_recommendations_qs(request)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            RecommendationDetailSerializer(page, many=True).data
        )

    @extend_schema(
        tags=["Admin - Recommendations"],
        summary="Create recommendation with legs (Admin/Analyst)",
        request=AdminRecommendationWriteSerializer,
        responses={201: RecommendationDetailSerializer},
    )
    def post(self, request):
        if not is_platform_super_admin(request.user):
            org = getattr(request, "organization", None)
            is_analyst = False
            if org is not None:
                is_analyst = OrganizationMembership.objects.filter(
                    organization=org,
                    user=request.user,
                    is_active=True,
                    role__role_name="RESEARCH_ANALYST",
                ).exists()
            else:
                is_analyst = "RESEARCH_ANALYST" in get_user_roles(request.user)
            if not is_analyst:
                raise PermissionDenied(
                    "Organisation Admins cannot create recommendations. Only authorised Research Analysts may create recommendations."
                )

        serializer = AdminRecommendationWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        legs_data = data.pop("legs", [])
        data.pop("change_reason", None)
        org = getattr(request, "organization", None)

        rec = services.create_recommendation(
            created_by=request.user,
            validated_data=data,
            legs_data=legs_data,
            organization=org,
        )
        log_admin_action(
            actor=request.user,
            organization=org,
            action="RECOMMENDATION_CREATE",
            entity_type="Recommendation",
            entity_id=str(rec.id),
            after_data=services.serialize_recommendation_snapshot(rec),
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=RecommendationDetailSerializer(rec).data,
            message="Recommendation created.",
            status_code=status.HTTP_201_CREATED,
        )


class AdminRecommendationDetailView(APIView):
    permission_classes = [IsAdminOrResearchAnalyst]

    @extend_schema(
        tags=["Admin - Recommendations"],
        summary="Get recommendation (Admin/Analyst)",
        responses={200: RecommendationDetailSerializer},
    )
    def get(self, request, rec_id: int):
        rec = _get_admin_recommendation(request, rec_id)
        return success_response(data=RecommendationDetailSerializer(rec).data)

    @extend_schema(
        tags=["Admin - Recommendations"],
        summary="Update recommendation & version history (Admin/Analyst)",
        request=AdminRecommendationWriteSerializer,
        responses={200: RecommendationDetailSerializer},
    )
    def put(self, request, rec_id: int):
        rec = _get_admin_recommendation(request, rec_id)
        serializer = AdminRecommendationWriteSerializer(
            rec, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        legs_data = data.pop("legs", None)
        reason = data.pop("change_reason", "")
        before = services.serialize_recommendation_snapshot(rec)

        rec = services.update_recommendation(
            recommendation=rec,
            updated_by=request.user,
            validated_data=data,
            legs_data=legs_data,
            change_reason=reason,
        )
        log_admin_action(
            actor=request.user,
            organization=rec.organization or getattr(request, "organization", None),
            action="RECOMMENDATION_UPDATE",
            entity_type="Recommendation",
            entity_id=str(rec.id),
            before_data=before,
            after_data=services.serialize_recommendation_snapshot(rec),
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=RecommendationDetailSerializer(rec).data,
            message="Recommendation updated.",
        )


class AdminRecommendationTransitionView(APIView):
    permission_classes = [IsAdminOrResearchAnalyst]

    @extend_schema(
        tags=["Admin - Recommendations"],
        summary="Transition recommendation lifecycle status",
        request=RecommendationTransitionSerializer,
        responses={200: RecommendationDetailSerializer},
    )
    def post(self, request, rec_id: int):
        rec = _get_admin_recommendation(request, rec_id)
        serializer = RecommendationTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        before = services.serialize_recommendation_snapshot(rec)

        rec = services.transition_recommendation_status(
            recommendation=rec,
            target_status=serializer.validated_data["target_status"],
            actor=request.user,
            reason=serializer.validated_data.get("reason", ""),
        )
        log_admin_action(
            actor=request.user,
            organization=rec.organization or getattr(request, "organization", None),
            action=f"RECOMMENDATION_STATUS_{rec.status}",
            entity_type="Recommendation",
            entity_id=str(rec.id),
            before_data=before,
            after_data=services.serialize_recommendation_snapshot(rec),
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=RecommendationDetailSerializer(rec).data,
            message=f"Recommendation transitioned to {rec.status}.",
        )


class AdminRecommendationHistoryView(APIView):
    permission_classes = [IsAdminOrResearchAnalyst]

    @extend_schema(
        tags=["Admin - Recommendations"],
        summary="Get recommendation version history",
        responses={200: RecommendationHistorySerializer(many=True)},
    )
    def get(self, request, rec_id: int):
        rec = _get_admin_recommendation(request, rec_id)
        history = rec.history.select_related("changed_by")
        return success_response(
            data=RecommendationHistorySerializer(history, many=True).data
        )


class AdminRecommendationOutcomeView(APIView):
    permission_classes = [IsAdminOrResearchAnalyst]

    @extend_schema(
        tags=["Admin - Recommendations"],
        summary="Record historical/closed outcome for a recommendation",
        request=RecommendationOutcomeSerializer,
        responses={201: RecommendationOutcomeSerializer},
    )
    def post(self, request, rec_id: int):
        rec = _get_admin_recommendation(request, rec_id)
        serializer = RecommendationOutcomeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        outcome = RecommendationOutcome.objects.create(
            recommendation=rec,
            verified_by=request.user,
            **serializer.validated_data,
        )
        return success_response(
            data=RecommendationOutcomeSerializer(outcome).data,
            message="Outcome recorded.",
            status_code=status.HTTP_201_CREATED,
        )


class AdminHistoricalBulkImportView(APIView):
    permission_classes = [IsAdminOrResearchAnalyst]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        tags=["Admin - Recommendations"],
        summary="Bulk import historical recommendations from CSV or XLSX",
        request=inline_serializer(name="HistoricalFile", fields={
            "file": serializers.FileField(),
        }),
        responses={201: schema.success("HistoricalImport",
            imported_count=serializers.IntegerField(),
            recommendation_codes=serializers.ListField(child=serializers.CharField()))},
    )
    def post(self, request):
        uploaded_file = request.FILES.get("file")
        if uploaded_file is None:
            raise ValidationError(
                message="Multipart file field `file` (.csv or .xlsx) is required.",
                code="MISSING_IMPORT_FILE",
            )
        org = getattr(request, "organization", None)
        result = services.bulk_import_historical_recommendations(
            uploaded_file=uploaded_file, actor=request.user, organization=org
        )
        log_admin_action(
            actor=request.user,
            organization=org,
            action="HISTORICAL_RECOMMENDATIONS_IMPORT",
            entity_type="Recommendation",
            entity_id="BULK",
            after_data=result,
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=result,
            message=f"Imported {result['imported_count']} historical recommendations.",
            status_code=status.HTTP_201_CREATED,
        )
