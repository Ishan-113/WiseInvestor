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


    def test_first_connection_accepts_enrolled_member_without_account(self):
        from apps.organizations.models import LocalMemberAuthEgressCredential
        from integrations.brokers.zerodha_order_egress import member_credential_binding, shoonya_member_route_ready
        self.account.delete()
        self.assertFalse(shoonya_member_route_ready(self.user.pk, self.org.pk))
        LocalMemberAuthEgressCredential.objects.create(assignment=self.assignment,verified_at=timezone.now(),
            credential_encrypted=protect_proxy_credentials({"route":member_credential_binding(self.assignment),"username":"fixture-user","password":"fixture-transport"}))
        self.assertTrue(shoonya_member_route_ready(self.user.pk, self.org.pk))
        with shoonya_member_session(self.user.pk,self.org.pk) as session:
            self.assertFalse(session.trust_env)
            self.assertEqual(session.allowed_host,"api.shoonya.com")
            with self.assertRaises(BrokerConfigurationError):
                session.post("https://api.shoonya.com/NorenWClientAPI/PlaceOrder")
            with self.assertRaises(BrokerConfigurationError):
                session.get("https://api.shoonya.com/OAuthlogin/authorize/oauth")
            with self.assertRaises(BrokerConfigurationError):
                session.get("https://example.invalid/")
        self.assertFalse(UserBrokerAccount.objects.filter(user=self.user).exists())
        self.endpoint.proxy_port=444
        self.endpoint.save(update_fields=["proxy_port"])
        self.assertFalse(shoonya_member_route_ready(self.user.pk,self.org.pk))

    def test_explicit_invalid_member_credential_blocks_legacy_route(self):
        from apps.organizations.models import LocalMemberAuthEgressCredential
        LocalMemberAuthEgressCredential.objects.create(assignment=self.assignment,verified_at=timezone.now(),credential_encrypted="invalid")
        with self.assertRaises(BrokerConfigurationError):
            shoonya_member_session(self.user.pk,self.org.pk)


    def test_free_member_and_other_org_fail_closed(self):
        from integrations.brokers.zerodha_order_egress import shoonya_member_route_ready
        other_org=Organization.objects.create(name="Other",slug="other-route",code="OTHER-ROUTE")
        add_or_update_member(organization=other_org,user=self.user,role_name=Role.RoleName.ORG_MEMBER)
        self.assertFalse(shoonya_member_route_ready(self.user.pk,other_org.pk))
        self.member.signup_plan="FREE"
        self.member.save(update_fields=["signup_plan"])
        self.assertFalse(shoonya_member_route_ready(self.user.pk,self.org.pk))

    @patch("apps.brokers.management.commands.configure_member_auth_proxy.observed_ip")
    @patch("apps.brokers.management.commands.configure_member_auth_proxy.getpass", side_effect=["fixture-username", "fixture-password", "fixture-username", "fixture-password"])
    @patch("apps.brokers.management.commands.configure_member_auth_proxy.sys.stdin.isatty", return_value=True)
    def test_enrollment_command_no_connected_account(self, tty, getpass, observed_ip):
        from io import StringIO
        from ipaddress import ip_address
        from django.conf import settings
        from django.core.management import call_command, CommandError
        from apps.organizations.models import LocalMemberAuthEgressCredential
        from integrations.brokers.zerodha_order_egress import shoonya_member_route_ready
        self.account.delete()
        # The command refuses nonlocal databases; model I/O still uses Django's test database.
        with patch("apps.brokers.management.commands.configure_member_auth_proxy.connection") as command_connection:
            command_connection.vendor="sqlite"
            command_connection.settings_dict={"NAME":settings.BASE_DIR / "fixture.sqlite3"}
            observed_ip.return_value=ip_address("192.0.2.99")
            with self.assertRaises(CommandError):
                call_command("configure_member_auth_proxy",membership_id=self.member.pk,stdout=StringIO())
            self.assertFalse(LocalMemberAuthEgressCredential.objects.exists())
            observed_ip.return_value=ip_address(self.endpoint.public_ip)
            output=StringIO()
            call_command("configure_member_auth_proxy",membership_id=self.member.pk,stdout=output)
        enrolled=LocalMemberAuthEgressCredential.objects.get(assignment=self.assignment)
        self.assertNotIn("fixture-password",enrolled.credential_encrypted)
        self.assertNotIn("fixture-password",output.getvalue())
        self.assertTrue(shoonya_member_route_ready(self.user.pk,self.org.pk))
        self.assertFalse(UserBrokerAccount.objects.filter(user=self.user).exists())
