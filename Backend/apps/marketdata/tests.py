"""Regression tests for user-owned watchlist instrument removal."""
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.instruments.models import Exchange, Instrument
from apps.marketdata.models import UserWatchlist, WatchlistInstrument


class WatchlistInstrumentRemovalTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="watchlist@example.com",
            password="test-password",
            first_name="Watchlist",
            is_verified=True,
        )
        self.other_user = User.objects.create_user(
            email="other-watchlist@example.com",
            password="test-password",
            first_name="Other",
            is_verified=True,
        )
        self.exchange, _ = Exchange.objects.get_or_create(
            exchange_code=Exchange.ExchangeCode.NSE,
            defaults={"exchange_name": "National Stock Exchange"},
        )
        self.instrument, _ = Instrument.objects.get_or_create(
            exchange=self.exchange,
            trading_symbol="INFY",
            defaults={
                "underlying_symbol": "INFY",
                "company_name": "Infosys",
            },
        )
        self.other_instrument, _ = Instrument.objects.get_or_create(
            exchange=self.exchange,
            trading_symbol="TCS",
            defaults={
                "underlying_symbol": "TCS",
                "company_name": "Tata Consultancy Services",
            },
        )
        self.watchlist = UserWatchlist.objects.create(
            user=self.user,
            name="My Watchlist",
        )
        self.selected_item = WatchlistInstrument.objects.create(
            watchlist=self.watchlist,
            instrument=self.instrument,
        )
        self.other_item = WatchlistInstrument.objects.create(
            watchlist=self.watchlist,
            instrument=self.other_instrument,
        )
        self.url = reverse(
            "marketdata:watchlist-remove-instrument",
            args=[self.watchlist.id, self.instrument.id],
        )

    def test_watchlist_methods_are_specific_to_collection_or_item(self):
        self.client.force_authenticate(self.user)
        url = reverse("marketdata:watchlist-add-instrument", args=[self.watchlist.id])
        with self.subTest("collection"):
            self.assertEqual(self.client.delete(url).status_code, 405)
        with self.subTest("item"):
            self.assertEqual(self.client.post(self.url, {}).status_code, 405)
        self.assertTrue(WatchlistInstrument.objects.filter(pk=self.selected_item.pk).exists())
        self.assertEqual(self.client.delete(self.url).status_code, 200)
        self.assertEqual(self.client.post(url, {"instrument": self.instrument.id}).status_code, 201)

    def test_invalid_or_foreign_addition_cannot_mutate_watchlist(self):
        self.client.force_authenticate(self.user)
        url = reverse("marketdata:watchlist-add-instrument", args=[self.watchlist.id])
        for payload in ({}, {"instrument": "invalid"}, {"instrument": -1}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post(url, payload).status_code, 400)
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.post(url, {"instrument": self.instrument.pk}).status_code, 404)
        self.assertEqual(self.watchlist.items.count(), 2)

    def test_watchlist_instruments_follow_active_workspace(self):
        from apps.accounts.models import Role
        from apps.organizations.models import Organization, OrganizationMembership

        self.client.force_authenticate(self.user)
        url = reverse("marketdata:watchlist-add-instrument", args=[self.watchlist.id])
        role, _ = Role.objects.get_or_create(role_name=Role.RoleName.ORG_MEMBER)
        orgs = []
        for code in ("WLA", "WLB"):
            org = Organization.objects.create(code=code, name=code, slug=code.lower())
            OrganizationMembership.objects.create(user=self.user, organization=org, role=role)
            orgs.append(org)
        instrument = Instrument.objects.create(
            organization=orgs[0], exchange=self.exchange, trading_symbol="WLA", underlying_symbol="WLA",
        )
        payload = {"instrument": instrument.pk}
        self.assertEqual(self.client.post(url, payload, HTTP_X_ORGANIZATION_ID=orgs[0].pk).status_code, 201)
        item_url = reverse("marketdata:watchlist-remove-instrument", args=[self.watchlist.pk, instrument.pk])
        other = {"HTTP_X_ORGANIZATION_ID": orgs[1].pk}
        with self.subTest("ambiguous organization"):
            self.assertEqual(self.client.post(url, payload).status_code, 400)
        with self.subTest("cross-organization addition"):
            self.assertEqual(self.client.post(url, payload, **other).status_code, 400)
        with self.subTest("cross-organization listing"):
            result = self.client.get(reverse("marketdata:watchlist-list"), **other)
            self.assertEqual(result.status_code, 200)
            self.assertCountEqual(
                [item["instrument"] for item in result.data["data"][0]["items"]],
                [self.instrument.pk, self.other_instrument.pk],
            )
        with self.subTest("cross-organization removal"):
            self.assertEqual(self.client.delete(item_url, **other).status_code, 404)
        self.assertEqual(self.client.delete(item_url, HTTP_X_ORGANIZATION_ID=orgs[0].pk).status_code, 200)

    def test_removes_only_selected_watchlist_association(self):
        self.client.force_authenticate(self.user)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["data"], {"removed": True})
        self.assertFalse(
            WatchlistInstrument.objects.filter(id=self.selected_item.id).exists()
        )
        self.assertTrue(
            WatchlistInstrument.objects.filter(id=self.other_item.id).exists()
        )
        self.assertTrue(Instrument.objects.filter(id=self.instrument.id).exists())

    def test_cannot_remove_another_users_watchlist_instrument(self):
        foreign_watchlist = UserWatchlist.objects.create(
            user=self.other_user,
            name="Other Watchlist",
        )
        foreign_item = WatchlistInstrument.objects.create(
            watchlist=foreign_watchlist,
            instrument=self.instrument,
        )
        self.client.force_authenticate(self.user)

        response = self.client.delete(
            reverse(
                "marketdata:watchlist-remove-instrument",
                args=[foreign_watchlist.id, self.instrument.id],
            )
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(
            WatchlistInstrument.objects.filter(id=foreign_item.id).exists()
        )

    def test_cannot_remove_item_through_another_users_instrument_id(self):
        self.client.force_authenticate(self.other_user)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(
            WatchlistInstrument.objects.filter(id=self.selected_item.id).exists()
        )

    def test_requires_authenticated_verified_user(self):
        self.client.force_authenticate(user=None)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(
            WatchlistInstrument.objects.filter(id=self.selected_item.id).exists()
        )


class UserMarketQuoteTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="quotes@example.com", password="test-password", is_verified=True
        )
        self.client.force_authenticate(self.user)
        exchange, _ = Exchange.objects.get_or_create(
            exchange_code="NSE", defaults={"exchange_name": "NSE"}
        )
        self.instrument = Instrument.objects.create(
            exchange=exchange, trading_symbol="GMRAIRPORT", underlying_symbol="GMRAIRPORT"
        )
        self.url = reverse("marketdata:quotes")

    def test_investor_without_broker_never_uses_importer_or_company_login(self):
        from unittest.mock import patch

        with patch("apps.marketdata.views.get_local_kite_quotes") as local:
            response = self.client.get(self.url, {"instruments": self.instrument.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"], [])
        local.assert_not_called()

    def test_superadmin_uses_exact_local_quote_and_excludes_foreign_instruments(self):
        self.client.force_authenticate(User.objects.create_superuser(
            email="admin-quotes@example.test", password=None))
        from unittest.mock import patch

        from apps.organizations.models import Organization

        other_org = Organization.objects.create(
            name="Other Org", code="OTHERQUOTES", slug="other-quotes"
        )
        other = Instrument.objects.create(
            organization=other_org, exchange=self.instrument.exchange,
            trading_symbol="FOREIGN", underlying_symbol="FOREIGN",
        )
        with patch(
            "apps.marketdata.views.get_local_kite_quotes", create=True,
            return_value={self.instrument.pk: {
                "last_price": "93.90", "timestamp": "2026-12-18T15:59:08+05:30",
                "provider": "Kite Connect (local)", "stale": True,
                "close_price": "93.30",
            }},
        ) as fetch:
            response = self.client.get(self.url, {"instruments": f"{self.instrument.pk},{other.pk}"})
        self.assertEqual(response.status_code, 200)
        [quote] = response.data["data"]
        self.assertEqual(quote["last_price"], "93.90")
        self.assertEqual(quote["quote_timestamp"], "2026-12-18T15:59:08+05:30")
        self.assertEqual(quote["close_price"], "93.30")
        self.assertTrue(quote["stale"])
        self.assertEqual(list(fetch.call_args.args[1]), [self.instrument])
        self.assertIn("no-store", response["Cache-Control"])

    def test_missing_quote_does_not_fall_back_to_mock_price(self):
        response = self.client.get(self.url, {"instruments": self.instrument.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"], [])
