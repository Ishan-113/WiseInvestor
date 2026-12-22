"""Hosted broker logins use one-time receipts, never browser access tokens."""
from io import StringIO
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.brokers.models import Broker, UserBrokerAccount


@override_settings(
    UPSTOX_API_KEY="upstox-app-key",
    UPSTOX_API_SECRET="upstox-app-secret",
    UPSTOX_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/upstox/",
    ANGELONE_API_KEY="angel-app-key",
    ANGELONE_CLIENT_LOCAL_IP="192.0.2.1",
    ANGELONE_CLIENT_PUBLIC_IP="192.0.2.2",
    ANGELONE_MAC_ADDRESS="00:11:22:33:44:55",
    ANGELONE_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/angelone/",
    BROKER_ALLOW_STATELESS_CALLBACK=False,
)
class HostedBrokerLoginTests(TestCase):
    def setUp(self):
        self.user = self.make_user("owner@example.com")
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    @staticmethod
    def make_user(email):
        user = User.objects.create_user(email=email, is_verified=True, is_active=True)
        assign_role(user, Role.RoleName.USER)
        return user

    def start(self, provider):
        Broker.objects.filter(broker_code=provider).update(is_active=True)
        response = self.api.post(reverse("brokers:broker-connect"), {"broker_code": provider})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def relay(self, provider, state, **params):
        return self.client.get(
            reverse("brokers:hosted-callback", kwargs={"provider": provider.lower()}),
            {"state": state, **params},
        )

    def finish(self, state, receipt, client=None):
        return (client or self.api).post(
            reverse("brokers:broker-callback"), {"state": state, "request_token": receipt}
        )

    @patch("integrations.brokers.hosted_login.requests.request")
    def test_upstox_login_exchanges_code_and_saves_encrypted_access(self, request):
        start = self.start("UPSTOX")
        url = urlsplit(start["authorization_url"])
        self.assertEqual(url.hostname, "api.upstox.com")
        self.assertEqual(parse_qs(url.query)["state"], [start["state"]])
        self.assertNotIn("upstox-app-secret", start["authorization_url"])
        response = self.relay("UPSTOX", start["state"], code="single-use-provider-code")
        self.assertEqual(response.status_code, 303)
        self.assertNotIn("single-use-provider-code", response["Location"])
        receipt = parse_qs(urlsplit(response["Location"]).query)["request_token"][0]
        request.return_value = Mock(status_code=200, json=lambda: {
            "access_token": "upstox-test-access", "user_id": "UCC123",
        })
        result = self.finish(start["state"], receipt)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertNotContains(result, "upstox-test-access")
        account = UserBrokerAccount.objects.get(user=self.user, broker_client_id="UCC123")
        self.assertEqual(account.get_access_token(), "upstox-test-access")
        self.assertNotEqual(self.finish(start["state"], receipt).status_code, 200)
        self.assertEqual(request.call_count, 1)

    def test_upstox_catalog_exposes_redirect_but_not_app_credentials(self):
        response = self.api.get(reverse("brokers:broker-list"), {"include_inactive": "true"})
        entry = next(x for x in response.data["data"] if x["broker_code"] == "UPSTOX")
        self.assertEqual(entry["setup_redirect_url"], "https://wi.example/api/v1/brokers/callback/upstox/")
        self.assertNotContains(response, "upstox-app-key")
        self.assertNotContains(response, "upstox-app-secret")

    @patch("apps.brokers.views.assigned_egress_endpoint")
    @patch("integrations.brokers.hosted_login.requests.request")
    def test_upstox_registered_ip_checks_only_the_owned_account(self, request, assigned):
        start = self.start("UPSTOX")
        response = self.relay("UPSTOX", start["state"], code="single-use-provider-code")
        receipt = parse_qs(urlsplit(response["Location"]).query)["request_token"][0]
        request.return_value = Mock(status_code=200, json=lambda: {
            "access_token": "upstox-test-access", "user_id": "UCC123",
        })
        self.assertEqual(self.finish(start["state"], receipt).status_code, 200)
        account = UserBrokerAccount.objects.get(user=self.user, broker_client_id="UCC123")
        url = reverse("brokers:upstox-registered-ip", kwargs={"account_id": account.pk})
        request.reset_mock()
        assigned.return_value = None
        self.assertEqual(self.api.get(url).data["data"]["result"], "not_assigned")
        request.assert_not_called()

        assigned.return_value = Mock(public_ip="192.0.2.20")
        for primary, secondary, expected in (
            ("198.51.100.2", "192.0.2.20", "match"),
            ("198.51.100.2", None, "mismatch"),
            ("192.0.*.*", None, "unavailable"),
            (3221226004, None, "unavailable"),
        ):
            with self.subTest(expected=expected):
                request.return_value = Mock(status_code=200, json=lambda: {
                    "status": "success", "data": {"primary_ip": primary, "secondary_ip": secondary},
                })
                response = self.api.get(url)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data["data"], {"result": expected})
                self.assertIn("no-store", response["Cache-Control"])
                self.assertNotContains(response, "198.51.100.2")

        self.assertEqual(request.call_args.args[:2], ("GET", "https://api.upstox.com/v2/user/ip"))
        request.return_value = Mock(status_code=401)
        self.assertEqual(self.api.get(url).data["data"]["result"], "reconnect")
        request.reset_mock()
        other = APIClient()
        other.force_authenticate(self.make_user("not-owner@example.com"))
        self.assertIn(other.get(url).status_code, (403, 404))
        request.assert_not_called()

    @patch("integrations.brokers.hosted_login.requests.request")
    def test_angel_callback_keeps_both_tokens_out_of_relay_and_other_users(self, request):
        start = self.start("ANGELONE")
        response = self.relay("ANGELONE", start["state"], auth_token="angel-test-access", feed_token="angel-feed")
        self.assertEqual(response.status_code, 303)
        self.assertNotIn("angel-test-access", response["Location"])
        self.assertNotIn("angel-feed", response["Location"])
        receipt = parse_qs(urlsplit(response["Location"]).query)["request_token"][0]
        outsider = APIClient()
        outsider.force_authenticate(self.make_user("outsider@example.com"))
        self.assertEqual(self.finish(start["state"], receipt, outsider).status_code, 403)
        request.assert_not_called()
        request.return_value = Mock(status_code=200, json=lambda: {
            "status": True, "data": {"clientcode": "ANGEL123", "name": "Example"},
        })
        result = self.finish(start["state"], receipt)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertNotContains(result, "angel-test-access")
        account = UserBrokerAccount.objects.get(user=self.user, broker_client_id="ANGEL123")
        self.assertEqual(account.get_access_token(), "angel-test-access")

    @override_settings(
        SHOONYA_API_KEY="shoonya-test-vendor-key",
        SHOONYA_API_SECRET="shoonya-test-vendor-secret",
        SHOONYA_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/shoonya/",
        SHOONYA_APPROVED_ORDER_ACCOUNT_IDS="",
    )
    @patch("integrations.brokers.shoonya.requests.post")
    def test_shoonya_vendor_login_and_portfolio_sync_without_orders(self, post):
        payloads = {
            "GenAcsTok": {"stat": "Ok", "uid": "SHOO123", "actid": "ACCOUNT123", "susertoken": "shoonya-test-session"},
            "Limits": {"stat": "Ok", "actid": "ACCOUNT123", "cash": "1250", "marginused": "50"},
            "Holdings": [{"stat": "Ok", "holdqty": "2", "upldprc": "100",
                          "exch_tsym": [{"exch": "NSE", "token": "2885", "tsym": "RELIANCE-EQ"}]}],
            "GetQuotes": {"stat": "Ok", "lp": "110"},
            "PositionBook": [{"stat": "Ok", "exch": "NSE", "tsym": "RELIANCE-EQ",
                              "prd": "I", "netqty": "1", "lp": "110"}],
        }
        def provider_reply(url, **kwargs):
            operation = url.rsplit("/", 1)[-1]
            return Mock(status_code=200, json=lambda: payloads[operation])

        post.side_effect = provider_reply
        call_command("broker_catalog_rollout", "SHOONYA", "--apply", stdout=StringIO())
        start = self.start("SHOONYA")
        url = urlsplit(start["authorization_url"])
        self.assertEqual(url.hostname, "api.shoonya.com")
        self.assertEqual(parse_qs(url.query)["state"], [start["state"]])
        response = self.relay("SHOONYA", start["state"], code="shoonya-one-time-code")
        self.assertEqual(response.status_code, 303)
        self.assertNotIn("shoonya-one-time-code", response["Location"])
        receipt = parse_qs(urlsplit(response["Location"]).query)["request_token"][0]
        result = self.finish(start["state"], receipt)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertNotContains(result, "shoonya-test-session")
        account = UserBrokerAccount.objects.get(user=self.user, broker_client_id="SHOO123")
        self.assertEqual(account.get_access_token(), "shoonya-test-session")
        self.assertFalse(account.broker.supports_orders)

        result = self.api.post(reverse("brokers:account-sync", kwargs={"account_id": account.pk}))
        self.assertEqual(result.status_code, 200, result.data)
        operations = [call.args[0].rsplit("/", 1)[-1] for call in post.call_args_list]
        self.assertEqual(operations.count("GenAcsTok"), 1)
        self.assertEqual(set(operations), set(payloads))
        self.assertNotEqual(self.finish(start["state"], receipt).status_code, 200)

    def test_direct_token_and_wrong_provider_are_rejected(self):
        start = self.start("ANGELONE")
        self.assertEqual(self.relay("UPSTOX", start["state"], code="invalid").status_code, 400)
        self.assertNotEqual(self.finish(start["state"], "not-a-issued-receipt").status_code, 200)
        self.assertFalse(UserBrokerAccount.objects.exists())

    def test_activation_is_explicit_and_never_enables_trading(self):
        broker = Broker.objects.get(broker_code="UPSTOX")
        call_command("broker_catalog_rollout", "UPSTOX", stdout=StringIO())
        broker.refresh_from_db()
        self.assertFalse(broker.is_active)
        call_command("broker_catalog_rollout", "UPSTOX", "--apply", stdout=StringIO())
        broker.refresh_from_db()
        self.assertTrue(broker.is_active)
        self.assertTrue(broker.supports_holdings)
        self.assertFalse(broker.supports_orders)
