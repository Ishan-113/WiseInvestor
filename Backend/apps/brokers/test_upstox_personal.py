"""Private local member's OAuth pilot, mocked outbound requests."""
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock, patch
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from apps.accounts.models import User, Role
from apps.brokers.models import Broker, UserBrokerAccount
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member


@override_settings(DEBUG=True, UPSTOX_PERSONAL_LOCAL_DEV=True, UPSTOX_API_KEY="", UPSTOX_API_SECRET="", UPSTOX_APPROVED_ORDER_ACCOUNT_IDS="1,2,3")
class UpstoxPersonalTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user=User.objects.create_user(email="upstox-owner@example.invalid",is_active=True,is_verified=True)
        self.org=Organization.objects.create(name="Owner site",slug="owner-site",code="OWNER")
        self.member,_=add_or_update_member(organization=self.org,user=self.user,role_name=Role.RoleName.ORG_MEMBER)
        self.broker=Broker.objects.create(organization=self.org,broker_code="UPSTOX",broker_name="Upstox",is_active=False,is_public=True,connection_mode="OAUTH")
        self.client=APIClient(); self.client.force_authenticate(self.user)
        self.headers={"HTTP_HOST":"127.0.0.1", "REMOTE_ADDR":"127.0.0.1", "HTTP_X_ORGANIZATION_ID":str(self.org.pk)}
        self.body={"broker_client_id":"FIXTUREID", "api_key":"app-key", "api_secret":"app-secret", "account_alias":"My Upstox"}
        self.start="/api/v1/brokers/upstox/personal/start/"; self.finish="/api/v1/brokers/upstox/personal/finish/"

    def test_local_private_catalog_and_one_time_state(self):
        with override_settings(UPSTOX_PERSONAL_PILOT_MEMBERSHIP_ID=self.member.pk):
            result=self.client.post(self.start,self.body,format="json",**self.headers)
            self.assertEqual(result.status_code,200,result.data)
            attempt=result.data['data']['attempt_id']; query=parse_qs(urlsplit(result.data['data']['login_url']).query)
            self.assertEqual(query['state'],[attempt]); self.assertEqual(query['client_id'],['app-key'])
            self.assertEqual(query['redirect_uri'],['http://127.0.0.1:5173/upstox-personal-callback.html'])
            self.assertNotIn('app-secret',str(result.data))
            finish={**self.body,"attempt_id":attempt,"state":attempt,"code":"fixture-code"}
            with patch('apps.brokers.upstox_personal.exchange_code') as exchange:
                from integrations.brokers.base import BrokerAuthResult
                from django.utils import timezone
                from datetime import timedelta
                exchange.return_value=BrokerAuthResult(client_id='FIXTUREID',access_token='fixture-token',expires_at=timezone.now()+timedelta(hours=1))
                wrong=self.client.post(self.finish,{**finish,'state':'wrong'},format='json',**self.headers)
                self.assertEqual(wrong.status_code,400); exchange.assert_not_called()
                with patch('integrations.brokers.upstox_personal._request_json',return_value={'status':'success','data':{'user_id':'FIXTUREID','user_name':'Fixture'}}):
                    succeeded=self.client.post(self.finish,finish,format='json',**self.headers)
                self.assertEqual(succeeded.status_code,200,succeeded.data)
                self.assertTrue(succeeded.data['data']['personal_upstox'])
                self.assertFalse(succeeded.data['data']['capabilities']['orders'])
                self.assertNotIn('fixture-token',str(succeeded.data)); self.assertNotIn('app-secret',str(succeeded.data))
                retry=self.client.post(self.finish,finish,format='json',**self.headers)
                self.assertEqual(retry.status_code,400); exchange.assert_called_once()
            account=UserBrokerAccount.objects.get(user=self.user,broker=self.broker)
            self.assertFalse(account.api_key_encrypted or account.api_secret_encrypted)
            from integrations.brokers.factory import BrokerAdapterFactory
            from integrations.brokers.exceptions import BrokerOperationNotSupportedError
            with self.assertRaises(BrokerOperationNotSupportedError):
                BrokerAdapterFactory.get_adapter_for_account(account).place_order(None)

    def test_not_opted_in_and_nonloopback_denied(self):
        self.assertEqual(self.client.post(self.start,self.body,format='json',**self.headers).status_code,403)
        with override_settings(UPSTOX_PERSONAL_PILOT_MEMBERSHIP_ID=self.member.pk):
            self.assertEqual(self.client.post(self.start,self.body,format='json',**{**self.headers,'REMOTE_ADDR':'192.0.2.1'}).status_code,403)
            self.assertEqual(self.client.post(self.start,self.body,format='json',**{**self.headers,'HTTP_X_FORWARDED_FOR':'127.0.0.1'}).status_code,403)
        self.assertFalse(UserBrokerAccount.objects.exists())

    def test_catalog_scope_and_exchange_http_contract_no_live_network(self):
        other_org=Organization.objects.create(name="Other site",slug="other-site",code="OTHER")
        add_or_update_member(organization=other_org,user=self.user,role_name=Role.RoleName.ORG_MEMBER)
        Broker.objects.create(organization=other_org,broker_code="UPSTOX",broker_name="Upstox",is_active=False,is_public=True,connection_mode="OAUTH")
        with override_settings(UPSTOX_PERSONAL_PILOT_MEMBERSHIP_ID=self.member.pk):
            catalog=self.client.get('/api/v1/brokers/?include_inactive=true',**self.headers)
            upstox=next(row for row in catalog.data['data'] if row['broker_code']=='UPSTOX')
            self.assertTrue(upstox['personal_upstox_available'])
            self.assertFalse(upstox['supports_orders']);self.assertFalse(upstox['is_active'])
            other_headers={**self.headers,'HTTP_X_ORGANIZATION_ID':str(other_org.pk)}
            self.assertEqual(self.client.post(self.start,self.body,format='json',**other_headers).status_code,403)
            other_catalog=self.client.get('/api/v1/brokers/?include_inactive=true',**other_headers)
            self.assertFalse(next(row for row in other_catalog.data['data'] if row['broker_code']=='UPSTOX')['personal_upstox_available'])
            first=self.client.post(self.start,self.body,format='json',**self.headers).data['data']
            finish={**self.body,'attempt_id':first['attempt_id'],'state':first['state'],'code':'fixture-code'}
            with patch('integrations.brokers.upstox_personal.requests.Session') as session:
                request=session.return_value.__enter__.return_value.request
                request.side_effect=[Mock(status_code=200,json=lambda:{'user_id':'FIXTUREID','access_token':'fixture-token','user_type':'individual','is_active':True}),Mock(status_code=200,json=lambda:{'status':'success','data':{'user_id':'FIXTUREID','user_name':'Fixture'}})]
                wrong=self.client.post(self.finish,{**finish,'api_secret':'wrong-secret'},format='json',**self.headers)
                self.assertEqual(wrong.status_code,400);request.assert_not_called()
                good=self.client.post(self.finish,finish,format='json',**self.headers)
                self.assertEqual(good.status_code,200,good.data)
                self.assertEqual(request.call_count,2)
                post=request.call_args_list[0]
                self.assertEqual(post.args,('POST','https://api.upstox.com/v2/login/authorization/token'))
                self.assertEqual(post.kwargs['data'],{'code':'fixture-code','client_id':'app-key','client_secret':'app-secret','redirect_uri':'http://127.0.0.1:5173/upstox-personal-callback.html','grant_type':'authorization_code'})
                self.assertFalse(post.kwargs['allow_redirects']);self.assertTrue(post.kwargs['verify'])
                self.assertEqual(request.call_args_list[1].args,('GET','https://api.upstox.com/v2/user/profile'))
                account=UserBrokerAccount.objects.get(user=self.user,broker=self.broker)
                request.reset_mock(side_effect=True)
                profile={'user_id':'FIXTUREID','user_name':'Fixture'}
                funds={'equity':{'available_margin':1000,'used_margin':200}}
                holding={'exchange':'NSE','trading_symbol':'FIXTURE','quantity':2,'average_price':100,'last_price':110,'instrument_token':'NSE_EQ|FIXTURE'}
                position={'exchange':'NSE','trading_symbol':'FIXTURE','product':'I','quantity':1,'buy_price':100,'last_price':110,'instrument_token':'NSE_EQ|FIXTURE'}
                request.side_effect=[Mock(status_code=200,json=lambda row=row:{'status':'success','data':row}) for row in (profile,funds,[holding],[position])]
                synced=self.client.post(f'/api/v1/brokers/accounts/{account.pk}/sync/',{},format='json',**self.headers)
                self.assertEqual(synced.status_code,200,synced.data)
                self.assertTrue(synced.data['data']['read_only'])
                self.assertEqual(synced.data['data']['funds']['available_cash'],'1000')
                self.assertEqual(synced.data['data']['net_positions_count'],1)
                self.assertEqual(request.call_count,4)
                request.reset_mock(side_effect=True)
                remote=self.client.get(f'/api/v1/brokers/accounts/{account.pk}/funds/',**{**self.headers,'REMOTE_ADDR':'192.0.2.1'})
                self.assertEqual(remote.status_code,403); request.assert_not_called()
            from integrations.brokers.factory import BrokerAdapterFactory
            from common.exceptions import PermissionDeniedError
            with self.assertRaises(PermissionDeniedError):
                BrokerAdapterFactory.get_adapter_for_account(account).get_profile()
