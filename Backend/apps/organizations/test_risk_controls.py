from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.audit.models import AdminAuditLog
from apps.executions import services
from apps.executions.models import TradeExecutionLeg
from apps.organizations.models import Organization, OrganizationMembership, TradingPause
from apps.organizations.services import add_or_update_member
from apps.organizations.risk_controls import (
    PLATFORM, blocked_scopes, member_key, org_key, require_entries_enabled,
    self_key, set_pause, strategy_key,
)
from common.exceptions import ValidationError


class RiskControlTests(TestCase):
    def setUp(self):
        self.org=Organization.objects.create(name="Alpha",slug="alpha",code="AL")
        self.other=Organization.objects.create(name="Beta",slug="beta",code="BE")
        self.admin=User.objects.create_user(email="admin@example.test",is_verified=True,is_staff=True)
        self.user=User.objects.create_user(email="user@example.test",is_verified=True)
        self.foreign=User.objects.create_user(email="foreign@example.test",is_verified=True)
        self.root=User.objects.create_superuser(email="root@example.test",password="RootPass!123")
        self.root.is_verified=True
        self.root.save(update_fields=["is_verified"])
        for o,u,role in [(self.org,self.admin,Role.RoleName.ORG_ADMIN),
                         (self.org,self.user,Role.RoleName.ORG_MEMBER),
                         (self.other,self.foreign,Role.RoleName.ORG_MEMBER)]:
            add_or_update_member(organization=o,user=u,role_name=role,is_active=True)
        self.api=APIClient()
        self.org_url=reverse("org_portal:risk_controls",kwargs={"organization_slug":self.org.slug})
        self.root_url=reverse("superadmin:risk_controls")
        self.api_url=reverse("organizations:risk-controls")

    def toggle(self,key,actor,active=True,org=None,user=None):
        return set_pause(key=key,active=active,reason="Fixture",actor=actor,
                         organization=org,investor=user)

    def test_independent_scopes_and_audit(self):
        self.toggle(member_key(self.org.pk,self.user.pk),self.admin,org=self.org,user=self.user)
        self.toggle(self_key(self.user.pk),self.user,user=self.user)
        self.toggle(self_key(self.user.pk),self.user,False,user=self.user)
        self.assertEqual(blocked_scopes(self.user.pk,[self.org.pk]),[member_key(self.org.pk,self.user.pk)])
        self.assertEqual(blocked_scopes(self.foreign.pk,[self.other.pk]),[])
        self.toggle(strategy_key(self.org.pk),self.admin,org=self.org)
        self.assertEqual(blocked_scopes(self.admin.pk,[self.org.pk]),[])
        self.assertEqual(blocked_scopes(self.admin.pk,[self.org.pk],v55=True),[strategy_key(self.org.pk)])
        self.toggle(PLATFORM,self.root)
        with self.assertRaises(ValidationError):
            require_entries_enabled(self.foreign.pk,[self.other.pk])
        self.assertEqual(AdminAuditLog.objects.filter(entity_type="trading_pause").count(),5)

    def test_admin_portal_authorization_and_confirmation(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.org_url).status_code,403)
        self.assertEqual(self.client.get(self.root_url).status_code,403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.org_url).status_code,200)
        self.assertEqual(self.client.get(self.root_url).status_code,403)
        self.assertEqual(self.client.post(self.org_url,{"scope":"member","investor_id":self.foreign.pk,
            "action":"pause","confirmation":"PAUSE","reason":"Fixture"}).status_code,404)
        self.client.post(self.org_url,{"scope":"organization","action":"pause","reason":"Fixture"})
        self.assertFalse(TradingPause.objects.filter(active=True).exists())
        self.client.post(self.org_url,{"scope":"organization","action":"pause","confirmation":"PAUSE","reason":"Fixture"})
        self.assertTrue(TradingPause.objects.get(key=org_key(self.org.pk)).active)
        self.client.force_login(self.root)
        self.assertEqual(self.client.get(self.root_url).status_code,200)
        self.client.post(self.root_url,{"scope":"platform","action":"pause","confirmation":"PAUSE","reason":"Fixture"})
        self.assertTrue(TradingPause.objects.get(key=PLATFORM).active)
        # Resume platform cannot override the organization pause.
        self.client.post(self.root_url,{"scope":"platform","action":"resume","confirmation":"RESUME","reason":"Fixture"})
        self.assertTrue(TradingPause.objects.get(key=org_key(self.org.pk)).active)

    def test_self_api_cannot_clear_admin_restriction(self):
        self.toggle(member_key(self.org.pk,self.user.pk),self.admin,org=self.org,user=self.user)
        self.api.force_authenticate(self.user)
        header={"HTTP_X_ORGANIZATION_ID":str(self.org.pk)}
        data={"action":"pause","confirmation":"PAUSE","reason":"Fixture"}
        self.assertEqual(self.api.post(self.api_url,{**data,"user_id":self.foreign.pk},format="json",**header).status_code,400)
        self.assertTrue(self.api.post(self.api_url,data,format="json",**header).data["data"]["self_paused"])
        result=self.api.post(self.api_url,{"action":"resume","confirmation":"RESUME","reason":"Fixture"},format="json",**header)
        self.assertFalse(result.data["data"]["self_paused"])
        self.assertTrue(result.data["data"]["admin_paused"])
        self.assertTrue(TradingPause.objects.get(key=member_key(self.org.pk,self.user.pk)).active)

    def test_new_entry_is_blocked_before_account_or_broker_lookup(self):
        rec=MagicMock()
        rec.organization_id=self.org.pk
        rec.recommendation_code="V55-SIGNAL-FIXTURE"
        self.toggle(org_key(self.org.pk),self.admin,org=self.org)
        with patch.object(services.UserBrokerAccount.objects,"filter") as lookup:
            with self.assertRaises(ValidationError) as err:
                services.initiate_execution(user=self.user,recommendation=rec,organization=self.org)
            lookup.assert_not_called()
        self.assertIn("paused",str(err.exception))

    def test_queued_entry_paused_without_dispatch(self):
        self.toggle(org_key(self.org.pk),self.admin,org=self.org)
        leg=MagicMock()
        leg.execution_status=TradeExecutionLeg.LegExecutionStatus.PENDING
        leg.leg_number=1
        execution=MagicMock()
        execution.execution_mode="ASSISTED"
        execution.user_id=self.user.pk
        execution.user=self.user
        execution.recommendation.organization_id=self.org.pk
        execution.user_broker_account.organization_id=self.org.pk
        execution.user_broker_account.broker.broker_code="MOCK"
        execution.recommendation_snapshot={}
        execution.legs.all.return_value=[leg]
        adapter=MagicMock()
        query=self.enterContext(patch.object(services.TradeExecution.objects,"select_related"))
        query.return_value.prefetch_related.return_value.filter.return_value.first.return_value=execution
        self.enterContext(patch.object(services.BrokerOrder.objects,"filter")).return_value.exists.return_value=False
        self.enterContext(patch.object(services.BrokerAdapterFactory,"get_adapter_for_account",return_value=adapter))
        self.enterContext(patch.object(services,"account_capabilities",return_value={"orders":True}))
        self.enterContext(patch.object(services,"_recompute_execution_status",return_value="FAILED"))
        self.enterContext(patch.object(services,"_broadcast_order_event"))
        self.enterContext(patch("apps.analytics.services.recalculate_strategy_pnl"))
        services.process_assisted_execution_orders(1)
        self.assertEqual(leg.execution_status,TradeExecutionLeg.LegExecutionStatus.FAILED)
        self.assertIn("paused",leg.remarks)
        adapter.place_order.assert_not_called()
