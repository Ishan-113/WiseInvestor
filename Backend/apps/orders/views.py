"""DRF API views for broker orders, order sync, and cancellation."""
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.analytics.services import _account_relation_q
from apps.brokers.account_capabilities import account_capabilities
from apps.executions.services import reconcile_execution
from apps.orders.models import BrokerOrder, BrokerOrderEvent
from apps.orders.serializers import BrokerOrderSerializer
from apps.organizations.context import resolve_organization_scope
from common import api_schema as schema
from common.exceptions import NotFoundError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsVerifiedUser, is_platform_super_admin
from common.utilities import success_response
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.factory import BrokerAdapterFactory


def _scoped_orders_qs(request):
    org, include_unscoped = resolve_organization_scope(request)
    standalone_only = org is None and not is_platform_super_admin(request.user)
    qs = BrokerOrder.objects.filter(user_broker_account__user=request.user)
    if org is not None or standalone_only:
        qs = qs.filter(
            _account_relation_q(
                "user_broker_account__",
                organization=org,
                include_unscoped=include_unscoped,
                standalone_only=standalone_only,
            )
        )
    return qs


class BrokerOrderListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Orders"],
        summary="List user broker orders",
        responses={200: BrokerOrderSerializer(many=True)},
    )
    def get(self, request):
        qs = (
            _scoped_orders_qs(request)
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
            _scoped_orders_qs(request)
            .filter(id=order_id)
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
        responses={200: schema.success("BrokerOrderCancel", BrokerOrderSerializer())},
        request=None,
    )
    def post(self, request, order_id: int):
        order = (
            _scoped_orders_qs(request)
            .filter(id=order_id)
            .select_related("user_broker_account__broker", "trade_execution_leg__trade_execution")
            .first()
        )
        if order is None:
            raise NotFoundError("Broker order not found.", code="ORDER_NOT_FOUND")

        adapter = BrokerAdapterFactory.get_adapter_for_account(order.user_broker_account)
        caps = adapter.get_capabilities(order.user_broker_account.broker.configuration)
        if not account_capabilities(order.user_broker_account)["orders"] or not caps.order_cancel:
            raise BrokerOperationNotSupportedError(
                message=(
                    f"{order.user_broker_account.broker.broker_name} is read-only "
                    "and does not support order cancellation."
                ),
                code="BROKER_TRADING_NOT_SUPPORTED",
            )
        snapshot = order.trade_execution_leg.trade_execution.recommendation_snapshot
        if snapshot.get("order_session") == "AMO" and order.user_broker_account.broker.broker_code == "ZERODHA":
            resp = adapter.cancel_order(order.broker_order_id, after_market=True)
        else:
            resp = adapter.cancel_order(order.broker_order_id)
        with transaction.atomic():
            fresh = BrokerOrder.objects.select_for_update().get(pk=order.pk)
            prev = fresh.order_status
            # A cancel acknowledgement is not a fill or cancellation report.
            BrokerOrderEvent.objects.create(
                broker_order=fresh,
                event_type="ORDER_CANCEL_REQUESTED",
                previous_status=prev,
                new_status=fresh.order_status,
                raw_response=resp.raw_response,
            )
        reconcile_execution(execution=order.trade_execution_leg.trade_execution)
        order.refresh_from_db()
        return success_response(
            data=BrokerOrderSerializer(order).data,
            message=f"Order status: {order.order_status}.",
        )
