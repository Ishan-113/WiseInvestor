from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Role, User, UserRole
from apps.organizations.models import Organization, OrganizationMembership
from apps.subscriptions.models import SubscriptionPlan, UserSubscription


class ExistingInvestorSignupPlanTests(TestCase):
    def test_backfill_scopes_investors_and_preserves_existing_access_exceptions(self):
        org = Organization.objects.create(name="Main", slug="main", code="MAIN")
        other = Organization.objects.create(name="Other", slug="other", code="OTHER")
        investor, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)
        analyst, _ = Role.objects.get_or_create(role_name=Role.RoleName.RESEARCH_ANALYST)

        def member(label, *, tier="", active=True, staff=False, verified=True, role=investor):
            user = User.objects.create_user(email=f"{label}@example.com", password="TestPassword!541",
                is_verified=verified, is_staff=staff)
            return OrganizationMembership.objects.create(
                organization=org, user=user, role=role, is_active=active, signup_plan=tier,
            )

        requires = [member("investor"), member("paid-elsewhere")]
        paid = member("paid")
        protected = [
            member("selected", tier="GOLD"), member("staff", staff=True),
            member("analyst", role=analyst), member("inactive", active=False),
            member("unverified", verified=False), paid,
        ]
        staff_role = member("has-staff-role")
        UserRole.objects.create(user=staff_role.user, role=analyst)
        protected.append(staff_role)
        staff_other_org = member("staff-other-org")
        OrganizationMembership.objects.create(
            user=staff_other_org.user, organization=other, role=analyst,
        )
        protected.append(staff_other_org)
        for membership, plan_org in [(paid, org), (requires[1], other)]:
            plan = SubscriptionPlan.objects.create(
                organization=plan_org, plan_name=plan_org.name, plan_code=plan_org.code, price=100,
            )
            UserSubscription.objects.create(
                user=membership.user, subscription_plan=plan, status="ACTIVE",
                start_date=timezone.now() - timedelta(days=1),
                end_date=timezone.now() + timedelta(days=1),
            )
        originals = {row.pk: row.signup_plan for row in protected}

        migration = import_module("apps.organizations.migrations.0008_existing_investor_signup_plans")
        for _ in range(2):
            migration.mark_existing_investors(apps, SimpleNamespace(connection=connection))
            for row in requires:
                row.refresh_from_db()
                self.assertEqual(row.signup_plan, "PENDING")
            for row in protected:
                row.refresh_from_db()
                self.assertEqual(row.signup_plan, originals[row.pk])
