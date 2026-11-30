"""DRF API views for broker orders, order sync, and cancellation."""
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.executions.services import reconcile_execution
from apps.orders.models import BrokerOrder, BrokerOrderEvent
from apps.orders.serializers import BrokerOrderSerializer
from common.exceptions import NotFoundError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsVerifiedUser
from common.utilities import success_response
from integrations.brokers.factory import BrokerAdapterFactory


class BrokerOrderListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Orders"],
        summary="List user broker orders",
        responses={200: BrokerOrderSerializer(many=True)},
    )
    def get(self, request):
        qs = (
            BrokerOrder.objects.filter(user_broker_account__user=request.user)
            .select_related("user_broker_account__broker")
            .prefetch_related("fills", "events")
        )
        order_status = request.query_params.get("status")
        if order_status:
            qs = qs.filter(order_status__iexact=order_status.strip())
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            BrokerOrderSerializer(page, many=True).data
        )


class BrokerOrderDetailView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Orders"],
        summary="Get broker order details, fills, and events",
        responses={200: BrokerOrderSerializer},
    )
    def get(self, request, order_id: int):
        order = (
            BrokerOrder.objects.filter(
                id=order_id, user_broker_account__user=request.user
            )
            .select_related("user_broker_account__broker")
            .prefetch_related("fills", "events")
            .first()
        )
        if order is None:
            raise NotFoundError("Broker order not found.", code="ORDER_NOT_FOUND")
        return success_response(data=BrokerOrderSerializer(order).data)


class BrokerOrderCancelView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Orders"],
        summary="Cancel an open broker order",
        responses={200: BrokerOrderSerializer},
    )
    def post(self, request, order_id: int):
        order = (
            BrokerOrder.objects.filter(
                id=order_id, user_broker_account__user=request.user
            )
            .select_related("user_broker_account__broker", "trade_execution_leg__trade_execution")
            .first()
        )
        if order is None:
            raise NotFoundError("Broker order not found.", code="ORDER_NOT_FOUND")

        adapter = BrokerAdapterFactory.get_adapter_for_account(order.user_broker_account)
        resp = adapter.cancel_order(order.broker_order_id)
        prev = order.order_status
        order.order_status = resp.order_status
        order.pending_quantity = resp.pending_quantity
        order.rejection_reason = resp.rejection_reason
        order.save()
        BrokerOrderEvent.objects.create(
            broker_order=order,
            event_type="ORDER_CANCEL_REQUESTED",
            previous_status=prev,
            new_status=resp.order_status,
            raw_response=resp.raw_response,
        )
        reconcile_execution(execution=order.trade_execution_leg.trade_execution)
        order.refresh_from_db()
        return success_response(
            data=BrokerOrderSerializer(order).data,
            message=f"Order status: {order.order_status}.",
        )
