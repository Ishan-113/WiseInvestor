from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts.services import issue_tokens_for_user
from apps.orders.consumers import _authenticate_ws_token


class OrderStreamAuthenticationTests(TestCase):
    def test_accepts_current_investor_session(self):
        user = get_user_model().objects.create_user(email="stream@example.test")
        token = issue_tokens_for_user(user)["access"]
        self.assertEqual(_authenticate_ws_token.__wrapped__(token), user.pk)

    def test_rejects_session_disallowed_by_api_authentication(self):
        user = get_user_model().objects.create_user(email="stream@example.test")
        token = issue_tokens_for_user(user)["access"]
        with patch(
            "apps.orders.consumers.JWTAuthentication.get_user",
            side_effect=AuthenticationFailed("Inactive user."),
        ):
            self.assertIsNone(_authenticate_ws_token.__wrapped__(token))
