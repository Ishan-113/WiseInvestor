"""URL routing for `/api/v1/brokers/`."""
from django.urls import path

from apps.brokers.dhan_consent import DhanConsentView
from apps.brokers.groww_approval import GrowwApprovalView
from apps.brokers.upstox_personal import UpstoxPersonalView

from apps.brokers.views import (
    AdminBrokerListCreateView,
    BrokerAccountLimitView,
    BrokerCallbackRelayView,
    BrokerCallbackView,
    BrokerConnectView,
    BrokerCredentialsConnectView,
    BrokerListView,
    HostedBrokerCallbackView,
    UpstoxRegisteredIpView,
    UserBrokerAccountDetailView,
    UserBrokerAccountEventsView,
    UserBrokerAccountFundsView,
    UserBrokerAccountListView,
    UserBrokerAccountReconnectView,
    UserBrokerAccountSyncView,
    ZerodhaCredentialsView,
    ZerodhaSetupView,
)

app_name = "brokers"

urlpatterns = [
    path("upstox/personal/<str:stage>/", UpstoxPersonalView.as_view(), name="upstox-personal"),
    path("groww/approval/<str:stage>/", GrowwApprovalView.as_view(), name="groww-approval"),
    path("dhan/consent/<str:stage>/", DhanConsentView.as_view(), name="dhan-consent"),
    path("", BrokerListView.as_view(), name="broker-list"),
    path("connect/", BrokerConnectView.as_view(), name="broker-connect"),
    path(
        "credentials/connect/",
        BrokerCredentialsConnectView.as_view(),
        name="broker-credentials-connect",
    ),
    path("callback/", BrokerCallbackView.as_view(), name="broker-callback"),
    path(
        "callback/relay/",
        BrokerCallbackRelayView.as_view(),
        name="broker-callback-relay",
    ),
    path("callback/<str:provider>/", HostedBrokerCallbackView.as_view(), name="hosted-callback"),
    path("zerodha/setup/", ZerodhaSetupView.as_view(), name="zerodha-setup"),
    path(
        "zerodha/credentials/",
        ZerodhaCredentialsView.as_view(),
        name="zerodha-credentials",
    ),
    path("limits/", BrokerAccountLimitView.as_view(), name="account-limits"),
    path(
        "accounts/<int:account_id>/upstox/registered-ip/",
        UpstoxRegisteredIpView.as_view(),
        name="upstox-registered-ip",
    ),
    path("accounts/", UserBrokerAccountListView.as_view(), name="account-list"),
    path(
        "accounts/<int:account_id>/",
        UserBrokerAccountDetailView.as_view(),
        name="account-detail",
    ),
    path(
        "accounts/<int:account_id>/credentials/",
        ZerodhaCredentialsView.as_view(),
        name="account-credentials",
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
