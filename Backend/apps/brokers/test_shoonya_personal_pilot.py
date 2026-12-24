"""Personal Shoonya mode uses the caller's OAuth code and never stores app secrets."""
import json
from decimal import Decimal
from io import StringIO
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.brokers.models import Broker, UserBrokerAccount
from apps.organizations.models import Organization
from integrations.brokers.base import OrderRequest
from integrations.brokers.exceptions import BrokerConfigurationError, BrokerOperationNotSupportedError
from integrations.brokers.factory import BrokerAdapterFactory


@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev", SHOONYA_APPROVED_ORDER_ACCOUNT_IDS="")
class ShoonyaPersonalTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="personal-shoonya@example.invalid", is_verified=True, is_active=True)
        assign_role(self.user, Role.RoleName.USER)
        self.broker = Broker.objects.get(broker_code="SHOONYA")
        self.broker.connection_mode = Broker.ConnectionMode.CREDENTIALS
        self.broker.configuration = {"personal_oauth": True}
        self.broker.is_active = True
        self.broker.supports_orders = False
        self.broker.save()
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.path = reverse("brokers:broker-credentials-connect")
        self.body = {"broker_code": "SHOONYA", "broker_client_id": "OWNER123",
                     "api_key": "personal-app", "api_secret": "personal-private",
                     "request_token": "one-time-code"}

    @patch("integrations.brokers.shoonya.requests.post")
    @patch("integrations.brokers.shoonya.shoonya_member_session")
    def test_personal_oauth_and_portfolio_bearer(self, route, post):
        payloads = {
            "GenAcsTok": {"stat": "Ok", "uid": "OWNER123", "actid": "ACCOUNT123", "susertoken": "test-session"},
            "Limits": {"stat": "Ok", "actid": "ACCOUNT123", "cash": "100"},
            "Holdings": [],
            "PositionBook": [],
        }
        proxy_post = route.return_value.__enter__.return_value.post
        proxy_post.side_effect = lambda url, **kw: Mock(status_code=200, json=lambda: payloads[url.rsplit("/", 1)[-1]])
        result = self.client.post(self.path, self.body, format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertNotContains(result, "test-session")
        account = UserBrokerAccount.objects.get(user=self.user, broker=self.broker)
        self.assertFalse(account.api_key_encrypted or account.api_secret_encrypted)
        self.assertFalse(result.data["data"]["capabilities"]["orders"])
        synced = self.client.post(reverse("brokers:account-sync", kwargs={"account_id": account.pk}),
                                  HTTP_HOST="127.0.0.1")
        self.assertEqual(synced.status_code, 200, synced.data)
        post.assert_not_called()
        self.assertTrue(route.call_args_list[0].kwargs["verify_ip"])
        ops = [call.args[0].rsplit("/", 1)[-1] for call in proxy_post.call_args_list]
        self.assertCountEqual(ops, list(payloads))
        for call in proxy_post.call_args_list:
            body = call.kwargs["data"]
            self.assertTrue(body.startswith("jData="))
            self.assertNotIn("jKey", body)
            if call.args[0].endswith("/GenAcsTok"):
                self.assertEqual(set(json.loads(body[6:])), {"code", "checksum"})
                self.assertNotIn("Authorization", call.kwargs["headers"])
            else:
                self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer test-session")

    @patch("integrations.brokers.shoonya.requests.post")
    @patch("integrations.brokers.shoonya.shoonya_member_session")
    def test_wrong_account_is_not_linked(self, route, post):
        route.return_value.__enter__.return_value.post.return_value = Mock(status_code=200, json=lambda: {
            "stat": "Ok", "uid": "OTHER123", "actid": "ACCOUNT123", "susertoken": "test-session",
        })
        result = self.client.post(self.path, self.body, format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(result.status_code, 400, result.data)
        self.assertFalse(UserBrokerAccount.objects.filter(user=self.user).exists())
        post.assert_not_called()

    @patch("integrations.brokers.shoonya.requests.post")
    @patch("integrations.brokers.shoonya.shoonya_member_session", side_effect=BrokerConfigurationError(code="SHOONYA_AUTH_STATIC_ROUTE_UNAVAILABLE"))
    def test_missing_static_route_fails_without_direct_request(self, route, post):
        result = self.client.post(self.path, self.body, format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(result.status_code, 400)
        self.assertFalse(UserBrokerAccount.objects.filter(user=self.user).exists())
        post.assert_not_called()
        route.assert_called_once()

    @override_settings(DEBUG=False)
    @patch("integrations.brokers.shoonya.requests.post")
    def test_personal_credentials_not_accepted_in_hosted_mode(self, post):
        result = self.client.post(self.path, self.body, format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(result.status_code, 403, result.data)
        post.assert_not_called()

    def test_catalog_setup_is_org_scoped_and_does_not_enable_orders(self):
        organization = Organization.objects.create(name="Pilot", slug="pilot", code="PILOT")
        call_command("configure_shoonya_personal_catalog", organization="pilot", stdout=StringIO())
        self.assertFalse(Broker.objects.filter(organization=organization, broker_code="SHOONYA").exists())
        call_command("configure_shoonya_personal_catalog", organization="pilot", apply=True, stdout=StringIO())
        row = Broker.objects.get(organization=organization, broker_code="SHOONYA")
        self.assertTrue(row.is_available_for_connection)
        self.assertFalse(row.supports_orders)
        self.assertEqual({field["key"] for field in row.get_setup_schema()},
                         {"account_alias", "broker_client_id", "api_key", "api_secret", "request_token"})

    @override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev",
                       SHOONYA_API_KEY="", SHOONYA_API_SECRET="", SHOONYA_REDIRECT_URL="")
    def test_bulk_rollout_and_new_organizations_use_same_local_setup(self):
        from apps.organizations.services import add_or_update_member, provision_default_brokers_for_organization

        orgs = [Organization.objects.create(name=name, slug=name.lower(), code=name)
                for name in ("ALPHA", "BETA")]
        for org in orgs:
            Broker.objects.create(organization=org, broker_code="SHOONYA", broker_name="Shoonya",
                                  is_active=True, connection_mode="OAUTH", configuration={})
        call_command("configure_shoonya_personal_catalog", all_organizations=True, stdout=StringIO())
        self.assertEqual(Broker.objects.filter(organization__in=orgs, connection_mode="OAUTH").count(), 2)
        call_command("configure_shoonya_personal_catalog", all_organizations=True, apply=True, stdout=StringIO())
        future = Organization.objects.create(name="Future", slug="future", code="FUTURE")
        provision_default_brokers_for_organization(future)
        for org in [*orgs, future]:
            add_or_update_member(organization=org, user=self.user, role_name=Role.RoleName.ORG_MEMBER)
            result = self.client.get(reverse("brokers:broker-list"), {"include_inactive": "true"},
                                     HTTP_X_ORGANIZATION_ID=str(org.pk))
            self.assertEqual(result.status_code, 200)
            row = next(r for r in result.data["data"] if r["broker_code"] == "SHOONYA")
            self.assertEqual(row["organization_id"], org.pk)
            self.assertEqual(row["connection_mode"], "CREDENTIALS")
            self.assertTrue(row["is_available_for_connection"])
            self.assertFalse(row["supports_orders"])
            self.assertEqual({f["key"] for f in row["setup_fields"]},
                             {"account_alias", "broker_client_id", "api_key", "api_secret", "request_token"})
        self.assertFalse(UserBrokerAccount.objects.exists())

    @override_settings(DEBUG=False)
    def test_normal_deployment_does_not_auto_enable_personal_shoonya(self):
        from apps.organizations.services import provision_default_brokers_for_organization
        org = Organization.objects.create(name="Hosted", slug="hosted", code="HOSTED")
        provision_default_brokers_for_organization(org)
        row = Broker.objects.get(organization=org, broker_code="SHOONYA")
        self.assertEqual(row.connection_mode, "OAUTH")
        self.assertFalse(row.is_active)

    @patch("integrations.brokers.shoonya.requests.post")
    @patch("integrations.brokers.shoonya.shoonya_order_session")
    def test_personal_order_requires_explicit_approval_and_uses_bearer(self, route, post):
        account = UserBrokerAccount(user=self.user, broker=self.broker, broker_client_id="OWNER123",
                                    metadata={"profile": {"account_id": "ACCOUNT123"}})
        account.mark_connected(access_token="fake-session", refresh_token=None, expires_at=None, account_alias="Pilot")
        account.save()
        order = OrderRequest(exchange="NSE", trading_symbol="RELIANCE-EQ", broker_instrument_token="2885",
                             transaction_type="BUY", order_type="LIMIT", order_tag="fake-personal-order",
                             price=Decimal("100"), quantity=1, product_type="CNC")
        with override_settings(
            DEBUG=True, SETTINGS_MODULE="config.settings.dev",
            SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(account.id),
        ):
            with self.assertRaises(BrokerOperationNotSupportedError):
                BrokerAdapterFactory.get_adapter_for_account(account).place_order(order)
            post.assert_not_called()
            self.broker.supports_orders = True
            self.broker.configuration["personal_orders_enabled"] = True
            self.broker.save()
            account.refresh_from_db()
            route.side_effect = BrokerConfigurationError(code="SHOONYA_STATIC_ROUTE_UNAVAILABLE")
            self.assertFalse(BrokerAdapterFactory.get_adapter_for_account(account).orders_enabled_for(account))
            post.assert_not_called()
            route.side_effect = None
            session = route.return_value.__enter__.return_value = Mock()
            session.post.return_value = Mock(status_code=200, json=lambda: {"stat": "Ok", "norenordno": "fake-ack"})
            adapter = BrokerAdapterFactory.get_adapter_for_account(account)
            self.assertTrue(account.is_usable, (account.is_connected, account.status))
            self.assertTrue(adapter.is_configured(account.broker.configuration))
            self.assertEqual(adapter._approved_accounts(), {str(account.id)})
            self.assertTrue(adapter.orders_enabled_for(account))
            result = adapter.place_order(order)
        self.assertEqual((result.order_status, result.filled_quantity), ("PENDING", 0))
        post.assert_not_called()
        session.post.assert_called_once()
        self.assertEqual(session.post.call_args.kwargs["headers"]["Authorization"], "Bearer fake-session")
