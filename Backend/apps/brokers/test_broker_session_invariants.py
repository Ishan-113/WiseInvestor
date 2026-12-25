"""Bounded deterministic broker session/persistence state-machine regressions.

Every case uses synthetic account data and a mocked adapter. The expected
contract is explicit: same-generation responses can change the current state;
responses from replaced, disconnected, rotated or expired generations cannot.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import product
from unittest.mock import MagicMock, patch

from django.test import TestCase

from apps.accounts.models import User
from apps.analytics.services import sync_broker_account_portfolio
from apps.brokers.models import Broker, BrokerAuthSession, UserBrokerAccount
from apps.brokers.services import (
    disconnect_broker_account,
    mark_account_session_expired,
    mark_account_sync_failed,
)
from apps.instruments.models import Exchange, Instrument
from apps.portfolio.models import Holding
from common.exceptions import ValidationError
from integrations.brokers.base import FundsData


class BrokerSessionInvariantTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="generation-matrix@example.test", is_active=True, is_verified=True)
        self.broker = Broker.objects.get(broker_code="MOCK", organization__isnull=True)
        exchange, _ = Exchange.objects.get_or_create(exchange_code="NSE", defaults={"exchange_name": "NSE"})
        self.stock, _ = Instrument.objects.get_or_create(exchange=exchange, trading_symbol="GENERATION-FIXTURE")

    def _record_session(self, account):
        BrokerAuthSession.objects.create(
            user_broker_account=account, session_date=datetime.now(timezone.utc).date(),
            authentication_status=BrokerAuthSession.AuthStatus.AUTHENTICATED,
            expires_at=account.token_expiry,
        )

    def _connected_account(self, index):
        account = UserBrokerAccount(user=self.user, broker=self.broker, broker_client_id=f"GEN-{index}")
        account.mark_connected(access_token="initial-test-token", refresh_token=None,
                               expires_at=datetime.now(timezone.utc) + timedelta(hours=1))
        account.mark_sync_success()
        account.metadata = {"original_marker": True}
        account.save()
        self._record_session(account)
        Holding.objects.create(user=self.user, user_broker_account=account, instrument=self.stock,
                               quantity=2, last_synced_at=datetime.now(timezone.utc))
        return account

    def _transition(self, name, account):
        if name == "unchanged":
            return
        if name == "metadata_update":
            account.metadata = {"metadata_marker": True}
            account.save(update_fields=["metadata"])
        elif name in ("reauth_new_token", "reauth_same_token"):
            token = "new-test-token" if name == "reauth_new_token" else "initial-test-token"
            account.mark_connected(access_token=token, refresh_token=None,
                                   expires_at=datetime.now(timezone.utc) + timedelta(hours=2))
            account.mark_sync_success()
            account.metadata = {"new_generation": True}
            account.save()
            self._record_session(account)
        elif name == "disconnect":
            disconnect_broker_account(user=self.user, account_id=account.pk)
        elif name == "rotate_credentials":
            account.set_encrypted_credentials(api_key="fixture-key", api_secret="fixture-secret")
            account.save()
        elif name == "expire_current":
            self.assertTrue(mark_account_session_expired(account))
        else:
            raise AssertionError(name)

    def _state(self, account_id):
        account = UserBrokerAccount.objects.get(pk=account_id)
        return {
            "status": account.status,
            "is_connected": account.is_connected,
            "token": account.access_token_encrypted,
            "credential_version": account.credential_version,
            "sync_status": account.last_sync_status,
            "sync_error": account.last_sync_error,
            "metadata": account.metadata,
            "auth_statuses": list(BrokerAuthSession.objects.filter(user_broker_account=account)
                                  .order_by("pk").values_list("authentication_status", flat=True)),
            "holding_quantities": list(Holding.objects.filter(user_broker_account=account)
                                       .order_by("pk").values_list("quantity", flat=True)),
        }

    def test_session_transition_response_matrix(self):
        allowed = {
            "unchanged": True,
            "metadata_update": True,
            "reauth_new_token": False,
            "reauth_same_token": False,
            "disconnect": False,
            "rotate_credentials": False,
            "expire_current": False,
        }
        actions = ("expiry_response", "generic_failure", "complete_snapshot")
        # 7 transitions × 3 independent responses. No broker HTTP or live DB.
        with patch("integrations.brokers.factory.BrokerAdapterFactory.get_adapter_for_account", return_value=MagicMock()):
            for index, (transition, action) in enumerate(product(allowed, actions)):
                with self.subTest(transition=transition, response=action):
                    account = self._connected_account(index)
                    observed = UserBrokerAccount.objects.get(pk=account.pk)
                    self._transition(transition, account)
                    before = self._state(account.pk)
                    expected = allowed[transition]

                    if action == "expiry_response":
                        self.assertEqual(mark_account_session_expired(observed), expected)
                    elif action == "generic_failure":
                        self.assertEqual(mark_account_sync_failed(observed, reason="Fixture timeout"), expected)
                    else:
                        data = {"funds": FundsData(Decimal(0), Decimal(0), Decimal(0)),
                                "holdings_data": [], "positions_breakdown": {"net": [], "day": []}}
                        if expected:
                            result = sync_broker_account_portfolio(observed, **data)
                            self.assertEqual(result["holdings_synced"], 0)
                        else:
                            with self.assertRaises(ValidationError) as ctx:
                                sync_broker_account_portfolio(observed, **data)
                            self.assertEqual(ctx.exception.code, "BROKER_SYNC_SESSION_CHANGED")

                    after = self._state(account.pk)
                    if not expected:
                        self.assertEqual(after, before)
                        continue
                    self.assertEqual(after["token"], before["token"])
                    self.assertEqual(after["credential_version"], before["credential_version"])
                    if transition == "metadata_update":
                        self.assertTrue(after["metadata"]["metadata_marker"])
                    if action == "expiry_response":
                        self.assertEqual(after["status"], UserBrokerAccount.Status.RECONNECT_REQUIRED)
                        self.assertEqual(after["auth_statuses"], [BrokerAuthSession.AuthStatus.EXPIRED])
                    elif action == "generic_failure":
                        self.assertEqual(after["status"], UserBrokerAccount.Status.CONNECTED)
                        self.assertEqual(after["sync_status"], UserBrokerAccount.SyncStatus.FAILED)
                    else:
                        self.assertEqual(after["status"], UserBrokerAccount.Status.CONNECTED)
                        self.assertEqual(after["sync_status"], UserBrokerAccount.SyncStatus.OK)
                        self.assertEqual(after["holding_quantities"], [])
