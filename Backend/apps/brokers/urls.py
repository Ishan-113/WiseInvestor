"""URL routing for `/api/v1/brokers/`."""
from django.urls import path

from apps.brokers.views import (
    BrokerCallbackView,
    BrokerConnectView,
    BrokerListView,
    UserBrokerAccountDetailView,
    UserBrokerAccountFundsView,
    UserBrokerAccountListView,
)

app_name = "brokers"

urlpatterns = [
    path("", BrokerListView.as_view(), name="broker-list"),
    path("connect/", BrokerConnectView.as_view(), name="broker-connect"),
    path("callback/", BrokerCallbackView.as_view(), name="broker-callback"),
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
]
