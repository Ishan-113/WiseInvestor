from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User


class MyProfileIdentityTests(TestCase):
    def test_fetch_and_edit_only_own_identity(self):
        owner = User.objects.create_user(
            email="owner@example.invalid", first_name="Before", is_verified=True,
        )
        other = User.objects.create_user(
            email="other@example.invalid", first_name="Other", is_verified=True,
        )
        client = APIClient()
        client.force_authenticate(owner)
        path = "/api/v1/users/profile/"
        before = client.get(path)
        self.assertEqual(before.status_code, 200)
        self.assertEqual(before.data["data"]["user"]["first_name"], "Before")
        edited = client.patch(path, {
            "first_name": "After", "last_name": "Saved", "mobile": "+919999988888",
            "email": "changed@example.invalid", "is_verified": False,
            "user": {"id": other.pk, "first_name": "Unauthorized"},
            "city": "Pune",
        }, format="json")
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.data["data"]["user"]["first_name"], "After")
        self.assertEqual(edited.data["data"]["user"]["email"], "owner@example.invalid")
        self.assertEqual(edited.data["data"]["city"], "Pune")
        owner.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(owner.mobile, "+919999988888")
        self.assertTrue(owner.is_verified)
        self.assertEqual(other.first_name, "Other")

    def test_invalid_mobile_does_not_partially_update_name(self):
        owner = User.objects.create_user(
            email="invalid@example.invalid", first_name="Before", is_verified=True,
        )
        client = APIClient()
        client.force_authenticate(owner)
        response = client.patch("/api/v1/users/profile/", {
            "first_name": "Not saved", "mobile": "not-a-number",
        }, format="json")
        self.assertEqual(response.status_code, 400)
        owner.refresh_from_db()
        self.assertEqual(owner.first_name, "Before")
