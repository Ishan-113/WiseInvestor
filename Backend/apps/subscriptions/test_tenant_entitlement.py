from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models.deletion import ProtectedError
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Role
from apps.organizations.models import Organization, OrganizationMembership
from apps.research.models import ResearchArticle
from apps.subscriptions.models import SubscriptionPlan, UserSubscription


class TenantEntitlementTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            email="entitlement@example.test", is_active=True, is_verified=True,
        )
        self.alpha = Organization.objects.create(name="Alpha", slug="alpha", code="ALPHA")
        self.beta = Organization.objects.create(name="Beta", slug="beta", code="BETA")
        role = Role.objects.get(role_name=Role.RoleName.ORG_MEMBER)
        for org in (self.alpha, self.beta):
            OrganizationMembership.objects.create(user=self.user, organization=org, role=role)
        self.plan = SubscriptionPlan.objects.create(
            organization=self.alpha, plan_code="ALPHA-FIXTURE", price=0,
        )
        now = timezone.now()
        UserSubscription.objects.create(
            user=self.user, subscription_plan=self.plan, start_date=now,
            end_date=now + timedelta(days=1), status=UserSubscription.Status.ACTIVE,
        )
        self.client.force_authenticate(self.user)

    def test_research_list_only_includes_paid_content_in_the_entitled_workspace(self):
        for org, entitled in ((self.alpha, True), (self.beta, False)):
            with self.subTest(organization=org.slug):
                article = ResearchArticle.objects.create(
                    organization=org, author=self.user, title="Fixture", body="Full analysis",
                    status=ResearchArticle.Status.PUBLISHED,
                    visibility=ResearchArticle.Visibility.PREMIUM,
                )
                article.attachments.create(file_reference="fixture.pdf", file_name="Fixture")
                headers = {"HTTP_X_ORGANIZATION_ID": str(org.pk)}
                listing = self.client.get(reverse("research:research-list"), **headers)
                self.assertEqual(listing.status_code, 200)
                [result] = listing.data["results"]
                self.assertEqual(result["id"], article.pk)
                self.assertEqual(result["body"], article.body if entitled else "")
                self.assertEqual(len(result["attachments"]), int(entitled))
                detail = self.client.get(reverse("research:research-detail", args=[article.pk]), **headers)
                self.assertEqual(detail.status_code, 200 if entitled else 403)

    def test_plan_catalog_checkout_and_subscription_list_follow_the_workspace(self):
        headers = {"HTTP_X_ORGANIZATION_ID": str(self.beta.pk)}
        listing = self.client.get(reverse("subscriptions:plan-list"), **headers)
        self.assertEqual(listing.status_code, 200)
        self.assertNotIn(self.plan.plan_code, [plan["plan_code"] for plan in listing.data["data"]])
        subscriptions = self.client.get(reverse("subscriptions:my-subscriptions"), **headers)
        self.assertEqual(subscriptions.status_code, 200)
        self.assertEqual(subscriptions.data["data"], [])
        checkout = self.client.post(
            reverse("subscriptions:subscribe"), {"plan_code": self.plan.plan_code},
            format="json", **headers,
        )
        self.assertEqual(checkout.status_code, 404)
        self.assertEqual(UserSubscription.objects.filter(user=self.user).count(), 1)

    def test_workspace_deletion_cannot_convert_private_plans_to_platform_plans(self):
        unused_plan = SubscriptionPlan.objects.create(
            organization=self.beta, plan_code="UNUSED-FIXTURE", price=0,
        )
        self.beta.delete()
        self.assertFalse(SubscriptionPlan.objects.filter(pk=unused_plan.pk).exists())

        with self.assertRaises(ProtectedError):
            self.alpha.delete()
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.organization_id, self.alpha.pk)
