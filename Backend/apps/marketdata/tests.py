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
