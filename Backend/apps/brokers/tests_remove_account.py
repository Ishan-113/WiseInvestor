"""API regression tests for removing a disconnected broker link."""
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.services import assign_role
from apps.brokers.models import Broker, BrokerConnectionEvent, UserBrokerAccount
from apps.organizations.models import Organization, OrganizationMembership


class RemoveBrokerAccountTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="broker-removal@example.com", is_verified=True, is_active=True
        )
        assign_role(self.user, Role.RoleName.USER)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        broker, _ = Broker.objects.get_or_create(
            broker_code="MOCK", organization=None,
            defaults={"broker_name": "Mock Sandbox", "connection_mode": Broker.ConnectionMode.DEMO},
        )
        self.account = UserBrokerAccount.objects.create(
            user=self.user, broker=broker, broker_client_id="REMOVE-1",
            api_key_encrypted="fake-key", api_secret_encrypted="fake-secret",
            credential_version=5,
        )
        self.account.mark_disconnected()
        self.account.save()
        self.url = reverse("brokers:account-detail", args=[self.account.pk])
        self.list_url = reverse("brokers:account-list")

    def listed_ids(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200, response.data)
        return [row["id"] for row in response.data["data"]]

    def test_remove_hides_disconnected_link_but_preserves_account_and_audit(self):
        old_event = BrokerConnectionEvent.objects.create(
            user=self.user, user_broker_account=self.account,
            event_type=BrokerConnectionEvent.EventType.ACCOUNT_DISCONNECTED,
        )
        self.assertIn(self.account.pk, self.listed_ids())
        with patch("apps.brokers.services.BrokerAdapterFactory.get_adapter_for_account") as adapter:
            response = self.client.delete(f"{self.url}?remove=1")
        self.assertEqual(response.status_code, 200, response.data)
        adapter.assert_not_called()
        self.account.refresh_from_db()
        self.assertEqual(self.account.status, UserBrokerAccount.Status.DISCONNECTED)
        self.assertFalse(self.account.api_key_encrypted)
        self.assertFalse(self.account.api_secret_encrypted)
        self.assertEqual(self.account.credential_version, 6)
        self.assertNotIn(self.account.pk, self.listed_ids())
        event_url = reverse("brokers:account-events", args=[self.account.pk])
        self.assertEqual(self.client.get(event_url).status_code, 200)
        self.assertTrue(self.account.events.filter(pk=old_event.pk).exists())

    def test_regular_disconnect_keeps_link_visible_and_relink_restores_visibility(self):
        self.assertEqual(self.client.delete(self.url).status_code, 200)
        self.assertIn(self.account.pk, self.listed_ids())
        self.assertEqual(self.client.delete(f"{self.url}?remove=1").status_code, 200)
        self.assertNotIn(self.account.pk, self.listed_ids())

        self.account.refresh_from_db()
        self.account.mark_connected(
            access_token="mock-access-token", refresh_token=None, expires_at=None
        )
        self.account.save()
        self.assertIn(self.account.pk, self.listed_ids())
        with patch("apps.brokers.services.BrokerAdapterFactory.get_adapter_for_account"):
            self.assertEqual(self.client.delete(self.url).status_code, 200)
        self.assertIn(self.account.pk, self.listed_ids())

    def test_rejects_connected_account_without_disconnecting_it(self):
        self.account.status = UserBrokerAccount.Status.CONNECTED
        self.account.is_connected = True
        self.account.save()
        response = self.client.delete(f"{self.url}?remove=1")
        self.assertEqual(response.status_code, 400, response.data)
        self.account.refresh_from_db()
        self.assertTrue(self.account.is_connected)

    def test_rejects_non_owner(self):
        other = User.objects.create_user(
            email="other-removal@example.com", is_verified=True, is_active=True
        )
        assign_role(other, Role.RoleName.USER)
        self.client.force_authenticate(user=other)
        self.assertEqual(self.client.delete(f"{self.url}?remove=1").status_code, 404)

    def test_rejects_account_in_another_organization(self):
        role = Role.objects.get(role_name=Role.RoleName.ORG_MEMBER)
        assign_role(self.user, Role.RoleName.ORG_MEMBER)
        for slug in ("remove-org-a", "remove-org-b"):
            org = Organization.objects.create(name=slug, slug=slug, code=slug.upper())
            OrganizationMembership.objects.create(
                user=self.user, organization=org, role=role, is_active=True
            )
            if slug.endswith("-a"):
                self.account.organization = org
                self.account.save()
        self.assertEqual(
            self.client.delete(f"{self.url}?remove=1", HTTP_X_ORGANIZATION_ID=str(org.pk)).status_code,
            404,
        )
