from unittest.mock import Mock, patch
from django.test import TestCase, override_settings
from django.utils import timezone
from cryptography.fernet import Fernet
from apps.accounts.models import User, Role
from apps.organizations.models import Organization, OrganizationEgressEndpoint, OrganizationEgressAssignment, LocalZerodhaEgressCredential
from apps.organizations.services import add_or_update_member
from apps.brokers.models import Broker, UserBrokerAccount
from integrations.brokers.exceptions import BrokerConfigurationError
from integrations.brokers.zerodha_order_egress import shoonya_member_session, credential_binding, protect_proxy_credentials


@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev",
                   ZERODHA_LOCAL_DATABASE_EGRESS=True, ZERODHA_PROXY_ENCRYPTION_KEY=Fernet.generate_key().decode())
class ShoonyaMemberEgressTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name="Route",slug="route-test",code="ROUTE")
        self.user=User.objects.create_user(email="route@example.invalid",is_active=True,is_verified=True)
        self.other=User.objects.create_user(email="other@example.invalid",is_active=True,is_verified=True)
        self.member,_=add_or_update_member(organization=self.org,user=self.user,role_name=Role.RoleName.ORG_MEMBER)
        self.endpoint=OrganizationEgressEndpoint.objects.create(organization=self.org,public_ip="192.0.2.10",proxy_host="proxy.example.test",proxy_port=443)
        self.assignment=OrganizationEgressAssignment.objects.create(membership=self.member,endpoint=self.endpoint)
        broker=Broker.objects.get(broker_code="ZERODHA",organization__isnull=True)
        self.account=UserBrokerAccount(user=self.user,organization=self.org,broker=broker,broker_client_id="TEST")
        self.account.mark_connected(access_token="fixture",refresh_token=None,expires_at=None,account_alias="Test")
        self.account.save()
        self.credential=LocalZerodhaEgressCredential.objects.create(account=self.account,assignment=self.assignment,verified_at=timezone.now(),
            credential_encrypted=protect_proxy_credentials({"route":credential_binding(self.account,self.assignment),"username":"fixture-user","password":"fixture-transport"}))

    @patch("integrations.brokers.zerodha_order_egress._session_for_proxy")
    def test_same_member_verified_route_and_mismatched_egress(self, route):
        probe=Mock()
        probe.__enter__=Mock(return_value=probe)
        probe.__exit__=Mock(return_value=False)
        probe.get.return_value=Mock(status_code=200,text="192.0.2.10")
        scoped=Mock()
        route.side_effect=[probe,scoped]
        self.assertIs(shoonya_member_session(self.user.pk,self.org.pk,verify_ip=True),scoped)
        self.assertEqual(route.call_args_list[0].kwargs["allowed_host"],"api.ipify.org")
        self.assertEqual(route.call_args_list[1].kwargs["allowed_host"],"api.shoonya.com")
        probe.get.assert_called_once_with("https://api.ipify.org",timeout=8,allow_redirects=False)

        probe.get.return_value=Mock(status_code=200,text="192.0.2.99")
        route.reset_mock(side_effect=True)
        route.return_value=probe
        with self.assertRaises(BrokerConfigurationError):
            shoonya_member_session(self.user.pk,self.org.pk,verify_ip=True)
        self.assertEqual(route.call_count,1)

    def test_other_member_and_released_assignment_fail_closed(self):
        with self.assertRaises(BrokerConfigurationError):
            shoonya_member_session(self.other.pk,self.org.pk)
        self.assignment.released_at=timezone.now()
        self.assignment.save(update_fields=["released_at"])
        with self.assertRaises(BrokerConfigurationError):
            shoonya_member_session(self.user.pk,self.org.pk)
