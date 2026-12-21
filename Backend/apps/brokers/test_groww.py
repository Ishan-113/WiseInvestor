from unittest.mock import Mock, patch

from django.test import SimpleTestCase, TestCase, override_settings

from common.exceptions import ValidationError
from integrations.brokers.groww import GrowwBrokerAdapter
from integrations.brokers.exceptions import BrokerOperationNotSupportedError, BrokerSessionExpiredError


@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev")
class GrowwAdapterTests(SimpleTestCase):
    def setUp(self):
        self.adapter = GrowwBrokerAdapter(configuration={"local_token": True})
        self.credentials = {"client_id": "G1234", "access_token": "mock-groww-token"}

    @patch("integrations.brokers.groww.requests.get")
    def test_client_code_funds_and_read_only(self, get):
        def response(url, **kwargs):
            value = {"ucc": "G1234", "nse_enabled": True, "active_segments": ["CASH"]}
            if url.endswith("margins/detail/user"):
                value = {"clear_cash": 150, "net_margin_used": 35, "collateral_available": 5}
            return Mock(status_code=200, json=lambda: {"status": "SUCCESS", "payload": value})
        get.side_effect = response
        result = self.adapter.authenticate(None, self.credentials)
        self.assertEqual(result.client_id, "G1234")
        self.assertEqual(result.expires_at.astimezone(self.adapter.ist).hour, 6)
        self.assertEqual(self.adapter.get_funds().available_cash, 150)
        called = get.call_args.kwargs
        self.assertEqual(called["headers"]["Authorization"], "Bearer mock-groww-token")
        self.assertFalse(called["allow_redirects"])
        with self.assertRaises(BrokerOperationNotSupportedError):
            self.adapter.place_order(None)
        self.assertEqual(get.call_count, 2)

    @patch("integrations.brokers.groww.requests.get")
    def test_wrong_code_and_expired_token(self, get):
        get.return_value = Mock(status_code=200, json=lambda: {
            "status": "SUCCESS", "payload": {"ucc": "DIFFERENT"},
        })
        with self.assertRaises(ValidationError):
            self.adapter.authenticate(None, self.credentials)
        get.return_value = Mock(status_code=401)
        with self.assertRaises(BrokerSessionExpiredError):
            self.adapter.authenticate(None, self.credentials)


@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev")
class GrowwConnectionTests(TestCase):
    @patch("integrations.brokers.groww.requests.get")
    def test_local_groww_links_and_syncs_without_order_permission(self, get):
        from django.core.management import call_command
        from django.urls import reverse
        from rest_framework.test import APIClient
        from apps.accounts.models import Role, User
        from apps.accounts.services import assign_role
        from apps.brokers.models import Broker, UserBrokerAccount
        from apps.instruments.models import Exchange, Instrument
        from apps.organizations.models import Organization
        from apps.organizations.services import add_or_update_member

        org = Organization.objects.create(name="Groww Pilot", slug="groww-pilot", code="GROWW-PILOT")
        user = User.objects.create_user(email="groww-pilot@example.invalid", is_active=True, is_verified=True)
        assign_role(user, Role.RoleName.USER)
        add_or_update_member(organization=org, user=user, role_name=Role.RoleName.ORG_MEMBER)
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        Instrument.objects.create(
            exchange=exchange, trading_symbol="ACME", isin="INE000A01000",
            instrument_type=Instrument.InstrumentType.EQ, is_active=True,
        )
        call_command("configure_groww_personal_catalog", organization=org.slug, apply=True)
        broker = Broker.objects.get(broker_code="GROWW", organization=org)
        self.assertTrue(broker.is_available_for_connection)
        self.assertFalse(broker.supports_orders)
        data = {
            "user/detail": {"ucc": "G1234", "nse_enabled": True, "active_segments": ["CASH"]},
            "margins/detail/user": {"clear_cash": 150, "net_margin_used": 35},
            "holdings/user": {"holdings": [{"isin": "INE000A01000", "trading_symbol": "ACME",
                                           "quantity": 2, "average_price": 100}]},
            "positions/user": {"positions": [{"exchange": "NSE", "trading_symbol": "ACME", "quantity": 1,
                                             "product": "MIS", "net_price": 105, "realised_pnl": 0}]},
            "live-data/ltp": {"NSE_ACME": 110},
        }
        get.side_effect = lambda url, **kwargs: Mock(status_code=200, json=lambda: {
            "status": "SUCCESS", "payload": data[url.split("/v1/")[1]],
        })
        client = APIClient()
        client.force_authenticate(user)
        path = reverse("brokers:broker-credentials-connect")
        credentials = {"broker_code": "GROWW", "broker_client_id": "G1234", "access_token": "mock-portfolio-token"}
        blocked = client.post(path, credentials, format="json", HTTP_HOST="localhost",
                              REMOTE_ADDR="192.0.2.1", HTTP_X_ORGANIZATION_ID=str(org.pk))
        self.assertEqual(blocked.status_code, 403)
        get.assert_not_called()
        result = client.post(path, credentials, format="json", HTTP_HOST="localhost",
                             HTTP_X_ORGANIZATION_ID=str(org.pk))
        self.assertEqual(result.status_code, 200, result.content)
        self.assertNotIn(b"mock-portfolio-token", result.content)
        account = UserBrokerAccount.objects.get(organization=org, broker=broker)
        synced = client.post(reverse("brokers:account-sync", args=[account.pk]), {}, format="json",
                             HTTP_HOST="localhost", HTTP_X_ORGANIZATION_ID=str(org.pk))
        self.assertEqual(synced.status_code, 200, synced.content)
        account.refresh_from_db()
        self.assertEqual(account.last_sync_status, UserBrokerAccount.SyncStatus.OK)
        self.assertFalse(result.json()["data"]["capabilities"]["orders"])
        adapter = GrowwBrokerAdapter(client_id="G1234", access_token="mock-portfolio-token",
                                     configuration=broker.configuration)
        self.assertEqual(adapter.get_holdings()[0].current_value, 220)
        self.assertEqual(adapter.get_positions()[0].unrealized_pnl, 5)
