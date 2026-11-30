"""URL routing for `/api/v1/orders/`."""
from django.urls import path

from apps.orders.views import (
    BrokerOrderCancelView,
    BrokerOrderDetailView,
    BrokerOrderListView,
)

app_name = "orders"

urlpatterns = [
    path("", BrokerOrderListView.as_view(), name="order-list"),
    path("<int:order_id>/", BrokerOrderDetailView.as_view(), name="order-detail"),
    path("<int:order_id>/cancel/", BrokerOrderCancelView.as_view(), name="order-cancel"),
]
