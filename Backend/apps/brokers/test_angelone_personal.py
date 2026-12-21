from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.brokers.models import Broker, UserBrokerAccount
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member
from integrations.brokers.factory import BrokerAdapterFactory


@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev",
                   ANGELONE_CLIENT_LOCAL_IP="192.0.2.1", ANGELONE_CLIENT_PUBLIC_IP="192.0.2.2",
                   ANGELONE_MAC_ADDRESS="02:00:00:00:00:01", ANGELONE_APPROVED_ORDER_ACCOUNT_IDS="")
class AngelOnePersonalTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(name="Pilot", slug="pilot", code="PILOT")
        self.user = User.objects.create_user(email="angel-test@example.invalid", is_verified=True, is_active=True)
        assign_role(self.user, Role.RoleName.USER)
        add_or_update_member(organization=self.org, user=self.user, role_name=Role.RoleName.ORG_MEMBER)
        self.broker = Broker.objects.create(
            broker_code="ANGELONE", broker_name="Angel One", organization=self.org,
            is_active=True, is_public=True, connection_mode=Broker.ConnectionMode.CREDENTIALS,
            configuration={"personal_2fa": True}, supports_orders=False,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.client.defaults["HTTP_HOST"] = "localhost"
        self.path = reverse("brokers:broker-credentials-connect")
        self.payload = {"broker_code": "ANGELONE", "broker_client_id": "TEST01", "api_key": "test-app-key",
                        "broker_pin": "7346", "otp_code": "274091"}

    @patch("integrations.brokers.hosted_login.requests.request")
    def test_one_time_login_and_no_retention_of_pin_or_code(self, request):
        def reply(method, url, **kwargs):
            if url.endswith("/loginByPassword"):
                return Mock(status_code=200, json=lambda: {"status": True, "data": {
                    "jwtToken": "fake-session", "refreshToken": "discard-refresh", "feedToken": "discard-feed",
                }})
            return Mock(status_code=200, json=lambda: {"status": True, "data": {
                "clientcode": "TEST01", "name": "Tester", "availablecash": "1", "net": "1",
                "holdings": [],
            }})
        request.side_effect = reply
        with patch("apps.brokers.services.sync_broker_account"):
            response = self.client.post(self.path, self.payload, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        account = UserBrokerAccount.objects.get(user=self.user, broker=self.broker)
        auth_data = request.call_args_list[0].kwargs["data"]
        self.assertIn("7346", auth_data)
        self.assertIn("274091", auth_data)
        self.assertNotIn(b"test-app-key", response.content)
        self.assertNotIn(b"fake-session", response.content)
        self.assertNotIn("7346", str(account.metadata))
        self.assertNotIn("274091", str(account.metadata))
        self.assertEqual(account.get_api_key(), "test-app-key")
        self.assertFalse(account.api_secret_encrypted)
        self.assertFalse(account.refresh_token_encrypted)
        adapter = BrokerAdapterFactory.get_adapter_for_account(account)
        self.assertFalse(adapter.orders_enabled_for(account))
        self.assertEqual(adapter.get_profile().client_id, "TEST01")

    @patch("integrations.brokers.hosted_login.requests.request")
    def test_nonloopback_and_reusable_secret_are_rejected(self, request):
        blocked = self.client.post(self.path, self.payload, format="json", REMOTE_ADDR="192.0.2.5")
        self.assertEqual(blocked.status_code, 403)
        bad = self.client.post(self.path, {**self.payload, "api_secret": "reusable"}, format="json")
        self.assertEqual(bad.status_code, 400)
        request.assert_not_called()
