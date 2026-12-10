"""URL routing for `/api/v1/brokers/`."""
from django.urls import path

from apps.brokers.views import (
    AdminBrokerListCreateView,
    BrokerAccountLimitView,
    BrokerCallbackView,
    BrokerConnectView,
    BrokerListView,
    UserBrokerAccountDetailView,
    UserBrokerAccountEventsView,
    UserBrokerAccountFundsView,
    UserBrokerAccountListView,
    UserBrokerAccountReconnectView,
    UserBrokerAccountSyncView,
)

app_name = "brokers"

urlpatterns = [
    path("", BrokerListView.as_view(), name="broker-list"),
    path("connect/", BrokerConnectView.as_view(), name="broker-connect"),
    path("callback/", BrokerCallbackView.as_view(), name="broker-callback"),
    path("limits/", BrokerAccountLimitView.as_view(), name="account-limits"),
    path("accounts/", UserBrokerAccountListView.as_view(), name="account-list"),
    path(
        "accounts/<int:account_id>/",
        UserBrokerAccountDetailView.as_view(),
        name="account-detail",
    ),
    path(
        "accounts/<int:account_id>/funds/",
        UserBrokerAccountFundsView.as_view(),
        name="account-funds",
    ),
    path(
        "accounts/<int:account_id>/sync/",
        UserBrokerAccountSyncView.as_view(),
        name="account-sync",
    ),
    path(
        "accounts/<int:account_id>/reconnect/",
        UserBrokerAccountReconnectView.as_view(),
        name="account-reconnect",
    ),
    path(
        "accounts/<int:account_id>/events/",
        UserBrokerAccountEventsView.as_view(),
        name="account-events",
    ),
    path(
        "admin/catalog/",
        AdminBrokerListCreateView.as_view(),
        name="admin-catalog",
    ),
]
