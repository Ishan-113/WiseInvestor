"""Tests for broker catalog, tenant scoping, lifecycle, limits, sync, and audit."""
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.brokers.models import (
    Broker,
    BrokerAuthSession,
    BrokerConnectionEvent,
    UserBrokerAccount,
)
from apps.organizations.models import Organization, OrganizationMembership
from apps.subscriptions.models import SubscriptionPlan, UserSubscription
from integrations.brokers.mock import MockBrokerAdapter


@override_settings(
    OTP_USE_DJANGO_CACHE=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    BROKER_DEFAULT_MAX_ACCOUNTS=3,
    BROKER_ALLOW_STATELESS_CALLBACK=False,
)
class BrokerConnectionTests(TestCase):
    def setUp(self):
        MockBrokerAdapter.reset_mock_stores()
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="broker-user@wiseinvestor.in",
            password="StrongPassword!123",
            first_name="Broker",
            last_name="User",
            is_verified=True,
            is_active=True,
        )
        assign_role(self.user, Role.RoleName.USER)
        self.client.force_authenticate(user=self.user)
        self.mock_broker, _ = Broker.objects.get_or_create(
            broker_code="MOCK",
            organization=None,
            defaults={
                "broker_name": "Mock Sandbox Broker",
                "connection_mode": Broker.ConnectionMode.DEMO,
                "is_active": True,
                "is_public": True,
                "display_order": 10,
            },
        )
        self.mock_broker.is_active = True
        self.mock_broker.is_public = True
        self.mock_broker.save(update_fields=["is_active", "is_public"])

    def _start_connection(self, *, broker_code: str = "MOCK", **payload):
        body = {"broker_code": broker_code, **payload}
        return self.client.post(
            reverse("brokers:broker-connect"), body, format="json"
        )

    def _connect(self, *, broker_code: str = "MOCK", **payload):
        start = self._start_connection(broker_code=broker_code, **payload)
        self.assertEqual(start.status_code, status.HTTP_200_OK, start.data)
        state = start.data["data"]["state"]
        callback = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": state, "request_token": "mock_request_token"},
        )
        self.assertEqual(callback.status_code, status.HTTP_200_OK, callback.data)
        return callback.data["data"]

    def test_catalog_lists_active_brokers_and_adapter_readiness(self):
        response = self.client.get(reverse("brokers:broker-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        codes = [item["broker_code"] for item in response.data["data"]]
        self.assertIn("MOCK", codes)
        mock_row = next(
            item for item in response.data["data"] if item["broker_code"] == "MOCK"
        )
        self.assertTrue(mock_row["adapter_ready"])
        self.assertTrue(mock_row["is_available_for_connection"])

        response = self.client.get(
            reverse("brokers:broker-list"), {"include_inactive": "true"}
        )
        rows = {item["broker_code"]: item for item in response.data["data"]}
        self.assertIn("ZERODHA", rows)
        self.assertTrue(rows["ZERODHA"]["adapter_ready"])
        self.assertFalse(rows["ZERODHA"]["is_configured"])
        self.assertFalse(rows["ZERODHA"]["is_available_for_connection"])
        self.assertFalse(rows["ZERODHA"]["supports_orders"])
        self.assertIn("DHAN", rows)
        self.assertTrue(rows["DHAN"]["adapter_ready"])
        self.assertTrue(rows["DHAN"]["is_configured"])
        self.assertTrue(rows["DHAN"]["is_available_for_connection"])
        self.assertTrue(rows["DHAN"]["supports_orders"])
        for planned in ("UPSTOX", "ANGELONE", "SHOONYA"):
            self.assertIn(planned, rows)
            self.assertTrue(rows[planned]["adapter_ready"])
            self.assertFalse(rows[planned]["is_configured"])
            self.assertFalse(rows[planned]["supports_orders"])
            self.assertFalse(rows[planned]["is_available_for_connection"])

    def test_mock_legacy_catalog_uses_local_api_callback(self):
        self.mock_broker.connection_mode = Broker.ConnectionMode.OAUTH
        self.mock_broker.login_url = "https://legacy.invalid/sign-in"
        self.mock_broker.save(update_fields=["connection_mode", "login_url"])

        catalog = self.client.get(reverse("brokers:broker-list")).data["data"]
        provider = next(row for row in catalog if row["broker_code"] == "MOCK")
        self.assertEqual(provider["connection_mode"], Broker.ConnectionMode.DEMO)
        self.assertEqual(provider["connection_mode_label"], Broker.ConnectionMode.DEMO.label)
        self.assertTrue(provider["is_available_for_connection"])

        start = self._start_connection(account_alias="Local Sandbox")
        self.assertEqual(start.status_code, status.HTTP_200_OK, start.data)
        initiation = start.data["data"]
        self.assertEqual(initiation["connection_mode"], Broker.ConnectionMode.DEMO)
        authorize = urlsplit(initiation["authorization_url"])
        self.assertEqual((authorize.scheme, authorize.netloc, authorize.path), (
            "", "", reverse("brokers:broker-callback"),
        ))
        query = parse_qs(authorize.query)
        self.assertEqual(query["state"], [initiation["state"]])

        payload = {
            "broker_code": "MOCK",
            "state": initiation["state"],
            "request_token": query["request_token"][0],
        }
        with patch("requests.Session.request") as network:
            callback = self.client.get(reverse("brokers:broker-callback"), payload)
            self.assertEqual(callback.status_code, status.HTTP_200_OK, callback.data)
            network.assert_not_called()
        account = callback.data["data"]
        self.assertEqual(account["status"], UserBrokerAccount.Status.CONNECTED)
        self.assertEqual(account["account_alias"], "Local Sandbox")

        reconnect = self._start_connection(account_id=account["id"])
        self.assertEqual(reconnect.status_code, status.HTTP_200_OK, reconnect.data)
        payload["state"] = reconnect.data["data"]["state"]
        callback = self.client.get(reverse("brokers:broker-callback"), payload)
        self.assertEqual(callback.status_code, status.HTTP_200_OK, callback.data)
        self.assertEqual(callback.data["data"]["id"], account["id"])

    def test_connection_flow_sets_lifecycle_and_audit_events(self):
        account = self._connect(account_alias="My Sandbox")

        stored = UserBrokerAccount.objects.get(id=account["id"])
        self.assertEqual(stored.status, UserBrokerAccount.Status.CONNECTED)
        self.assertTrue(stored.is_connected)
        self.assertTrue(stored.is_usable)
        self.assertTrue(stored.is_primary)
        self.assertEqual(stored.account_alias, "My Sandbox")
        self.assertTrue(stored.access_token_encrypted)
        self.assertNotIn("mock-access-", stored.access_token_encrypted)
        self.assertTrue(stored.get_access_token().startswith("mock-access-"))
        self.assertTrue(stored.get_refresh_token().startswith("mock-refresh-"))
        self.assertNotIn("access_token_encrypted", account)

        self.assertEqual(
            BrokerAuthSession.objects.filter(
                user_broker_account=stored,
                authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
            ).count(),
            1,
        )
        event_types = set(
            BrokerConnectionEvent.objects.filter(
                user_broker_account=stored
            ).values_list("event_type", flat=True)
        )
        self.assertEqual(
            event_types,
            {
                BrokerConnectionEvent.EventType.CALLBACK_SUCCEEDED,
                BrokerConnectionEvent.EventType.ACCOUNT_CONNECTED,
            },
        )
        self.assertTrue(
            BrokerConnectionEvent.objects.filter(
                user=self.user,
                event_type=BrokerConnectionEvent.EventType.CONNECTION_INITIATED,
            ).exists()
        )

    def test_callback_rejects_invalid_and_reused_state(self):
        response = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": "not-a-real-state", "request_token": "token"},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "INVALID_BROKER_STATE")

        start = self._start_connection()
        state = start.data["data"]["state"]
        first = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": state, "request_token": "token"},
        )
        self.assertEqual(first.status_code, status.HTTP_200_OK)
        second = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": state, "request_token": "token"},
        )
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(second.data["error"]["code"], "INVALID_BROKER_STATE")

    def test_callback_rejects_state_owned_by_another_user(self):
        start = self._start_connection()
        state = start.data["data"]["state"]

        other = User.objects.create_user(
            email="other-broker-user@wiseinvestor.in",
            password="StrongPassword!123",
            is_verified=True,
            is_active=True,
        )
        assign_role(other, Role.RoleName.USER)
        self.client.force_authenticate(user=other)
        response = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": state, "request_token": "token"},
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["error"]["code"], "BROKER_STATE_MISMATCH")

    def test_plan_limit_enforced_and_reported(self):
        plan = SubscriptionPlan.objects.create(
            plan_name="Starter",
            plan_code="STARTER",
            price="499.00",
            max_broker_accounts=1,
            is_active=True,
        )
        now = timezone.now()
        UserSubscription.objects.create(
            user=self.user,
            subscription_plan=plan,
            start_date=now,
            end_date=now + timedelta(days=30),
            status=UserSubscription.Status.ACTIVE,
        )

        self._connect()
        blocked = self._start_connection(broker_client_id="SECOND-ACCOUNT")
        self.assertEqual(blocked.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            blocked.data["error"]["code"], "BROKER_ACCOUNT_LIMIT_REACHED"
        )

        limits = self.client.get(reverse("brokers:account-limits"))
        self.assertEqual(limits.status_code, status.HTTP_200_OK)
        self.assertEqual(limits.data["data"]["max_accounts"], 1)
        self.assertEqual(limits.data["data"]["used_accounts"], 1)
        self.assertFalse(limits.data["data"]["can_connect"])
        self.assertEqual(limits.data["data"]["plan_code"], "STARTER")

    def test_inactive_broker_cannot_initiate_connection(self):
        Broker.objects.filter(
            broker_code="MOCK", organization__isnull=True
        ).update(is_active=False)
        response = self._start_connection()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "BROKER_INACTIVE")

    def test_disconnect_clears_tokens_and_reassigns_primary(self):
        first = self._connect()
        first_account = UserBrokerAccount.objects.get(id=first["id"])

        second_account = UserBrokerAccount.objects.create(
            user=self.user,
            broker=self.mock_broker,
            broker_client_id="SECOND-ACCOUNT",
            account_alias="Second",
            status=UserBrokerAccount.Status.CONNECTED,
            is_connected=True,
            is_primary=False,
        )
        second_account.mark_connected(
            access_token="second-access-token",
            refresh_token="second-refresh-token",
            expires_at=timezone.now() + timedelta(hours=4),
            account_alias="Second",
        )
        second_account.save()

        response = self.client.delete(
            reverse("brokers:account-detail", args=[first_account.id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        first_account.refresh_from_db()
        second_account.refresh_from_db()
        self.assertEqual(first_account.status, UserBrokerAccount.Status.DISCONNECTED)
        self.assertFalse(first_account.is_connected)
        self.assertFalse(first_account.is_primary)
        self.assertFalse(first_account.sync_enabled)
        self.assertEqual(first_account.access_token_encrypted, "")
        self.assertEqual(first_account.refresh_token_encrypted, "")
        self.assertIsNotNone(first_account.disconnected_at)
        self.assertTrue(second_account.is_primary)
        self.assertTrue(
            BrokerConnectionEvent.objects.filter(
                user_broker_account=first_account,
                event_type=BrokerConnectionEvent.EventType.ACCOUNT_DISCONNECTED,
            ).exists()
        )

    def test_standalone_primary_changes_leave_tenant_accounts_alone(self):
        standalone = UserBrokerAccount.objects.create(
            user=self.user, broker=self.mock_broker, broker_client_id="STANDALONE",
            status=UserBrokerAccount.Status.CONNECTED, is_connected=True,
        )
        org = Organization.objects.create(name="Tenant", slug="primary-tenant", code="PRIMARY")
        tenant = UserBrokerAccount.objects.create(
            user=self.user, broker=self.mock_broker, broker_client_id="TENANT",
            organization=org, is_primary=True, status=UserBrokerAccount.Status.CONNECTED,
            is_connected=True,
        )
        url = reverse("brokers:account-detail", args=[standalone.pk])
        self.assertEqual(self.client.patch(url, {"is_primary": True}, format="json").status_code, 200)
        tenant.refresh_from_db()
        self.assertTrue(tenant.is_primary)

        tenant.is_primary = False
        tenant.save(update_fields=["is_primary"])
        self.assertEqual(self.client.delete(url).status_code, 200)
        tenant.refresh_from_db()
        self.assertFalse(tenant.is_primary)

    def test_alias_update_preserves_a_newer_broker_session_state(self):
        from apps.brokers import services

        account = UserBrokerAccount.objects.create(
            user=self.user, broker=self.mock_broker, broker_client_id="ALIAS",
            status=UserBrokerAccount.Status.CONNECTED, is_connected=True,
        )
        newer = UserBrokerAccount.objects.get(pk=account.pk)
        newer.mark_disconnected()
        newer.save()
        with patch.object(services, "get_account_for_user", return_value=account):
            services.update_broker_account_settings(
                user=self.user, account_id=account.pk, account_alias="Renamed",
            )
        account.refresh_from_db()
        self.assertEqual(account.account_alias, "Renamed")
        self.assertEqual(account.status, UserBrokerAccount.Status.DISCONNECTED)
        self.assertFalse(account.is_connected)

    def test_settings_update_and_validation(self):
        account = self._connect()
        url = reverse("brokers:account-detail", args=[account["id"]])

        response = self.client.patch(
            url,
            {"account_alias": "Renamed", "sync_enabled": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["data"]["account_alias"], "Renamed")
        self.assertFalse(response.data["data"]["sync_enabled"])

        invalid = self.client.patch(url, {"account_alias": "   "}, format="json")
        self.assertEqual(invalid.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(invalid.data["error"]["code"], "VALIDATION_ERROR")

        empty = self.client.patch(url, {}, format="json")
        self.assertEqual(empty.status_code, status.HTTP_400_BAD_REQUEST)

    def test_sync_updates_timestamps_and_audit(self):
        account = self._connect()
        url = reverse("brokers:account-sync", args=[account["id"]])

        response = self.client.post(url, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["data"]["holdings_count"], 2)
        self.assertEqual(response.data["data"]["broker_code"], "MOCK")

        stored = UserBrokerAccount.objects.get(id=account["id"])
        self.assertEqual(stored.last_sync_status, UserBrokerAccount.SyncStatus.OK)
        self.assertEqual(stored.last_sync_error, "")
        self.assertIsNotNone(stored.last_sync_at)
        self.assertTrue(
            BrokerConnectionEvent.objects.filter(
                user_broker_account=stored,
                event_type=BrokerConnectionEvent.EventType.ACCOUNT_SYNCED,
            ).exists()
        )

    def test_sync_failure_records_state(self):
        account = self._connect()
        with patch.object(
            MockBrokerAdapter,
            "get_funds",
            side_effect=RuntimeError("provider unavailable"),
        ):
            response = self.client.post(
                reverse("brokers:account-sync", args=[account["id"]]),
                format="json",
            )
        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(response.data["error"]["code"], "BROKER_SYNC_FAILED")

        stored = UserBrokerAccount.objects.get(id=account["id"])
        self.assertEqual(stored.last_sync_status, UserBrokerAccount.SyncStatus.FAILED)
        self.assertIn("RuntimeError", stored.last_sync_error)
        self.assertTrue(
            BrokerConnectionEvent.objects.filter(
                user_broker_account=stored,
                event_type=BrokerConnectionEvent.EventType.SYNC_FAILED,
            ).exists()
        )

    def test_old_sync_results_do_not_change_a_reconnected_account(self):
        from integrations.brokers.exceptions import BrokerSessionExpiredError

        account_id = self._connect()["id"]
        routes = (
            (reverse("brokers:account-sync", args=[account_id]), {}),
            (reverse("portfolio:portfolio-sync"), {"user_broker_account_id": account_id}),
        )
        fetch_funds = MockBrokerAdapter.get_funds

        def reconnect_during_fetch(adapter):
            current = UserBrokerAccount.objects.get(pk=account_id)
            current.mark_connected(
                access_token="replacement-fixture", refresh_token=None, expires_at=None,
            )
            current.metadata = {"fixture": "new session"}
            current.save()
            if error:
                raise error("Fixture provider response")
            return fetch_funds(adapter)

        for url, payload in routes:
            for error in (None, BrokerSessionExpiredError, RuntimeError):
                with self.subTest(url=url, provider_error=error), patch.object(
                    MockBrokerAdapter, "get_funds", autospec=True,
                    side_effect=reconnect_during_fetch,
                ):
                    response = self.client.post(url, payload, format="json")
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.data["error"]["code"], "BROKER_SESSION_CHANGED")
                    current = UserBrokerAccount.objects.get(pk=account_id)
                    self.assertTrue(current.is_usable)
                    self.assertEqual(current.metadata, {"fixture": "new session"})
                    self.assertTrue(BrokerAuthSession.objects.filter(
                        user_broker_account=current,
                        authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
                    ).exists())

    def test_expired_session_requires_reconnect(self):
        account = self._connect()
        stored = UserBrokerAccount.objects.get(id=account["id"])
        stored.token_expiry = timezone.now() - timedelta(minutes=1)
        stored.save(update_fields=["token_expiry"])

        listing = self.client.get(reverse("brokers:account-list"))
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        row = listing.data["data"][0]
        self.assertEqual(row["status"], UserBrokerAccount.Status.RECONNECT_REQUIRED)
        self.assertFalse(row["is_usable"])
        self.assertTrue(row["is_token_expired"])

        sync = self.client.post(
            reverse("brokers:account-sync", args=[account["id"]]), format="json"
        )
        self.assertEqual(sync.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(sync.data["error"]["code"], "BROKER_RECONNECT_REQUIRED")

    def test_accounts_are_isolated_between_users(self):
        account = self._connect()
        other = User.objects.create_user(
            email="second-user@wiseinvestor.in",
            password="StrongPassword!123",
            is_verified=True,
            is_active=True,
        )
        assign_role(other, Role.RoleName.USER)
        self.client.force_authenticate(user=other)

        detail = self.client.get(
            reverse("brokers:account-detail", args=[account["id"]])
        )
        self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)
        events = self.client.get(
            reverse("brokers:account-events", args=[account["id"]])
        )
        self.assertEqual(events.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(reverse("brokers:account-list")).data["data"], [])

    def test_tenant_catalog_override_and_account_scoping(self):
        tenant = Organization.objects.create(
            name="Tenant Advisory",
            slug="tenant-advisory",
            code="TENANT",
        )
        assign_role(self.user, Role.RoleName.ORG_MEMBER)
        membership_role = Role.objects.get(role_name=Role.RoleName.ORG_MEMBER)
        OrganizationMembership.objects.create(
            organization=tenant,
            user=self.user,
            role=membership_role,
            is_active=True,
            is_default=True,
        )
        override = Broker.objects.create(
            organization=tenant,
            broker_code="MOCK",
            broker_name="Tenant Mock Broker",
            connection_mode=Broker.ConnectionMode.DEMO,
            is_active=True,
            is_public=True,
            display_order=5,
        )

        response = self.client.get(
            reverse("brokers:broker-list"),
            HTTP_X_ORGANIZATION_ID=str(tenant.id),
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        mock_rows = [
            item for item in response.data["data"] if item["broker_code"] == "MOCK"
        ]
        self.assertEqual(len(mock_rows), 1)
        self.assertEqual(mock_rows[0]["broker_name"], "Tenant Mock Broker")
        self.assertEqual(mock_rows[0]["organization_id"], tenant.id)

        other_tenant = Organization.objects.create(
            name="Other Advisory",
            slug="other-advisory",
            code="OTHER",
        )
        foreign_account = UserBrokerAccount.objects.create(
            user=self.user,
            organization=other_tenant,
            broker=self.mock_broker,
            broker_client_id="FOREIGN-ACCOUNT",
            status=UserBrokerAccount.Status.CONNECTED,
            is_connected=True,
        )
        listing = self.client.get(
            reverse("brokers:account-list"),
            HTTP_X_ORGANIZATION_ID=str(tenant.id),
        )
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertNotIn(
            foreign_account.id,
            [item["id"] for item in listing.data["data"]],
        )
        self.assertTrue(override.is_available_for_connection)

    def test_catalog_exposes_safe_setup_schema_including_sensitive_descriptors(self):
        self.mock_broker.configuration = {
            "api_secret": "do-not-leak-server-secret",
            "setup_fields": [
                {
                    "key": "account_alias",
                    "label": "Desk Label",
                    "field_type": "text",
                    "required": False,
                    "default_value": "Main Desk",
                },
                {
                    "key": "api_key",
                    "label": "Broker API Key",
                    "field_type": "text",
                    "required": True,
                    "default_value": "leaked-api-key",
                },
                {
                    "key": "api_secret",
                    "label": "API Secret",
                    "field_type": "password",
                    "required": True,
                    "default_value": "leaked-secret",
                },
                {
                    "key": "totp_pin",
                    "label": "TOTP / PIN",
                    "field_type": "text",
                    "required": False,
                    "default_value": "123456",
                },
            ],
        }
        self.mock_broker.save(update_fields=["configuration"])

        response = self.client.get(reverse("brokers:broker-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        mock_row = next(
            item for item in response.data["data"] if item["broker_code"] == "MOCK"
        )
        self.assertNotIn("configuration", mock_row)
        fields_by_key = {f["key"]: f for f in mock_row["setup_fields"]}
        self.assertEqual(
            list(fields_by_key.keys()),
            ["account_alias", "api_key", "api_secret", "totp_pin"],
        )
        self.assertFalse(fields_by_key["account_alias"]["is_sensitive"])
        self.assertEqual(fields_by_key["account_alias"]["default_value"], "Main Desk")

        for sensitive_key in ("api_key", "api_secret", "totp_pin"):
            self.assertTrue(fields_by_key[sensitive_key]["is_sensitive"])
            self.assertEqual(fields_by_key[sensitive_key]["default_value"], "")

        serialized_text = str(mock_row)
        self.assertNotIn("do-not-leak-server-secret", serialized_text)
        self.assertNotIn("leaked-api-key", serialized_text)
        self.assertNotIn("leaked-secret", serialized_text)
        self.assertNotIn("123456", serialized_text)

    def test_callback_organization_validation_and_global_catalog_preservation(self):
        org_a = Organization.objects.create(
            name="Org Alpha",
            slug="org-alpha",
            code="ALPHA",
        )
        org_b = Organization.objects.create(
            name="Org Beta",
            slug="org-beta",
            code="BETA",
        )
        assign_role(self.user, Role.RoleName.ORG_MEMBER)
        member_role = Role.objects.get(role_name=Role.RoleName.ORG_MEMBER)
        OrganizationMembership.objects.create(
            organization=org_a,
            user=self.user,
            role=member_role,
            is_active=True,
            is_default=True,
        )
        OrganizationMembership.objects.create(
            organization=org_b,
            user=self.user,
            role=member_role,
            is_active=True,
            is_default=False,
        )

        # 1. Mismatched org on global catalog callback is rejected before creating account.
        start_a = self.client.post(
            reverse("brokers:broker-connect"),
            {"broker_code": "MOCK", "account_alias": "Alpha Desk", "broker_client_id": "ALPHA-1"},
            format="json",
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(start_a.status_code, status.HTTP_200_OK)
        state_a = start_a.data["data"]["state"]

        mismatch_cb = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": state_a, "request_token": "tok"},
            HTTP_X_ORGANIZATION_ID=str(org_b.id),
        )
        self.assertEqual(mismatch_cb.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            mismatch_cb.data["error"]["code"],
            "BROKER_ORGANIZATION_MISMATCH",
        )
        self.assertFalse(
            UserBrokerAccount.objects.filter(
                user=self.user, broker_client_id="ALPHA-1"
            ).exists()
        )

        # 2. Matching org completes callback cleanly and binds account to Org A.
        match_cb = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": state_a, "request_token": "tok"},
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(match_cb.status_code, status.HTTP_200_OK)
        account_id = match_cb.data["data"]["id"]
        self.assertEqual(match_cb.data["data"]["organization_id"], org_a.id)

        # 3. Reconnect initiated in Org A rejects mismatched Org B callback without altering account.
        reconnect_start = self.client.post(
            reverse("brokers:account-reconnect", args=[account_id]),
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(reconnect_start.status_code, status.HTTP_200_OK)
        reconnect_state = reconnect_start.data["data"]["state"]

        mismatch_reconnect_cb = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": reconnect_state, "request_token": "reauth-tok"},
            HTTP_X_ORGANIZATION_ID=str(org_b.id),
        )
        self.assertEqual(mismatch_reconnect_cb.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            mismatch_reconnect_cb.data["error"]["code"],
            "BROKER_ORGANIZATION_MISMATCH",
        )

        match_reconnect_cb = self.client.get(
            reverse("brokers:broker-callback"),
            {"state": reconnect_state, "request_token": "reauth-tok"},
            HTTP_X_ORGANIZATION_ID=str(org_a.id),
        )
        self.assertEqual(match_reconnect_cb.status_code, status.HTTP_200_OK)
        self.assertEqual(match_reconnect_cb.data["data"]["id"], account_id)

        # 4. Global catalog flow for user without explicit org still succeeds when state has no org.
        solo_user = User.objects.create_user(
            email="global-user@wiseinvestor.in",
            password="StrongPassword!123",
            is_verified=True,
            is_active=True,
        )
        assign_role(solo_user, Role.RoleName.USER)
        self.client.force_authenticate(user=solo_user)
        global_created = self._connect(account_alias="Global Account", broker_client_id="GLOB-1")
        self.assertIsNone(global_created["organization_id"])

    def test_single_org_user_without_header_and_global_broker_preserve_org_context(self):
        tenant = Organization.objects.create(
            name="Solo Advisory",
            slug="solo-advisory",
            code="SOLO",
        )
        assign_role(self.user, Role.RoleName.ORG_MEMBER)
        membership_role = Role.objects.get(role_name=Role.RoleName.ORG_MEMBER)
        OrganizationMembership.objects.create(
            organization=tenant,
            user=self.user,
            role=membership_role,
            is_active=True,
            is_default=True,
        )

        created = self._connect(account_alias="Auto Org", broker_client_id="SOLO-1")
        stored = UserBrokerAccount.objects.get(id=created["id"])
        self.assertEqual(stored.organization_id, tenant.id)
        self.assertEqual(created["organization_id"], tenant.id)

    def test_reconnect_endpoint_reuses_account_and_enforces_limit_after_disconnect(self):
        plan = SubscriptionPlan.objects.create(
            plan_name="Starter",
            plan_code="STARTER",
            price="499.00",
            max_broker_accounts=1,
            is_active=True,
        )
        now = timezone.now()
        UserSubscription.objects.create(
            user=self.user,
            subscription_plan=plan,
            start_date=now,
            end_date=now + timedelta(days=30),
            status=UserSubscription.Status.ACTIVE,
        )
        first = self._connect(account_alias="Account One", broker_client_id="LIM-1")
        account_id = first["id"]

        # Reconnecting an already-active/expired account via reconnect endpoint succeeds at quota=1.
        account_obj = UserBrokerAccount.objects.get(id=account_id)
        account_obj.token_expiry = timezone.now() - timedelta(minutes=5)
        account_obj.save(update_fields=["token_expiry"])

        reconnect_start = self.client.post(
            reverse("brokers:account-reconnect", args=[account_id])
        )
        self.assertEqual(reconnect_start.status_code, status.HTTP_200_OK)
        reconnect_cb = self.client.get(
            reverse("brokers:broker-callback"),
            {
                "state": reconnect_start.data["data"]["state"],
                "request_token": "reauth-token",
            },
        )
        self.assertEqual(reconnect_cb.status_code, status.HTTP_200_OK)
        self.assertEqual(reconnect_cb.data["data"]["id"], account_id)
        self.assertEqual(
            reconnect_cb.data["data"]["status"],
            UserBrokerAccount.Status.CONNECTED,
        )

        # Disconnecting frees the slot cleanly; filling the slot with LIM-2 blocks reconnecting DISCONNECTED LIM-1.
        disc = self.client.delete(reverse("brokers:account-detail", args=[account_id]))
        self.assertEqual(disc.status_code, status.HTTP_200_OK)
        second = self._connect(account_alias="Account Two", broker_client_id="LIM-2")
        self.assertEqual(second["broker_client_id"], "LIM-2")

        blocked_reconnect = self.client.post(
            reverse("brokers:account-reconnect", args=[account_id])
        )
        self.assertEqual(blocked_reconnect.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            blocked_reconnect.data["error"]["code"],
            "BROKER_ACCOUNT_LIMIT_REACHED",
        )

    def test_portfolio_sync_respects_sync_enabled_and_expired_status(self):
        acct_enabled = self._connect(account_alias="Sync On", broker_client_id="SYNC-ON")
        acct_disabled = self._connect(account_alias="Sync Off", broker_client_id="SYNC-OFF")
        acct_expired = self._connect(account_alias="Expired", broker_client_id="SYNC-EXP")

        patch_res = self.client.patch(
            reverse("brokers:account-detail", args=[acct_disabled["id"]]),
            {"sync_enabled": False},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)

        expired_obj = UserBrokerAccount.objects.get(id=acct_expired["id"])
        expired_obj.token_expiry = timezone.now() - timedelta(minutes=1)
        expired_obj.save(update_fields=["token_expiry"])

        sync_res = self.client.post(reverse("portfolio:portfolio-sync"))
        self.assertEqual(sync_res.status_code, status.HTTP_200_OK)
        synced_ids = [item["account_id"] for item in sync_res.data["data"]["synced_accounts"]]
        skipped_ids = sync_res.data["data"]["skipped_account_ids"]
        self.assertEqual(synced_ids, [acct_enabled["id"]])
        self.assertCountEqual(skipped_ids, [acct_disabled["id"], acct_expired["id"]])

        refreshed_enabled = UserBrokerAccount.objects.get(id=acct_enabled["id"])
        refreshed_expired = UserBrokerAccount.objects.get(id=acct_expired["id"])
        self.assertEqual(refreshed_enabled.last_sync_status, UserBrokerAccount.SyncStatus.OK)
        self.assertEqual(
            refreshed_expired.status,
            UserBrokerAccount.Status.RECONNECT_REQUIRED,
        )
