from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from rest_framework.test import APIClient
from apps.accounts.models import User, Role
from apps.organizations.models import Organization, TradingPause
from apps.organizations.services import add_or_update_member
from apps.organizations.risk_controls import PLATFORM, org_key, member_key, self_key
from apps.brokers.models import Broker, UserBrokerAccount


class ManualBrokerReviewTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name="Manual review fixture", slug="manual-fixture", code="MANUALFIX")
        self.user=User.objects.create_user(email="manual@example.invalid", is_active=True, is_verified=True)
        self.member,_=add_or_update_member(organization=self.org,user=self.user,role_name=Role.RoleName.ORG_MEMBER)
        self.member.signup_plan="GOLD"
        self.member.save(update_fields=["signup_plan"])
        self.broker=Broker.objects.create(organization=self.org,broker_code="GROWW",broker_name="Groww",connection_mode="CREDENTIALS",
            is_active=True,supports_orders=True,configuration={"local_token":True})
        self.account=UserBrokerAccount(organization=self.org,user=self.user,broker=self.broker,broker_client_id="FIXTURE")
        self.account.mark_connected(access_token="fixture",refresh_token=None,expires_at=timezone.now()+timedelta(hours=1),account_alias="Fixture")
        self.account.save()
        self.client=APIClient()
        self.client.force_authenticate(self.user)
    def response(self):
        result=self.client.get(reverse("brokers:account-list"),HTTP_X_ORGANIZATION_ID=str(self.org.pk))
        self.assertEqual(result.status_code,200,result.data)
        return next(row for row in result.data["data"] if row["id"]==self.account.pk)
    def test_connected_read_only_account_can_review_without_dispatch(self):
        result=self.response()
        self.assertTrue(result["manual_order_review_allowed"])
        self.assertFalse(result["capabilities"]["orders"])
    def test_all_entry_pause_scopes_and_expiration_block_review(self):
        for key in (PLATFORM,org_key(self.org.pk),member_key(self.org.pk,self.user.pk),self_key(self.user.pk)):
            with self.subTest(key=key):
                row=TradingPause.objects.create(key=key,active=True)
                self.assertFalse(self.response()["manual_order_review_allowed"])
                row.delete()
        self.account.token_expiry=timezone.now()-timedelta(seconds=1)
        self.account.save(update_fields=["token_expiry"])
        self.assertFalse(self.response()["manual_order_review_allowed"])
