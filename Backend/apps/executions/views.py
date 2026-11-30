"""DRF API views for execution history, details, and reconciliation."""
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.executions import services
from apps.executions.models import TradeExecution
from apps.executions.serializers import TradeExecutionSerializer
from common.exceptions import NotFoundError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsVerifiedUser
from common.utilities import success_response


class TradeExecutionListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Executions"],
        summary="List user trade executions",
        responses={200: TradeExecutionSerializer(many=True)},
    )
    def get(self, request):
        qs = (
            TradeExecution.objects.filter(user=request.user)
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
            TradeExecution.objects.filter(id=execution_id, user=request.user)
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
        responses={200: TradeExecutionSerializer},
    )
    def post(self, request, execution_id: int):
        execution = TradeExecution.objects.filter(
            id=execution_id, user=request.user
        ).first()
        if execution is None:
            raise NotFoundError("Execution not found.", code="EXECUTION_NOT_FOUND")
        updated = services.reconcile_execution(execution=execution)
        return success_response(
            data=TradeExecutionSerializer(updated).data,
            message="Execution reconciled with broker.",
        )
