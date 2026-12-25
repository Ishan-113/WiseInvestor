"""Order-stream authorization against isolated database and mocked channels only."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlencode

from asgiref.sync import async_to_sync
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Role, User
from apps.accounts.services import issue_tokens_for_user
from apps.executions.models import TradeExecution
from apps.instruments.models import Exchange
from apps.orders.consumers import OrderUpdatesConsumer
from apps.organizations.models import Organization, OrganizationMembership
from apps.recommendations.models import Recommendation


class OrderWebsocketSecurityTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="ws-legacy@example.test", password="fixture", is_active=True, is_verified=True)
        self.other = User.objects.create_user(email="ws-other@example.test", password="fixture", is_active=True, is_verified=True)
        self.org_a = Organization.objects.create(slug="ws-alpha", name="WS Alpha", code="WS-ALPHA")
        self.org_b = Organization.objects.create(slug="ws-beta", name="WS Beta", code="WS-BETA")
        role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)
        self.member_a = OrganizationMembership.objects.create(user=self.user, organization=self.org_a, role=role)
        self.member_b = OrganizationMembership.objects.create(user=self.user, organization=self.org_b, role=role)
        exchange, _ = Exchange.objects.get_or_create(exchange_code="WSX", defaults={"exchange_name": "Fixture exchange"})
        self.executions = []
        for org, suffix in ((self.org_a, "A"), (self.org_b, "B")):
            rec = Recommendation.objects.create(organization=org, recommendation_code=f"WS-REC-{suffix}", title="Synthetic order", underlying_symbol="FIX", exchange=exchange, created_by=self.user)
            self.executions.append(TradeExecution.objects.create(user=self.user, recommendation=rec, execution_code=f"WS-EXEC-{suffix}", idempotency_key=f"fixture-{suffix}", execution_mode=TradeExecution.ExecutionMode.MANUAL))

    def consumer(self, token=None, org=None, *, raw_query=None, headers=None):
        ob = OrderUpdatesConsumer()
        query = {"token": token if token is not None else issue_tokens_for_user(self.user)["access"]}
        if org is not None:
            query["organization_id"] = org.pk
        ob.scope = {"query_string": raw_query if raw_query is not None else urlencode(query).encode(), "headers": headers or []}
        ob.channel_name = "fixture-channel"
        ob.channel_layer = SimpleNamespace(group_add=AsyncMock(), group_discard=AsyncMock())
        ob.accept = AsyncMock()
        ob.close = AsyncMock()
        ob.send_json = AsyncMock()
        async_to_sync(ob.connect)()
        return ob

    def test_legacy_access_rejected_by_stream(self):
        ob = self.consumer(str(AccessToken.for_user(self.user)), self.org_a)
        ob.accept.assert_not_awaited()
        ob.close.assert_awaited()
        ob.channel_layer.group_add.assert_not_awaited()

    def test_inactive_and_unverified_users_rejected(self):
        token = issue_tokens_for_user(self.user)["access"]
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        inactive = self.consumer(token, self.org_a)
        inactive.accept.assert_not_awaited()
        inactive.close.assert_awaited()
        self.user.is_active = True
        self.user.is_verified = False
        self.user.save(update_fields=["is_active", "is_verified"])
        unverified = self.consumer(token, self.org_a)
        unverified.accept.assert_not_awaited()
        unverified.close.assert_awaited()

    def test_tenant_scope_and_revocation_on_delivery(self):
        ambiguous = self.consumer()
        ambiguous.accept.assert_not_awaited()
        ambiguous.close.assert_awaited()
        ob = self.consumer(org=self.org_a)
        ob.accept.assert_awaited_once()
        own = {"execution_id": self.executions[0].pk, "execution_status": "PENDING"}
        foreign = {"execution_id": self.executions[1].pk, "execution_status": "PENDING"}
        async_to_sync(ob.order_update)({"payload": own})
        ob.send_json.assert_awaited_once_with(own)
        async_to_sync(ob.order_update)({"payload": foreign})
        self.assertEqual(ob.send_json.await_count, 1)
        self.member_a.is_active = False
        self.member_a.save(update_fields=["is_active"])
        async_to_sync(ob.order_update)({"payload": own})
        self.assertEqual(ob.send_json.await_count, 1)
        ob.close.assert_awaited()

    def test_expired_absolute_session_rejected(self):
        # Construct a signed access token whose JWT expiry is valid but absolute session is expired.
        access = AccessToken.for_user(self.user)
        access["session_expires_at"] = int((timezone.now() - timedelta(seconds=1)).timestamp())
        ob = self.consumer(str(access), self.org_a)
        ob.accept.assert_not_awaited()
        ob.close.assert_awaited()

    def test_standalone_verified_user_can_connect_but_not_receive_foreign_execution(self):
        ob = self.consumer(issue_tokens_for_user(self.other)["access"])
        ob.accept.assert_awaited_once()
        async_to_sync(ob.order_update)({"payload": {"execution_id": self.executions[0].pk}})
        ob.send_json.assert_not_awaited()

    def test_nonmember_explicit_scope_is_rejected(self):
        ob = self.consumer(issue_tokens_for_user(self.other)["access"], self.org_a)
        ob.accept.assert_not_awaited()
        ob.close.assert_awaited()

    def test_conflicting_or_duplicate_scope_input_is_rejected(self):
        token = issue_tokens_for_user(self.user)["access"]
        duplicate = urlencode([("token", token), ("organization_id", self.org_a.pk), ("organization_id", self.org_b.pk)]).encode()
        dup = self.consumer(token, raw_query=duplicate)
        dup.accept.assert_not_awaited()
        dup.close.assert_awaited()
        mismatch = self.consumer(token, self.org_a, headers=[(b"x-organization-id", str(self.org_b.pk).encode())])
        mismatch.accept.assert_not_awaited()
        mismatch.close.assert_awaited()
