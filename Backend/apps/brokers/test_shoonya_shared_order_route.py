"""A connected, approved personal account can reuse its own verified member proxy."""
from unittest.mock import Mock, patch
from decimal import Decimal
from datetime import timedelta
from cryptography.fernet import Fernet
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User, Role
from apps.brokers.models import Broker, UserBrokerAccount
from apps.brokers.account_capabilities import account_capabilities
from apps.organizations.models import (
    Organization, OrganizationEgressEndpoint, OrganizationEgressAssignment,
    LocalMemberAuthEgressCredential, LocalZerodhaEgressCredential,
)
from apps.organizations.services import add_or_update_member
from integrations.brokers.exceptions import BrokerConfigurationError
from integrations.brokers.base import OrderRequest
from integrations.brokers.factory import BrokerAdapterFactory
from integrations.brokers.zerodha_order_egress import (
    credential_binding, member_credential_binding, protect_proxy_credentials, shoonya_member_session,
    shoonya_order_session,
)


@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev",
    ZERODHA_LOCAL_DATABASE_EGRESS=True,
    ZERODHA_PROXY_ENCRYPTION_KEY=Fernet.generate_key().decode(),
    SHOONYA_APPROVED_ORDER_ACCOUNT_IDS="")
class ShoonyaSharedOrderRouteTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Verified tenant", code="SHARED", slug="shared")
        self.user = User.objects.create_user(email="owner@example.invalid", is_active=True, is_verified=True)
        self.member, _ = add_or_update_member(organization=self.org, user=self.user,
                                             role_name=Role.RoleName.ORG_MEMBER)
        self.member.signup_plan = "GOLD"
        self.member.save(update_fields=["signup_plan"])
        self.endpoint = OrganizationEgressEndpoint.objects.create(organization=self.org,
            public_ip="192.0.2.10", proxy_host="proxy.example.test", proxy_port=443)
        self.assignment = OrganizationEgressAssignment.objects.create(membership=self.member, endpoint=self.endpoint)
        self.broker = Broker.objects.create(organization=self.org, broker_code="SHOONYA",
            broker_name="Shoonya", connection_mode=Broker.ConnectionMode.CREDENTIALS,
            is_active=True, supports_orders=True,
            configuration={"personal_oauth": True, "personal_orders_enabled": True})
        self.account = UserBrokerAccount(user=self.user, organization=self.org, broker=self.broker,
            broker_client_id="OWNER")
        self.account.mark_connected(access_token="fixture", refresh_token=None,
            expires_at=None, account_alias="Personal")
        self.account.save()
        self.credential = LocalMemberAuthEgressCredential.objects.create(assignment=self.assignment,
            verified_at=timezone.now(),
            credential_encrypted=protect_proxy_credentials({
                "route": member_credential_binding(self.assignment),
                "username": "fixture-proxy", "password": "fixture-secret"}))

    @patch("requests.sessions.Session.request")
    def test_approved_account_reuses_verified_member_route_without_duplicate_enrollment(self, request):
        self.assertFalse(LocalZerodhaEgressCredential.objects.filter(account=self.account).exists())
        with self.settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev", SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(self.account.pk)):
            self.assertTrue(account_capabilities(self.account)["orders"])
            with shoonya_order_session(self.account) as session:
                self.assertEqual(session.allowed_host, "api.shoonya.com")
                self.assertFalse(session.trust_env)
        request.assert_not_called()
        self.assertFalse(LocalZerodhaEgressCredential.objects.filter(account=self.account).exists())

    @patch("requests.sessions.Session.request")
    def test_member_proxy_never_grants_orders_without_explicit_account_approval(self, request):
        self.assertFalse(account_capabilities(self.account)["orders"])
        with self.assertRaises(BrokerConfigurationError):
            shoonya_order_session(self.account)
        with shoonya_member_session(self.user.pk, self.org.pk) as session:
            with self.assertRaises(BrokerConfigurationError):
                session.post("https://api.shoonya.com/NorenWClientAPI/PlaceOrder")
        request.assert_not_called()

    def test_approved_id_does_not_override_disabled_personal_trading(self):
        self.broker.configuration["personal_orders_enabled"] = False
        self.broker.save(update_fields=["configuration"])
        self.account.refresh_from_db()
        with self.settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev", SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(self.account.pk)):
            self.assertFalse(account_capabilities(self.account)["orders"])
            with self.assertRaises(BrokerConfigurationError):
                shoonya_order_session(self.account)

    def test_reassigned_route_cannot_be_reused(self):
        self.endpoint.proxy_port = 444
        self.endpoint.save(update_fields=["proxy_port"])
        with self.settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev", SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(self.account.pk)):
            self.assertFalse(account_capabilities(self.account)["orders"])

    def test_other_member_cannot_reuse_route(self):
        other = User.objects.create_user(email="other-owner@example.invalid", is_active=True, is_verified=True)
        add_or_update_member(organization=self.org, user=other, role_name=Role.RoleName.ORG_MEMBER)
        account = UserBrokerAccount(user=other, organization=self.org, broker=self.broker,
                                    broker_client_id="OTHER")
        account.mark_connected(access_token="fixture", refresh_token=None, expires_at=None, account_alias="Other")
        account.save()
        with self.settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev", SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(account.pk)):
            self.assertFalse(account_capabilities(account)["orders"])

    def test_corrupt_explicit_account_route_is_not_silently_replaced(self):
        LocalZerodhaEgressCredential.objects.create(account=self.account, assignment=self.assignment,
            verified_at=timezone.now(), credential_encrypted="corrupt")
        with self.settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev", SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(self.account.pk)):
            self.assertFalse(account_capabilities(self.account)["orders"])

    @patch("requests.sessions.Session.request")
    def test_approved_fixture_dispatch_reuses_proxy_without_real_network(self, request):
        request.return_value = Mock(status_code=200,
                                   json=lambda: {"stat": "Ok", "norenordno": "fixture-ack"})
        with self.settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev",
                           SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(self.account.pk)):
            adapter = BrokerAdapterFactory.get_adapter_for_account(self.account)
            result = adapter.place_order(OrderRequest(
                exchange="NSE", trading_symbol="FIXTURE-EQ", broker_instrument_token="123",
                transaction_type="BUY", order_type="LIMIT", product_type="CNC",
                quantity=1, price=Decimal("100"), order_tag="fixture-only"))
        self.assertEqual(result.broker_order_id, "fixture-ack")
        self.assertEqual((result.order_status, result.filled_quantity), ("PENDING", 0))
        request.assert_called_once()
        self.assertEqual(request.call_args.args[:2],
                         ("POST", "https://api.shoonya.com/NorenWClientAPI/PlaceOrder"))
        self.assertTrue(request.call_args.kwargs["verify"])
        self.assertFalse(request.call_args.kwargs["allow_redirects"])

    def test_expired_account_and_free_member_fail_closed(self):
        self.account.token_expiry = timezone.now() - timedelta(seconds=1)
        self.account.save(update_fields=["token_expiry"])
        with self.settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev",
                           SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(self.account.pk)):
            self.assertFalse(account_capabilities(self.account)["orders"])
            self.account.token_expiry = None
            self.account.save(update_fields=["token_expiry"])
            self.member.signup_plan = "FREE"
            self.member.save(update_fields=["signup_plan"])
            self.assertFalse(account_capabilities(self.account)["orders"])

    def test_legacy_other_broker_credential_is_not_an_order_enrollment(self):
        self.credential.delete()
        other_broker = Broker.objects.get(broker_code="ZERODHA", organization__isnull=True)
        other = UserBrokerAccount(user=self.user, organization=self.org, broker=other_broker,
                                  broker_client_id="LEGACY")
        other.mark_connected(access_token="fixture", refresh_token=None, expires_at=None,
                             account_alias="Legacy")
        other.save()
        LocalZerodhaEgressCredential.objects.create(account=other, assignment=self.assignment,
            verified_at=timezone.now(), credential_encrypted=protect_proxy_credentials({
                "route": credential_binding(other,self.assignment),
                "username": "fixture-proxy", "password": "fixture-secret"}))
        # Compatibility can support sign-in, not silently grant order access.
        with shoonya_member_session(self.user.pk, self.org.pk) as session:
            self.assertEqual(session.allowed_host, "api.shoonya.com")
        with self.settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev",
                           SHOONYA_APPROVED_ORDER_ACCOUNT_IDS=str(self.account.pk)):
            self.assertFalse(account_capabilities(self.account)["orders"])

    @patch("requests.sessions.Session.request")
    def test_connection_based_catalog_mode_needs_no_separate_account_id(self, request):
        # This flag represents broker-wide approval of the personal integration;
        # the existing catalog order switch is also required.
        self.broker.configuration = {"personal_oauth": True, "personal_connection_orders_enabled": True}
        self.broker.save(update_fields=["configuration"])
        self.account.refresh_from_db()
        self.assertTrue(self.broker.effective_capabilities["orders"])
        self.assertTrue(account_capabilities(self.account)["orders"])
        with shoonya_order_session(self.account) as session:
            self.assertEqual(session.allowed_host, "api.shoonya.com")
        request.assert_not_called()

    def test_connection_based_mode_does_not_override_catalog_or_route_safeguards(self):
        self.broker.configuration = {"personal_oauth": True, "personal_connection_orders_enabled": True}
        self.broker.supports_orders = False
        self.broker.save(update_fields=["configuration", "supports_orders"])
        self.account.refresh_from_db()
        self.assertFalse(account_capabilities(self.account)["orders"])
        self.broker.supports_orders = True
        self.broker.save(update_fields=["supports_orders"])
        self.credential.delete()
        self.account.refresh_from_db()
        self.assertFalse(account_capabilities(self.account)["orders"])
        with self.assertRaises(BrokerConfigurationError):
            shoonya_order_session(self.account)
