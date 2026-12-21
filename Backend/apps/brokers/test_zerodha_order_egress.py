from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.accounts.models import Role, User
from apps.organizations.models import Organization, OrganizationEgressAssignment, OrganizationEgressEndpoint
from apps.organizations.services import add_or_update_member
from integrations.brokers.exceptions import BrokerConfigurationError
from integrations.brokers.zerodha_order_egress import local_order_session


@override_settings(DEBUG=True, ZERODHA_LOCAL_EGRESS_REQUIRED=True,
                   ZERODHA_LOCAL_EGRESS_VERIFIED=True,
                   ZERODHA_LOCAL_EGRESS_ACCOUNT_ID=42,
                   ZERODHA_LOCAL_EGRESS_PUBLIC_IP='192.0.2.10',
                   ZERODHA_LOCAL_EGRESS_PROXY_URL='https://test:dummy@proxy.example.test')
class LocalZerodhaOrderEgressTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='A', slug='a', code='A')
        self.other = Organization.objects.create(name='B', slug='b', code='B')
        user = User.objects.create_user(email='route@example.test', first_name='Route')
        for org in (self.org, self.other):
            add_or_update_member(organization=org, user=user, role_name=Role.RoleName.ORG_MEMBER)
        endpoint = OrganizationEgressEndpoint.objects.create(
            organization=self.org, public_ip='192.0.2.10',
            proxy_host='proxy.example.test', proxy_port=443,
        )
        self.assignment = OrganizationEgressAssignment.objects.create(
            membership=user.organization_memberships.get(organization=self.org), endpoint=endpoint,
        )
        self.account = SimpleNamespace(pk=42, user_id=user.pk, organization_id=self.org.pk)

    def test_catalog_shows_only_current_members_assigned_ip_before_connect(self):
        from django.urls import reverse
        from rest_framework.test import APIClient

        user = User.objects.get(pk=self.account.user_id)
        user.is_verified = True
        user.is_active = True
        user.save(update_fields=["is_verified", "is_active"])
        client = APIClient()
        client.force_authenticate(user)
        url = reverse("brokers:broker-list") + "?include_inactive=true"
        a = client.get(url, HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a["Cache-Control"], "private, no-store")
        rows = a.json()["data"]
        self.assertTrue(any(row["execution_ip"] == "192.0.2.10" for row in rows))
        self.assertNotIn("proxy.example.test", a.content.decode())
        b = client.get(url, HTTP_X_ORGANIZATION_ID=str(self.other.pk))
        self.assertEqual(b.status_code, 200)
        self.assertTrue(all(row.get("execution_ip") is None for row in b.json()["data"]))
        other = User.objects.create_user(email="unassigned@example.test", is_verified=True, is_active=True)
        add_or_update_member(organization=self.org, user=other, role_name=Role.RoleName.ORG_MEMBER)
        client.force_authenticate(other)
        c = client.get(url, HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        self.assertEqual(c.status_code, 200)
        self.assertTrue(all(row.get("execution_ip") is None for row in c.json()["data"]))

    def test_uses_only_pinned_proxy_and_disables_environment_and_redirects(self):
        with local_order_session(self.account) as session:
            self.assertFalse(session.trust_env)
            self.assertEqual(session.proxies, {'https': 'https://test:dummy@proxy.example.test'})
            with patch('requests.Session.request') as request:
                session.request('POST', 'https://api.kite.trade/orders/regular')
                self.assertFalse(request.call_args.kwargs['allow_redirects'])
        with self.assertRaises(BrokerConfigurationError):
            local_order_session(SimpleNamespace(pk=42, user_id=self.account.user_id, organization_id=self.other.pk))

    def test_unselected_account_and_wrong_pinned_ip_are_blocked(self):
        with self.assertRaises(BrokerConfigurationError):
            local_order_session(SimpleNamespace(pk=43, user_id=self.account.user_id, organization_id=self.org.pk))
        with override_settings(ZERODHA_LOCAL_EGRESS_PUBLIC_IP='192.0.2.99'):
            with self.assertRaises(BrokerConfigurationError):
                local_order_session(self.account)

    def test_missing_assignment_or_mismatched_host_never_returns_a_session(self):
        with override_settings(ZERODHA_LOCAL_EGRESS_PROXY_URL='https://wrong.example.test'):
            with self.assertRaises(BrokerConfigurationError):
                local_order_session(self.account)
        self.assignment.delete()
        with self.assertRaises(BrokerConfigurationError):
            local_order_session(self.account)


    def test_place_modify_cancel_use_the_assigned_session(self):
        from integrations.brokers.base import OrderRequest
        from integrations.brokers.factory import BrokerAdapterFactory

        self.account.broker = SimpleNamespace(broker_code='ZERODHA', configuration={
            'api_base_url': 'https://api.kite.trade', 'rate_limit_rps': 100,
        })
        self.account.broker_client_id = 'test'
        self.account.access_token_encrypted = 'local-test-access-token'
        self.account.refresh_token_encrypted = ''
        self.account.api_key_encrypted = 'local-test-api-key'
        with patch('integrations.brokers.factory.decrypt_secret', side_effect=lambda x: x):
            adapter = BrokerAdapterFactory.get_adapter_for_account(self.account)
        seen = []
        def fake_request(session, method, url, **kwargs):
            self.assertFalse(session.trust_env)
            self.assertFalse(kwargs['allow_redirects'])
            self.assertEqual(session.proxies, {'https': 'https://test:dummy@proxy.example.test'})
            seen.append(dict(kwargs, method=method))
            return SimpleNamespace(status_code=200, json=lambda: {
                'status': 'success', 'data': {'order_id': 'mock-order-id'},
            })

        with patch('requests.Session.request', autospec=True, side_effect=fake_request):
            for order_type in ('MARKET', 'SL-M', 'LIMIT'):
                adapter.place_order(OrderRequest(
                    'NSE', 'RELIANCE', 'sandbox', 'BUY', 1, order_type=order_type,
                ))
            adapter.modify_order('mock-order-id', {'quantity': 1})
            adapter.cancel_order('mock-order-id')
            self.assignment.delete()
            with self.assertRaises(BrokerConfigurationError):
                adapter.place_order(OrderRequest('NSE', 'RELIANCE', 'sandbox', 'BUY', 1))
        self.assertEqual([x['method'] for x in seen], ['POST', 'POST', 'POST', 'PUT', 'DELETE'])
        self.assertEqual(seen[0]['data'].get('market_protection'), -1)
        self.assertEqual(seen[1]['data'].get('market_protection'), -1)
        self.assertNotIn('market_protection', seen[2]['data'])
        self.assertEqual(seen[0]['data']['tradingsymbol'], 'RELIANCE')
        self.assertEqual(seen[0]['data']['quantity'], 1)

    def test_shared_catalog_stays_read_only_until_only_local_account_is_verified(self):
        from apps.brokers.account_capabilities import account_capabilities
        from apps.brokers.serializers import UserBrokerAccountSerializer

        self.account.broker = SimpleNamespace(
            broker_code='ZERODHA', configuration={},
            effective_capabilities={'orders': False, 'funds': True},
        )
        serializer = UserBrokerAccountSerializer()
        with override_settings(ZERODHA_LOCAL_EGRESS_VERIFIED=False):
            self.assertFalse(serializer.get_capabilities(self.account)['orders'])
        with override_settings(ZERODHA_LOCAL_EGRESS_VERIFIED=True):
            self.assertTrue(serializer.get_capabilities(self.account)['orders'])
            self.assertTrue(account_capabilities(self.account)['funds'])
            other = SimpleNamespace(pk=43, user_id=self.account.user_id,
                organization_id=self.org.pk, broker=self.account.broker)
            self.assertFalse(serializer.get_capabilities(other)['orders'])
            self.assignment.delete()
            self.assertFalse(serializer.get_capabilities(self.account)['orders'])
        self.assertFalse(self.account.broker.effective_capabilities['orders'])

    def test_two_accounts_use_their_own_assigned_ip(self):
        from apps.brokers.serializers import UserBrokerAccountSerializer
        user = User.objects.create_user(email='second-route@example.test', first_name='Second')
        membership, _ = add_or_update_member(
            organization=self.other, user=user, role_name=Role.RoleName.ORG_MEMBER,
        )
        endpoint = OrganizationEgressEndpoint.objects.create(
            organization=self.other, public_ip='192.0.2.20',
            proxy_host='second-proxy.example.test', proxy_port=443,
        )
        OrganizationEgressAssignment.objects.create(membership=membership, endpoint=endpoint)
        second = SimpleNamespace(pk=43, user_id=user.pk, organization_id=self.other.pk)
        self.account.broker = second.broker = SimpleNamespace(broker_code='ZERODHA')
        scope = {
            '42': dict(public_ip='192.0.2.10', proxy_url='https://proxy.example.test', verified=True),
            '43': dict(public_ip='192.0.2.20', proxy_url='https://second-proxy.example.test', verified=True),
        }
        serializer = UserBrokerAccountSerializer()
        with override_settings(ZERODHA_LOCAL_EGRESS_ROUTES=scope, ZERODHA_LOCAL_EGRESS_VERIFIED=False):
            with local_order_session(self.account) as session:
                self.assertEqual(session.proxies['https'], scope['42']['proxy_url'])
            with local_order_session(second) as session:
                self.assertEqual(session.proxies['https'], scope['43']['proxy_url'])
            self.assertEqual(serializer.get_execution_ip(self.account), '192.0.2.10')
            self.assertEqual(serializer.get_execution_ip(second), '192.0.2.20')
            second.organization_id = self.org.pk
            self.assertIsNone(serializer.get_execution_ip(second))
            with self.assertRaises(BrokerConfigurationError):
                local_order_session(second)

    def test_database_credentials_use_saved_host_without_duplicate_env(self):
        from django.utils import timezone
        from apps.organizations.models import LocalZerodhaEgressCredential
        from integrations.brokers.zerodha_order_egress import credential_binding, protect_proxy_credentials

        from apps.brokers.models import Broker, UserBrokerAccount
        broker = Broker.objects.filter(broker_code='ZERODHA', organization__isnull=True).first()
        self.assertIsNotNone(broker)
        account = UserBrokerAccount.objects.create(
            pk=self.account.pk, broker=broker, user_id=self.account.user_id,
            organization=self.org, broker_client_id='LOCAL-TEST',
        )
        data = dict(
            route=credential_binding(self.account, self.assignment),
            username='local-test', password='dummy:pass@word',
        )
        record = LocalZerodhaEgressCredential.objects.create(
            account=account, assignment=self.assignment,
            credential_encrypted=protect_proxy_credentials(data), verified_at=timezone.now(),
        )
        self.assertNotIn(data['password'], record.credential_encrypted)
        with override_settings(ZERODHA_LOCAL_DATABASE_EGRESS=True,
                               ZERODHA_LOCAL_EGRESS_REQUIRED=False,
                               ZERODHA_LOCAL_EGRESS_PROXY_URL=''):
            with local_order_session(self.account) as session:
                self.assertEqual(session.proxies['https'],
                    'https://local-test:dummy%3Apass%40word@proxy.example.test:443')
            self.assignment.endpoint.proxy_host = 'changed.example.test'
            self.assignment.endpoint.save(update_fields=['proxy_host'])
            with self.assertRaises(BrokerConfigurationError):
                local_order_session(self.account)
