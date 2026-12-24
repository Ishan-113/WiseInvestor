import hashlib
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
from apps.organizations.services import add_or_update_member
from integrations.brokers.aliceblue import AliceBlueBrokerAdapter
from integrations.brokers.exceptions import BrokerOperationNotSupportedError

@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev")
class AliceBluePersonalTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name="Alice pilot",slug="alice-pilot",code="ALICE-PILOT")
        self.user=User.objects.create_user(email="alice-pilot@example.invalid",is_active=True,is_verified=True)
        assign_role(self.user,Role.RoleName.USER)
        add_or_update_member(organization=self.org,user=self.user,role_name=Role.RoleName.ORG_MEMBER)
        call_command("configure_aliceblue_personal_catalog",organization=self.org.slug,stdout=StringIO())
        self.assertFalse(Broker.objects.filter(organization=self.org,broker_code="ALICEBLUE").exists())
        call_command("configure_aliceblue_personal_catalog",organization=self.org.slug,apply=True,stdout=StringIO())
        self.broker=Broker.objects.get(organization=self.org,broker_code="ALICEBLUE")
        self.client=APIClient()
        self.client.force_authenticate(self.user)
        self.path=reverse("brokers:broker-credentials-connect")
        self.headers={"HTTP_HOST":"localhost","HTTP_X_ORGANIZATION_ID":str(self.org.pk)}
        self.body={"broker_code":"ALICEBLUE","broker_client_id":"AL123","api_key":"fixture-app","api_secret":"fixture-secret","request_token":"fixture-code"}

    @patch("integrations.brokers.aliceblue.requests.request")
    def test_connect_read_only_and_checksum(self,request):
        request.return_value=Mock(status_code=200,json=lambda:{"stat":"Ok","clientId":"AL123","userSession":"fixture-session"})
        result=self.client.post(self.path,self.body,format="json",**self.headers)
        self.assertEqual(result.status_code,200,result.data)
        self.assertTrue(self.broker.is_available_for_connection)
        self.assertFalse(result.data["data"]["capabilities"]["orders"])
        account=UserBrokerAccount.objects.get(user=self.user,broker=self.broker)
        self.assertFalse(account.api_key_encrypted or account.api_secret_encrypted)
        self.assertEqual(account.get_access_token(),"fixture-session")
        for secret in ("fixture-secret","fixture-code","fixture-app","fixture-session"):
            self.assertNotContains(result,secret)
        self.assertEqual(request.call_args.args,("POST","https://a3.aliceblueonline.com/open-api/od/v1/vendor/getUserDetails"))
        self.assertEqual(request.call_args.kwargs["json"],{"checkSum":hashlib.sha256(b"AL123fixture-codefixture-secret").hexdigest()})
        self.assertFalse(request.call_args.kwargs["allow_redirects"])
        self.assertNotIn("Authorization",request.call_args.kwargs["headers"])

    @patch("integrations.brokers.aliceblue.requests.request")
    def test_mismatch_nonlocal_and_bad_code_never_link(self,request):
        request.return_value=Mock(status_code=200,json=lambda:{"stat":"Ok","clientId":"OTHER","userSession":"fixture-session"})
        bad=self.client.post(self.path,self.body,format="json",REMOTE_ADDR="192.0.2.4",**self.headers)
        self.assertEqual(bad.status_code,403)
        request.assert_not_called()
        bad=self.client.post(self.path,{**self.body,"request_token":"https://example.test/?code=fixture"},format="json",**self.headers)
        self.assertEqual(bad.status_code,400)
        request.assert_not_called()
        bad=self.client.post(self.path,self.body,format="json",**self.headers)
        self.assertEqual(bad.status_code,400)
        self.assertFalse(UserBrokerAccount.objects.filter(user=self.user).exists())

    @patch("integrations.brokers.aliceblue.requests.request")
    def test_sanitized_rejection_and_read_only_portfolio(self,request):
        request.return_value=Mock(status_code=200,json=lambda:{"stat":"Not_ok","emsg":"Invalid auth code fixture-code"})
        bad=self.client.post(self.path,self.body,format="json",**self.headers)
        self.assertEqual(bad.status_code,400)
        self.assertNotContains(bad,"fixture-code",status_code=400)
        adapter=AliceBlueBrokerAdapter(client_id="AL123",access_token="fixture-session",configuration={"personal_oauth":True})
        data={
            "profile":[{"clientId":"AL123","clientName":"Fixture"}],
            "limits":[{"tradingLimit":100,"utilizedMargin":10,"collateralMargin":0}],
            "holdings/CNC":[{"nseInstrumentId":"22","nseTradingSymbol":"TEST-EQ","totalQuantity":2,"dpQuantity":2,"averageTradedPrice":10,"ltp":12}],
            "positions":[{"exchange":"NSE","instrumentId":"22","tradingSymbol":"TEST-EQ","product":"CNC","netQuantity":2,"netAveragePrice":10,"multiplier":1,"dayBuyPrice":10,"daySellPrice":0,"realizedPnl":0,"buyQuantity":2,"sellQuantity":0,"overnightQuantity":0}],
            "ChartAPIService/chart/get/multi/ohlc":[{"e":"NSE","tk":"22","ltp":12}],
        }
        def response(method,url,**kwargs):
            self.assertEqual(kwargs["headers"]["Authorization"],"Bearer fixture-session")
            self.assertFalse(kwargs["allow_redirects"])
            path=url.split("/open-api/od/",1)[1].removeprefix("v1/")
            return Mock(status_code=200,json=lambda:{"status":"Ok","result":data[path]})
        request.side_effect=response
        self.assertEqual(adapter.get_profile().client_id,"AL123")
        self.assertEqual(adapter.get_funds().available_cash,Decimal(100))
        self.assertEqual(adapter.get_holdings()[0].unrealized_pnl,Decimal(4))
        self.assertEqual(adapter.get_positions()[0].unrealized_pnl,Decimal(4))
        before=request.call_count
        with self.assertRaises(BrokerOperationNotSupportedError):
            adapter.place_order(None)
        self.assertEqual(request.call_count,before)

    @override_settings(DEBUG=False)
    @patch("integrations.brokers.aliceblue.requests.request")
    def test_hosted_mode_blocked(self,request):
        bad=self.client.post(self.path,self.body,format="json",**self.headers)
        self.assertEqual(bad.status_code,403)
        request.assert_not_called()
