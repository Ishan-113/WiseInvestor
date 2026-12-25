"""Synthetic tenant-bound legacy plan and entitlement regressions."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Role
from apps.instruments.models import Exchange
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.models import Recommendation
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from apps.subscriptions.services import user_has_entitlement


class TenantSubscriptionScopeTests(APITestCase):
    def setUp(self):
        self.alpha = Organization.objects.create(name="Alpha", slug="alpha-audit", code="ALPHA-AUDIT")
        self.beta = Organization.objects.create(name="Beta", slug="beta-audit", code="BETA-AUDIT")
        self.user = get_user_model().objects.create_user(email="scope-audit@example.test", is_verified=True)
        role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)
        self.member = OrganizationMembership.objects.create(user=self.user, organization=self.alpha, role=role, signup_plan="FREE")
        self.alpha_plan = SubscriptionPlan.objects.create(organization=self.alpha, plan_code="ALPHA-AUDIT-PLAN", plan_name="Alpha plan", price=0)
        self.beta_plan = SubscriptionPlan.objects.create(organization=self.beta, plan_code="BETA-AUDIT-PLAN", plan_name="Beta plan", price=0)
        self.global_plan = SubscriptionPlan.objects.create(plan_code="GLOBAL-AUDIT-PLAN", plan_name="Global plan", price=0)
        self.client.force_authenticate(self.user)
        self.headers = {"HTTP_X_ORGANIZATION_ID":str(self.alpha.pk)}

    def sub(self, plan, *, start=None, end=None):
        now=timezone.now()
        return UserSubscription.objects.create(user=self.user,subscription_plan=plan,
            start_date=start or now-timedelta(days=1), end_date=end or now+timedelta(days=1), status=UserSubscription.Status.ACTIVE)

    def test_catalog_checkout_and_history_scope(self):
        url="/api/v1/subscriptions/"
        catalog=self.client.get(url+"plans/",**self.headers)
        self.assertEqual(catalog.status_code,200)
        self.assertIn(self.alpha_plan.plan_code,str(catalog.data))
        self.assertIn(self.global_plan.plan_code,str(catalog.data))
        self.assertNotIn(self.beta_plan.plan_code,str(catalog.data))
        response=self.client.post(url+"subscribe/",{"plan_code":self.beta_plan.plan_code},format="json",**self.headers)
        self.assertEqual(response.status_code,404)
        self.assertFalse(UserSubscription.objects.filter(user=self.user,subscription_plan=self.beta_plan).exists())
        for plan in (self.alpha_plan,self.global_plan):
            response=self.client.post(url+"subscribe/",{"plan_code":plan.plan_code},format="json",**self.headers)
            self.assertEqual(response.status_code,201,response.data)
        historical=self.sub(self.beta_plan)
        self.alpha_plan.is_active=False
        self.alpha_plan.save(update_fields=["is_active"])
        history=self.client.get(url+"me/",**self.headers)
        self.assertEqual(history.status_code,200)
        self.assertIn(self.alpha_plan.plan_code,str(history.data))
        self.assertIn(self.global_plan.plan_code,str(history.data))
        self.assertNotIn(self.beta_plan.plan_code,str(history.data))
        self.assertTrue(UserSubscription.objects.filter(pk=historical.pk).exists())
        self.client.force_authenticate(user=None)
        public=self.client.get(url+"plans/")
        self.assertEqual(public.status_code,200)
        self.assertIn(self.global_plan.plan_code,str(public.data))
        self.assertNotIn(self.beta_plan.plan_code,str(public.data))

    def test_entitlement_is_bound_to_current_tenant_and_dates(self):
        self.sub(self.beta_plan) # Legacy foreign receipt without membership.
        self.sub(self.alpha_plan,start=timezone.now()+timedelta(hours=1))
        self.assertFalse(user_has_entitlement(self.user,organization_id=self.alpha.pk))
        self.assertFalse(user_has_entitlement(self.user,organization_id=self.beta.pk))
        self.assertFalse(user_has_entitlement(self.user))
        self.sub(self.alpha_plan)
        self.assertTrue(user_has_entitlement(self.user,organization_id=self.alpha.pk))
        self.assertFalse(user_has_entitlement(self.user,organization_id=self.beta.pk))
        self.assertFalse(user_has_entitlement(self.user))
        self.sub(self.global_plan)
        self.assertTrue(user_has_entitlement(self.user))
        self.assertTrue(user_has_entitlement(self.user,organization_id=self.alpha.pk))
        self.assertTrue(user_has_entitlement(self.user,organization_id=self.beta.pk))
        self.assertFalse(user_has_entitlement(self.user,required_plan_code=self.beta_plan.plan_code,organization_id=self.beta.pk))

    def test_generated_entitlement_scope_matrix(self):
        # 3 plan scopes x 3 statuses x 3 date states x 2 access flags x 2
        # membership states x 3 target scopes x 3 required-code states = 972.
        from itertools import product
        now=timezone.now()
        beta=OrganizationMembership.objects.create(user=self.user,organization=self.beta,
            role=self.member.role,signup_plan="FREE",is_active=True)
        sub=self.sub(self.global_plan)
        plans=(self.alpha_plan,self.beta_plan,self.global_plan)
        dates={"future":(now+timedelta(days=1),now+timedelta(days=2)),
               "valid":(now-timedelta(days=1),now+timedelta(days=1)),
               "expired":(now-timedelta(days=2),now-timedelta(days=1))}
        statuses=(UserSubscription.Status.ACTIVE,UserSubscription.Status.PENDING,UserSubscription.Status.EXPIRED)
        for plan,status,date_state,access,beta_active in product(plans,statuses,dates,(False,True),(False,True)):
            plan.recommendation_access=access
            plan.save(update_fields=["recommendation_access"])
            beta.is_active=beta_active
            beta.save(update_fields=["is_active"])
            sub.subscription_plan=plan
            sub.status=status
            sub.start_date,sub.end_date=dates[date_state]
            sub.save(update_fields=["subscription_plan","status","start_date","end_date"])
            active_memberships={self.alpha.pk}
            if beta_active:
                active_memberships.add(self.beta.pk)
            for target,required in product((self.alpha.pk,self.beta.pk,None),(None,plan.plan_code,"NO-SUCH-PLAN")):
                eligible=(status==UserSubscription.Status.ACTIVE and date_state=="valid" and access
                          and (plan.organization_id is None or (plan.organization_id==target and target in active_memberships))
                          and required in (None,plan.plan_code))
                with self.subTest(plan=plan.plan_code,status=status,date=date_state,access=access,
                                  beta=beta_active,target=target,required=required):
                    self.assertEqual(user_has_entitlement(self.user,required_plan_code=required,organization_id=target),eligible)

    def test_recommendation_list_cache_and_detail_are_tenant_specific(self):
        self.sub(self.alpha_plan)
        exchange,_=Exchange.objects.get_or_create(exchange_code="NSE",defaults={"exchange_name":"NSE"})
        def rec(org,visibility=Recommendation.Visibility.PREMIUM):
            return Recommendation.objects.create(organization=org,recommendation_code=f"AUDIT-{org.slug}-{visibility}",title=org.slug,
                underlying_symbol="SYNTHETIC",exchange=exchange,created_by=self.user,status=Recommendation.Status.PUBLISHED,
                visibility=visibility)
        alpha,beta=rec(self.alpha),rec(self.beta)
        beta_free=rec(self.beta,Recommendation.Visibility.FREE)
        url="/api/v1/recommendations/"
        # A single tenant identity has an implicit tenant scope even if the
        # frontend omits its header. Foreign free details must not leak.
        result=self.client.get(url)
        self.assertEqual(result.status_code,200)
        self.assertEqual({item["recommendation_code"] for item in result.data["results"]},{alpha.recommendation_code})
        self.assertEqual(self.client.get(f"{url}{beta_free.pk}/").status_code,404)
        # A standalone investor retains the public marketplace but premium
        # permissions do not inherit the other user's subscription.
        outsider=get_user_model().objects.create_user(email="standalone-audit@example.test",is_verified=True)
        self.client.force_authenticate(outsider)
        public=self.client.get(url)
        self.assertEqual(public.status_code,200)
        self.assertIn(beta_free.recommendation_code,{item["recommendation_code"] for item in public.data["results"]})
        self.assertEqual(self.client.get(f"{url}{beta_free.pk}/").status_code,200)
        self.client.force_authenticate(self.user)
        # A historical shared identity must choose a tenant explicitly.
        OrganizationMembership.objects.create(user=self.user,organization=self.beta,role=self.member.role,signup_plan="FREE")
        self.assertEqual(self.client.get(url).status_code,400)
        self.assertEqual(self.client.get(f"{url}{alpha.pk}/",**self.headers).status_code,200)
        self.assertEqual(self.client.get(f"{url}{beta.pk}/",HTTP_X_ORGANIZATION_ID=str(self.beta.pk)).status_code,403)
        # The request-local cache remains safe for a mixed public/resource list.
        from apps.recommendations.views import _recommendation_list_access
        has_access=_recommendation_list_access(self.user)
        self.assertTrue(has_access(alpha))
        self.assertFalse(has_access(beta))
        self.assertTrue(has_access(alpha))
