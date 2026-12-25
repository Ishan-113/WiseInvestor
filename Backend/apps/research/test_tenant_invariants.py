"""Deterministic cross-product of synthetic identities, scopes and article states.

The expected decisions are declared independently of application permission,
scope, and entitlement helpers. This is regression coverage, not a formal proof.
"""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.organizations.models import Organization
from apps.organizations.services import add_or_update_member
from apps.research.models import ResearchArticle, ResearchAttachment
from apps.subscriptions.models import SubscriptionPlan, UserSubscription


class TenantResearchInvariantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.orgs = {
            label: Organization.objects.create(name=label, code=f"INV-{label}", slug=f"inv-{label.lower()}", is_active=label != "C")
            for label in ("A", "B", "C")
        }
        cls.users = {}

        def user(label, *, verified=True, active=True, org=None, superuser=False):
            instance = User.objects.create_user(
                email=f"{label}@invariant.example.test", password="SyntheticOnly123!",
                first_name=label, is_verified=verified, is_active=active, is_superuser=superuser,
                account_organization_id=cls.orgs[org].pk if org else None,
            )
            cls.users[label] = instance
            return instance

        def member(instance, org, role=Role.RoleName.ORG_MEMBER, active=True):
            add_or_update_member(organization=cls.orgs[org], user=instance, role_name=role, is_active=active)

        def subscribe(instance, org):
            plan = SubscriptionPlan.objects.create(
                organization=cls.orgs.get(org), plan_code=f"INV-{instance.pk}", plan_name="Fixture plan", price=0,
            )
            now = timezone.now()
            UserSubscription.objects.create(user=instance, subscription_plan=plan, start_date=now-timedelta(days=1),
                                            end_date=now+timedelta(days=1), status=UserSubscription.Status.ACTIVE)

        author = user("standalone")
        subscribe(user("global-paid"), None)
        a_paid = user("a-paid", org="A")
        member(a_paid, "A")
        subscribe(a_paid, "A")
        downgraded = user("downgraded", org="A")
        member(downgraded, "A", Role.RoleName.RESEARCH_ANALYST)
        member(downgraded, "A")
        member(user("b-analyst", org="B"), "B", Role.RoleName.RESEARCH_ANALYST)
        member(user("a-support", org="A"), "A", Role.RoleName.SUPPORT)
        member(user("a-admin", org="A"), "A", Role.RoleName.ORG_ADMIN)
        shared = user("shared")
        member(shared, "A")
        member(shared, "B")
        subscribe(shared, "B")
        revoked = user("revoked", org="A")
        member(revoked, "A", Role.RoleName.RESEARCH_ANALYST)
        member(revoked, "A", Role.RoleName.RESEARCH_ANALYST, active=False)
        member(user("inactive-org", org="C"), "C")
        deleted_scope = user("missing-membership", org="A")
        assign_role(deleted_scope, Role.RoleName.RESEARCH_ANALYST)
        user("platform-admin", superuser=True)
        assign_role(user("platform-analyst"), Role.RoleName.RESEARCH_ANALYST)
        member(user("unverified", verified=False, org="A"), "A")
        member(user("inactive", active=False, org="A"), "A")

        cls.articles = {}
        for org in ("A", "B", "C", "GLOBAL"):
            for visibility in ("FREE", "PREMIUM"):
                label = f"{org}-{visibility}"
                cls.articles[label] = cls.make_article(author, org, visibility, "PUBLISHED", label)
        for status in ("DRAFT", "ARCHIVED"):
            label = f"A-{status}"
            cls.articles[label] = cls.make_article(author, "A", "PREMIUM", status, label)

    @classmethod
    def make_article(cls, author, org, visibility, state, label):
        article = ResearchArticle.objects.create(organization=cls.orgs.get(org), author=author, title=label,
                                                body=f"BODY:{label}", visibility=visibility, status=state)
        ResearchAttachment.objects.create(article=article, file_name="fixture.txt", file_reference=f"ATTACH:{label}")
        return article

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.public_url = "/api/v1/research/"
        self.scopes = {
            "implicit": ("", {}),
            "A": ("", {"HTTP_X_ORGANIZATION_ID": str(self.orgs["A"].pk)}),
            "B": (f"?organization_id={self.orgs['B'].pk}", {}),
            "C": ("", {"HTTP_X_ORGANIZATION_ID": str(self.orgs["C"].pk)}),
            "missing": ("?organization_id=999999", {}),
            "invalid": ("?organization_id=not-an-id", {}),
        }

    def authenticate(self, label):
        self.client.force_authenticate(User.objects.get(pk=self.users[label].pk))

    def test_published_research_list_and_detail_matrix(self):
        # The first four columns specify implicit/A/B/C behavior as either the
        # visible organizations or the denied HTTP status. Last column lists
        # premium organizations the fixture deliberately entitles.
        public = {"A", "B", "GLOBAL"}
        fixtures = {
            "standalone": (public, 403, 403, 403, set()),
            "global-paid": (public, 403, 403, 403, public),
            "a-paid": ({"A"}, {"A"}, 403, 403, {"A"}),
            "downgraded": ({"A"}, {"A"}, 403, 403, set()),
            "b-analyst": ({"B"}, 403, {"B"}, 403, {"B"}),
            "a-support": ({"A"}, {"A"}, 403, 403, set()),
            "a-admin": ({"A"}, {"A"}, 403, 403, {"A"}),
            "shared": (400, {"A"}, {"B"}, 403, {"B"}),
            "revoked": (403, 403, 403, 403, set()),
            "inactive-org": (403, 403, 403, 403, set()),
            "missing-membership": (403, 403, 403, 403, set()),
            "platform-admin": (public, {"A"}, {"B"}, {"C"}, {"A", "B", "C", "GLOBAL"}),
            "platform-analyst": (public, 403, 403, 403, public),
            "unverified": (403, 403, 403, 403, set()),
            "inactive": (403, 403, 403, 403, set()),
        }
        for principal, (implicit, alpha, beta, charlie, unlocked) in fixtures.items():
            self.authenticate(principal)
            denied_before_scope = principal in {"unverified", "inactive"}
            outcomes = {
                "implicit": implicit, "A": alpha, "B": beta, "C": charlie,
                "missing": 403 if denied_before_scope else 404,
                "invalid": 403 if denied_before_scope else 400,
            }
            for scope, outcome in outcomes.items():
                suffix, headers = self.scopes[scope]
                with self.subTest(principal=principal, scope=scope, endpoint="list"):
                    response = self.client.get(self.public_url + suffix, **headers)
                    self.assertEqual(response.status_code, outcome if isinstance(outcome, int) else 200)
                    if isinstance(outcome, set):
                        expected = {name for name, article in self.articles.items()
                                    if name.split("-")[0] in outcome and article.status == "PUBLISHED"}
                        rows = {row["title"]: row for row in response.data["results"]}
                        self.assertEqual(set(rows), expected)
                        for name, row in rows.items():
                            can_read = name.endswith("-FREE") or name.split("-")[0] in unlocked
                            self.assertEqual(row["body"], f"BODY:{name}" if can_read else "")
                            self.assertEqual([attachment["file_reference"] for attachment in row["attachments"]],
                                             [f"ATTACH:{name}"] if can_read else [])
                for name, article in self.articles.items():
                    with self.subTest(principal=principal, scope=scope, endpoint="detail", article=name):
                        detail = self.client.get(f"{self.public_url}{article.pk}/{suffix}", **headers)
                        if isinstance(outcome, int):
                            expected_status = outcome
                        elif name.split("-")[0] not in outcome or article.status != "PUBLISHED":
                            expected_status = 404
                        elif name.endswith("-PREMIUM") and name.split("-")[0] not in unlocked:
                            expected_status = 403
                        else:
                            expected_status = 200
                        self.assertEqual(detail.status_code, expected_status)
                        if expected_status == 200:
                            self.assertEqual(detail.data["data"]["body"], f"BODY:{name}")
                            self.assertEqual(detail.data["data"]["attachments"][0]["file_reference"], f"ATTACH:{name}")
                        else:
                            self.assertNotIn(f"BODY:{name}".encode(), detail.content)
                            self.assertNotIn(f"ATTACH:{name}".encode(), detail.content)

    def test_staff_research_admin_and_support_matrix(self):
        # Staff actions are not interchangeable: analyst read access is not
        # support/user-management access. Tenant administrative reads still
        # require the selected organization and do not expose foreign rows.
        fixtures = {
            "a-admin": ({"implicit", "A"}, {"implicit", "A"}),
            "b-analyst": ({"implicit", "B"}, set()),
            "a-support": (set(), {"implicit", "A"}),
            "downgraded": (set(), set()),
            "revoked": (set(), set()),
            "missing-membership": (set(), set()),
            "platform-admin": ({"implicit", "A", "B", "C"}, {"implicit", "A", "B", "C"}),
            "platform-analyst": ({"implicit"}, set()),
        }
        for principal, (research_scopes, user_scopes) in fixtures.items():
            self.authenticate(principal)
            for scope in ("implicit", "A", "B", "C"):
                suffix, headers = self.scopes[scope]
                for endpoint, allowed in (("research", research_scopes), ("users", user_scopes)):
                    with self.subTest(principal=principal, scope=scope, endpoint=endpoint):
                        result = self.client.get(f"/api/v1/admin/{endpoint}/{suffix}", **headers)
                        self.assertEqual(result.status_code, 200 if scope in allowed else 403)
                        if result.status_code == 200 and endpoint == "research" and principal != "platform-admin" and principal != "platform-analyst":
                            expected_org = "A" if principal == "a-admin" else "B"
                            self.assertTrue(result.data["results"])
                            self.assertEqual({row["organization_id"] for row in result.data["results"]}, {self.orgs[expected_org].pk})

    def test_anonymous_research_requires_authentication(self):
        for path in (self.public_url, f"{self.public_url}{self.articles['A-FREE'].pk}/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)
