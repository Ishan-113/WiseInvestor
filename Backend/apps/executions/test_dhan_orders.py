"""User order execution through a Dhan assigned proxy, with no network requests."""
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from cryptography.fernet import Fernet
import requests

from apps.accounts.models import Role, User
from apps.brokers.account_capabilities import account_capabilities
from apps.brokers.models import Broker, UserBrokerAccount
from apps.brokers.tests_dhan import _mock_response
from apps.executions.services import initiate_execution, process_assisted_execution_orders, reconcile_execution
from apps.instruments.models import BrokerInstrument, Exchange, Instrument
from apps.orders.models import BrokerOrder
from apps.organizations.models import LocalZerodhaEgressCredential, Organization, OrganizationEgressAssignment, OrganizationEgressEndpoint
from apps.organizations.services import add_or_update_member
from apps.recommendations.models import Recommendation, RecommendationLeg
from common.exceptions import ValidationError
from common.utilities import encrypt_secret
from integrations.brokers.exceptions import BrokerOperationNotSupportedError
from integrations.brokers.zerodha_order_egress import credential_binding, protect_proxy_credentials


@override_settings(DEBUG=True, ZERODHA_LOCAL_DATABASE_EGRESS=True,
                   ZERODHA_PROXY_ENCRYPTION_KEY=Fernet.generate_key().decode())
class DhanOrderFlowTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Dhan Test", slug="dhan-test", code="DHT")
        self.user = User.objects.create_user(email="investor@example.test", first_name="Investor")
        member, _ = add_or_update_member(
            organization=self.org, user=self.user, role_name=Role.RoleName.ORG_MEMBER,
        )
        endpoint = OrganizationEgressEndpoint.objects.create(
            organization=self.org, public_ip="192.0.2.33", proxy_host="proxy.example.test", proxy_port=443,
        )
        self.assignment = OrganizationEgressAssignment.objects.create(membership=member, endpoint=endpoint)
        broker = Broker.objects.get(broker_code="DHAN", organization__isnull=True)
        self.account = UserBrokerAccount.objects.create(
            organization=self.org, user=self.user, broker=broker, broker_client_id="test-id",
            account_alias="Dhan Test", is_connected=True, status=UserBrokerAccount.Status.CONNECTED,
            access_token_encrypted=encrypt_secret("dummy-token"),
        )
        self.credential = LocalZerodhaEgressCredential.objects.create(
            account=self.account, assignment=self.assignment, verified_at=timezone.now(),
            credential_encrypted=protect_proxy_credentials({
                "route": credential_binding(self.account, self.assignment),
                "username": "route", "password": "dummy",
            }),
        )
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        instrument = Instrument.objects.create(exchange=exchange, instrument_token="kite-123",
                                               trading_symbol="TESTEQ", underlying_symbol="TESTEQ")
        self.mapping = BrokerInstrument.objects.create(
            broker=broker, instrument=instrument, effective_from=timezone.localdate(),
            broker_instrument_token="9317", broker_trading_symbol="TESTEQ",
        )
        self.rec = Recommendation.objects.create(
            organization=self.org, created_by=self.user, title="Dhan test", category="EQUITY",
            strategy_type="BULLISH", underlying_symbol="TESTEQ", exchange=exchange,
            visibility="FREE", status="PUBLISHED",
        )
        RecommendationLeg.objects.create(
            recommendation=self.rec, leg_number=1, instrument=instrument, transaction_type="BUY",
            product_type="MIS", recommended_quantity=1,
        )

    def start(self, **kwargs):
        return initiate_execution(
            user=self.user, recommendation=self.rec, organization=self.org, include_unscoped=False,
            user_broker_account_id=self.account.pk,
            leg_overrides=[{"leg_number": 1, "order_type": "LIMIT", "limit_price": "100.00"}],
            **kwargs,
        )[0]

    @patch("requests.Session.request", autospec=True)
    def test_submit_once_through_assigned_proxy_then_reconcile_real_fill_fields(self, request):
        self.assertTrue(account_capabilities(self.account)["orders"])
        request.return_value = _mock_response(json_data={"orderId": "dhan-test", "orderStatus": "TRANSIT"})
        execution = self.start()
        process_assisted_execution_orders(execution.pk)
        process_assisted_execution_orders(execution.pk)
        request.assert_called_once()
        session = request.call_args.args[0]
        kwargs = request.call_args.kwargs
        self.assertFalse(session.trust_env)
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(session.proxies, {"https": "https://route:dummy@proxy.example.test:443"})
        self.assertEqual(request.call_args.args[1:3], ("POST", "https://api.dhan.co/v2/orders"))
        body = kwargs["json"]
        self.assertEqual((body["securityId"], body["exchangeSegment"], body["productType"]),
                         ("9317", "NSE_EQ", "INTRADAY"))
        self.assertFalse(body["afterMarketOrder"])
        order = BrokerOrder.objects.get(broker_order_id="dhan-test")
        self.assertEqual((order.order_status, order.filled_quantity), ("PENDING", 0))
        request.side_effect = [
            _mock_response(json_data=[{"orderId": "dhan-test", "orderStatus": "TRADED", "quantity": 1,
                                       "filledQty": 1, "averageTradedPrice": 100, "remainingQuantity": 0}]),
            _mock_response(json_data=[]),
        ]
        reconcile_execution(execution=execution)
        order.refresh_from_db()
        self.assertEqual((order.order_status, order.filled_quantity, order.average_price),
                         ("COMPLETE", 1, Decimal("100")))

    @patch("requests.Session.request", autospec=True)
    def test_pause_blocks_new_entries_but_existing_order_can_cancel_and_reconcile(self, request):
        from django.urls import reverse
        from rest_framework.test import APIClient
        from apps.organizations.risk_controls import org_key, set_pause

        self.user.is_verified = True
        self.user.save(update_fields=["is_verified"])
        request.return_value = _mock_response(json_data={"orderId": "dhan-test", "orderStatus": "TRANSIT"})
        execution = self.start()
        process_assisted_execution_orders(execution.pk)
        order = BrokerOrder.objects.get(broker_order_id="dhan-test")
        self.assertEqual(order.order_status, "PENDING")
        set_pause(key=org_key(self.org.pk), active=True, reason="Fixture", actor=self.user,
                  organization=self.org)
        request.reset_mock()
        with self.assertRaisesMessage(ValidationError, "New entries are paused"):
            self.start()
        request.assert_not_called()
        request.side_effect = [
            _mock_response(json_data={"orderId": "dhan-test", "orderStatus": "CANCELLED"}),
            _mock_response(json_data=[{"orderId": "dhan-test", "orderStatus": "CANCELLED",
                                       "quantity": 1, "filledQty": 0, "remainingQuantity": 0}]),
            _mock_response(json_data=[]),
        ]
        api = APIClient()
        api.force_authenticate(self.user)
        response = api.post(reverse("orders:order-cancel", kwargs={"order_id": order.pk}),
                            {}, format="json", HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.order_status, "CANCELLED")
        self.assertEqual(execution.legs.get().execution_status, "CANCELLED")
        self.assertEqual([call.args[1] for call in request.call_args_list], ["DELETE", "GET", "GET"])

    @patch("requests.Session.request", autospec=True)
    def test_missing_mapping_and_amo_never_send(self, request):
        self.mapping.delete()
        with self.assertRaisesMessage(ValidationError, "No unambiguous active instrument mapping"):
            self.start()
        with self.assertRaisesMessage(ValidationError, "After Market Orders are not enabled"):
            self.start(order_session="AMO")
        request.assert_not_called()

    @patch("requests.Session.request", autospec=True)
    def test_route_removed_after_review_never_sends(self, request):
        execution = self.start()
        self.credential.delete()
        self.assertFalse(account_capabilities(self.account)["orders"])
        with self.assertRaisesMessage(BrokerOperationNotSupportedError, "read-only"):
            process_assisted_execution_orders(execution.pk)
        request.assert_not_called()

    @patch("requests.Session.request", autospec=True, side_effect=requests.Timeout)
    def test_timeout_keeps_pending_and_never_resubmits(self, request):
        execution = self.start()
        process_assisted_execution_orders(execution.pk)
        process_assisted_execution_orders(execution.pk)
        request.assert_called_once()
        self.assertEqual(execution.legs.get().execution_status, "PENDING")
        self.assertFalse(BrokerOrder.objects.exists())
        with self.assertRaisesMessage(ValidationError, "Dhan has not confirmed the previous submission"):
            self.start()
        request.assert_called_once()
