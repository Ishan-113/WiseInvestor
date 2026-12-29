"""Synthetic enrollment display parity, scoping and bounded query regression."""
from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.session_tokens import SessionRefreshToken
from apps.brokers.models import Broker, UserBrokerAccount
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.preferences import broker_required
from apps.recommendations.strategy_models import StrategyPreference


def fixture(prefix, count):
    user = User.objects.create_user(email=f"{prefix}@example.test", first_name="Synthetic",
                                    is_active=True, is_verified=True)
    role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)
    members = []
    for i in range(count):
        org = Organization.objects.create(name=f"{prefix}-{i:02d}", code=f"{prefix}{i}", slug=f"{prefix}-{i}")
        member = OrganizationMembership.objects.create(organization=org, user=user, role=role,
                is_active=True, is_default=(i == 0), signup_plan=OrganizationMembership.SignupPlan.GOLD)
        StrategyPreference.objects.create(membership=member, completed=False)
        members.append(member)
    User.objects.filter(pk=user.pk).update(created_at=datetime(2026, 1, 1, tzinfo=utc.utc),
                                           updated_at=datetime(2026, 1, 1, tzinfo=utc.utc))
    return user, members


def client_for(user):
    client = APIClient()
    token = SessionRefreshToken.for_user(user).access_token
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


class MeMembershipQueryTests(TestCase):
    def test_many_pending_memberships_have_constant_queries(self):
        one, _ = fixture("single", 1)
        many, _ = fixture("many", 12)
        counts = []
        for user in (one, many):
            client = client_for(user)
            with CaptureQueriesContext(connection) as ctx:
                response = client.get(reverse("accounts:me"))
            self.assertEqual(response.status_code, 200)
            self.assertTrue(all(m["strategy_onboarding_required"] and m["strategy_broker_required"]
                                for m in response.json()["data"]["organizations"]))
            counts.append(len(ctx))
        self.assertEqual(counts[0], counts[1])
        self.assertLessEqual(counts[1], 6)

    def test_flags_match_exact_predicate_and_omit_invalid_memberships(self):
        user, members = fixture("flags", 10)
        live = Broker.objects.create(broker_code="SYNLIVE", broker_name="Synthetic Live")
        mock = Broker.objects.create(broker_code="mOcK", broker_name="Synthetic Mock")
        demo = Broker.objects.create(broker_code="SYNDEMO", broker_name="Synthetic Demo",
                                     connection_mode=Broker.ConnectionMode.DEMO)
        inactive = Broker.objects.create(broker_code="SYNSTOP", broker_name="Synthetic Stopped", is_active=False)
        other = User.objects.create_user(email="other@example.test", is_verified=True)

        def account(index, broker=live, owner=user, **extra):
            defaults = dict(user=owner, organization=members[index].organization,
                            broker=broker, broker_client_id=f"synthetic-{index}-{owner.pk}",
                            status=UserBrokerAccount.Status.CONNECTED, is_connected=True)
            defaults.update(extra)
            return UserBrokerAccount.objects.create(**defaults)

        account(0)  # null expiry is usable, only in its own organization
        account(1, token_expiry=timezone.now() + timedelta(days=1))
        account(2, token_expiry=timezone.now() - timedelta(days=1))
        account(3, broker=mock)
        account(4, broker=demo)
        account(5, broker=inactive)
        account(6, owner=other)
        account(7, is_connected=False)
        account(8, status=UserBrokerAccount.Status.PENDING)
        # Completed and legacy differ. Invalid memberships must stay absent.
        StrategyPreference.objects.filter(membership=members[9]).update(completed=True)
        legacy = Organization.objects.create(name="legacy", code="LEGTEST", slug="legacy-test")
        legacy_member = OrganizationMembership.objects.create(user=user, organization=legacy,
                role=members[0].role, signup_plan="")
        revoked = Organization.objects.create(name="revoked", code="REVTEST", slug="revoked-test")
        OrganizationMembership.objects.create(user=user, organization=revoked,
                role=members[0].role, is_active=False)
        stopped = Organization.objects.create(name="stopped", code="STOPTEST", slug="stopped-test", is_active=False)
        OrganizationMembership.objects.create(user=user, organization=stopped, role=members[0].role)

        client = client_for(user)
        response = client.get(reverse("accounts:me"))
        self.assertEqual(response.status_code, 200)
        out = {m["organization_id"]: m for m in response.json()["data"]["organizations"]}
        self.assertEqual(set(out), {m.organization_id for m in members} | {legacy.pk})
        ordered = response.json()["data"]["organizations"]
        expected = sorted(members + [legacy_member],
                          key=lambda m: (not m.is_default, m.organization.name))
        self.assertEqual([m["organization_id"] for m in ordered],
                         [m.organization_id for m in expected])
        for member in members + [legacy_member]:
            self.assertEqual(out[member.organization_id]["strategy_broker_required"], broker_required(member))
        self.assertEqual([out[m.organization_id]["strategy_broker_required"] for m in members],
                         [False, False, True, True, True, True, True, True, True, False])
        self.assertTrue(out[members[9].organization_id]["strategy_onboarding_completed"])
        self.assertFalse(out[legacy.pk]["strategy_onboarding_completed"])
        self.assertFalse(out[legacy.pk]["strategy_onboarding_required"])
        # No stale request cache after lifecycle change.
        UserBrokerAccount.objects.filter(user=user, organization=members[0].organization).update(is_connected=False)
        out = client.get(reverse("accounts:me")).json()["data"]["organizations"]
        self.assertTrue(next(m for m in out if m["organization_id"] == members[0].organization_id)["strategy_broker_required"])

    def test_exact_expiry_boundary(self):
        user, members = fixture("cutoff", 1)
        broker = Broker.objects.create(broker_code="SYNCUTOFF", broker_name="Synthetic Cutoff")
        now = timezone.now()
        account = UserBrokerAccount.objects.create(user=user, organization=members[0].organization,
            broker=broker, broker_client_id="synthetic-cutoff",
            status=UserBrokerAccount.Status.CONNECTED, is_connected=True, token_expiry=now)
        client = client_for(user)
        def required():
            return client.get(reverse("accounts:me")).json()["data"]["organizations"][0]["strategy_broker_required"]
        with patch("apps.recommendations.preferences.timezone.now", return_value=now):
            self.assertTrue(required())
            UserBrokerAccount.objects.filter(pk=account.pk).update(token_expiry=now + timedelta(microseconds=1))
            self.assertFalse(required())

    def test_no_memberships_and_revoked_credentials(self):
        user = User.objects.create_user(email="empty@example.test", is_verified=True)
        client = client_for(user)
        response = client.get(reverse("accounts:me"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["organizations"], [])
        User.objects.filter(pk=user.pk).update(is_active=False)
        self.assertIn(client.get(reverse("accounts:me")).status_code, (401, 403))
