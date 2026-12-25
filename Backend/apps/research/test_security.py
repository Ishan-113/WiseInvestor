from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member
from apps.research.models import ResearchArticle, ResearchAttachment
from apps.subscriptions.models import SubscriptionPlan, UserSubscription


class ResearchSecurityTests(TestCase):
    def setUp(self):
        self.alpha = Organization.objects.create(name="Research Alpha", code="RA", slug="research-alpha")
        self.beta = Organization.objects.create(name="Research Beta", code="RB", slug="research-beta")
        self.reader = User.objects.create_user(email="reader@example.test", password="SyntheticOnly123", first_name="Reader", is_verified=True)
        self.author = User.objects.create_user(email="author@example.test", password="SyntheticOnly123", first_name="Author", is_verified=True)
        add_or_update_member(organization=self.alpha, user=self.reader, role_name=Role.RoleName.ORG_MEMBER)
        self.client = APIClient()
        self.client.force_authenticate(self.reader)
        self.url = "/api/v1/research/"
        self.own = self.article(self.alpha, "OWN_PREMIUM")
        self.foreign = self.article(self.beta, "FOREIGN_PREMIUM")
        self.free = self.article(self.alpha, "OWN_FREE", visibility="FREE")

    def article(self, organization, marker, visibility="PREMIUM"):
        article = ResearchArticle.objects.create(
            organization=organization, author=self.author, title=marker,
            body=f"{marker}_BODY", visibility=visibility, status="PUBLISHED",
        )
        ResearchAttachment.objects.create(article=article, file_name="fixture.txt", file_reference=f"{marker}_ATTACHMENT")
        return article

    def test_tenant_scope_and_premium_list_redaction(self):
        result = self.client.get(self.url)
        self.assertEqual(result.status_code, 200)
        self.assertContains(result, "OWN_PREMIUM")
        self.assertNotContains(result, "OWN_PREMIUM_BODY")
        self.assertNotContains(result, "OWN_PREMIUM_ATTACHMENT")
        self.assertNotContains(result, "FOREIGN_PREMIUM")
        self.assertContains(result, "OWN_FREE_BODY")
        self.assertContains(result, "OWN_FREE_ATTACHMENT")
        self.assertEqual(self.client.get(f"{self.url}{self.foreign.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"{self.url}{self.own.pk}/").status_code, 403)
        self.assertEqual(self.client.get(f"{self.url}{self.free.pk}/").status_code, 200)
        self.assertEqual(self.client.get(self.url, HTTP_X_ORGANIZATION_ID=str(self.beta.pk)).status_code, 403)

    def test_matching_subscription_unlocks_premium(self):
        foreign_plan = SubscriptionPlan.objects.create(organization=self.beta, plan_code="RBPAID", plan_name="Beta Paid", price=500)
        own_plan = SubscriptionPlan.objects.create(organization=self.alpha, plan_code="RAPAID", plan_name="Alpha Paid", price=500)
        now = timezone.now()
        subscription = UserSubscription.objects.create(user=self.reader, subscription_plan=foreign_plan,
                                                       start_date=now, end_date=now + timedelta(days=1), status="ACTIVE")
        self.assertEqual(self.client.get(f"{self.url}{self.own.pk}/").status_code, 403)
        subscription.subscription_plan = own_plan
        subscription.save(update_fields=["subscription_plan"])
        self.assertContains(self.client.get(self.url), "OWN_PREMIUM_BODY")
        self.assertContains(self.client.get(self.url), "OWN_PREMIUM_ATTACHMENT")
        self.assertEqual(self.client.get(f"{self.url}{self.own.pk}/").status_code, 200)

    def test_standalone_public_free_but_not_premium(self):
        self.client.force_authenticate(self.author)
        result = self.client.get(self.url)
        self.assertContains(result, "OWN_FREE_BODY")
        self.assertNotContains(result, "FOREIGN_PREMIUM_BODY")
        self.assertNotContains(result, "FOREIGN_PREMIUM_ATTACHMENT")
