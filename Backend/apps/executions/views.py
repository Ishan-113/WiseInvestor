"""DRF API views for execution history, details, and reconciliation."""
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.analytics.services import _execution_org_q
from apps.executions import services
from apps.executions.models import TradeExecution
from apps.executions.serializers import TradeExecutionSerializer
from apps.organizations.context import resolve_organization_scope
from common import api_schema as schema
from common.exceptions import NotFoundError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsVerifiedUser, is_platform_super_admin
from common.utilities import success_response


def _scoped_executions_qs(request):
    org, include_unscoped = resolve_organization_scope(request)
    standalone_only = org is None and not is_platform_super_admin(request.user)
    qs = TradeExecution.objects.filter(user=request.user)
    if org is not None or standalone_only:
        qs = qs.filter(
            _execution_org_q(
                "",
                organization=org,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )
    return qs


class TradeExecutionListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Executions"],
        summary="List user trade executions",
        responses={200: TradeExecutionSerializer(many=True)},
    )
    def get(self, request):
        qs = (
            _scoped_executions_qs(request)
            .select_related("recommendation")
            .prefetch_related("legs__instrument__exchange")
        )
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            TradeExecutionSerializer(page, many=True).data
        )


class TradeExecutionDetailView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Executions"],
        summary="Get execution batch and per-leg status",
        responses={200: TradeExecutionSerializer},
    )
    def get(self, request, execution_id: int):
        execution = (
            _scoped_executions_qs(request)
            .filter(id=execution_id)
            .select_related("recommendation")
            .prefetch_related("legs__instrument__exchange")
            .first()
        )
        if execution is None:
            raise NotFoundError("Execution not found.", code="EXECUTION_NOT_FOUND")
        return success_response(data=TradeExecutionSerializer(execution).data)


class TradeExecutionReconcileView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Executions"],
        summary="Reconcile execution batch with broker order & trade books",
        responses={200: schema.success("TradeExecutionReconcile", TradeExecutionSerializer())},
        request=None,
    )
    def post(self, request, execution_id: int):
        execution = _scoped_executions_qs(request).filter(id=execution_id).first()
        if execution is None:
            raise NotFoundError("Execution not found.", code="EXECUTION_NOT_FOUND")
        updated = services.reconcile_execution(execution=execution)
        return success_response(
            data=TradeExecutionSerializer(updated).data,
            message="Execution reconciled with broker.",
        )
