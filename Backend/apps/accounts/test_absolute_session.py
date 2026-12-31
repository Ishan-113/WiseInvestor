from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.services import issue_tokens_for_user


class AbsoluteInvestorSessionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            email="session-limit@example.test", password="FixturePassword123!",
            is_verified=True, is_active=True,
        )
        self.client = APIClient()

    def test_refresh_preserves_absolute_deadline_and_caps_access_expiry(self):
        pair = issue_tokens_for_user(self.user)
        original = RefreshToken(pair["refresh"])
        deadline = original["session_expires_at"]
        self.assertEqual(deadline - original["iat"], 24 * 60 * 60)
        self.assertLessEqual(original["exp"], deadline)
        almost_expired = timezone.now() + timedelta(hours=23, minutes=59)
        with patch("rest_framework_simplejwt.tokens.aware_utcnow", return_value=almost_expired):
            response = self.client.post(reverse("accounts:token-refresh"),
                                        {"refresh": pair["refresh"]}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        rotated = response.data["data"]
        refresh = RefreshToken(rotated["refresh"], verify=False)
        access = AccessToken(rotated["access"], verify=False)
        self.assertEqual(refresh["session_expires_at"], deadline)
        self.assertEqual(access["session_expires_at"], deadline)
        self.assertLessEqual(refresh["exp"], deadline)
        self.assertLessEqual(access["exp"], deadline)

    def test_expired_signed_absolute_session_cannot_access_or_refresh(self):
        pair = issue_tokens_for_user(self.user)
        past = int((timezone.now() - timedelta(seconds=1)).timestamp())
        refresh = RefreshToken(pair["refresh"])
        refresh["session_expires_at"] = past
        access = refresh.access_token
        response = self.client.post(reverse("accounts:token-refresh"),
                                    {"refresh": str(refresh)}, format="json")
        self.assertEqual(response.status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        self.assertEqual(self.client.get(reverse("accounts:me")).status_code, 401)

    def test_legacy_rolling_refresh_requires_fresh_sign_in(self):
        legacy = RefreshToken.for_user(self.user)
        response = self.client.post(reverse("accounts:token-refresh"),
                                    {"refresh": str(legacy)}, format="json")
        self.assertEqual(response.status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {legacy.access_token}")
        self.assertEqual(self.client.get(reverse("accounts:me")).status_code, 401)

    def test_deleted_account_refresh_returns_401(self):
        pair = issue_tokens_for_user(self.user)
        self.user.delete()
        response = self.client.post(reverse("accounts:token-refresh"),
                                    {"refresh": pair["refresh"]}, format="json")
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {pair['access']}")
        self.assertEqual(self.client.get(reverse("accounts:me")).status_code, 401)
