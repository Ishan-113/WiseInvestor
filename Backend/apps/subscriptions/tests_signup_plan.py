from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.organizations.models import Organization
from apps.subscriptions.models import UserSubscription


@override_settings(OTP_USE_DJANGO_CACHE=True, DEBUG=True, SETTINGS_MODULE="config.settings.dev")
class SignupPlanTests(APITestCase):
    endpoint = "/api/v1/subscriptions/signup-plan/"

    def setUp(self):
        cache.clear()
        self.org = Organization.objects.create(name="First", slug="first", code="FIRST")
        self.other = Organization.objects.create(name="Second", slug="second", code="SECOND")
        self.email = "onboarding@example.com"
        self.password = "StrongPassphrase!653"

    def signup(self):
        with patch("apps.accounts.otp.generate_numeric_otp", return_value="128765"):
            response = self.client.post("/api/v1/auth/register/", {
                "email": self.email, "first_name": "New", "password": self.password,
                "confirm_password": self.password, "organization_slug": self.org.slug,
            }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        response = self.client.post("/api/v1/auth/verify-otp/", {
            "email": self.email, "otp": "128765", "organization_slug": self.org.slug,
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_signup_requires_plan_resume_and_payment_setup(self):
        data = self.signup()
        self.assertTrue(data["user"]["organizations"][0]["signup_plan_required"])
        self.assertIsNone(data["user"]["organizations"][0]["signup_plan_tier"])
        with patch("apps.accounts.otp.generate_numeric_otp", return_value="345601"), \
             patch("apps.accounts.services._dispatch_otp_email"):
            response = self.client.post("/api/v1/auth/login/", {
                "email": self.email, "password": self.password, "organization_slug": self.org.slug,
            }, format="json")
        response = self.client.post("/api/v1/auth/login-otp/verify/", {
            "email": self.email, "otp": "345601",
            "challenge": response.data["data"]["challenge"], "organization_slug": self.org.slug,
        }, format="json")
        self.assertTrue(response.data["data"]["user"]["organizations"][0]["signup_plan_required"])

        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {response.data["data"]["tokens"]["access"]}')
        self.assertEqual(self.client.post(self.endpoint, {
            "tier": "GOLD", "organization_slug": self.other.slug,
        }, format="json").status_code, 404)
        self.assertEqual(self.client.post(self.endpoint, {
            "tier": "UNKNOWN", "organization_slug": self.org.slug,
        }, format="json").status_code, 400)
        status = self.client.get(self.endpoint + "checkout/", {
            "tier": "GOLD", "organization_slug": self.org.slug,
        }, HTTP_HOST="127.0.0.1")
        self.assertEqual(status.status_code, 200, status.data)
        self.assertEqual(status.data["data"]["mode"], "DISABLED")
        self.assertTrue(status.data["data"]["payment_setup_pending"])
        selection = {"tier": "GOLD", "organization_slug": self.org.slug}
        blocked = self.client.post(self.endpoint + "checkout/", selection, format="json", HTTP_HOST="127.0.0.1")
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(blocked.data["error"]["code"], "PAYMENT_SETUP_PENDING")
        self.assertEqual(self.client.post(self.endpoint + "demo-payment/", {
            **selection, "confirmed": True,
        }, format="json", HTTP_HOST="127.0.0.1").status_code, 403)
        me = self.client.get("/api/v1/auth/me/").data["data"]
        membership = me["organizations"][0]
        self.assertTrue(membership["signup_plan_required"])
        self.assertIsNone(membership["signup_plan_tier"])
        from apps.payments.models import SubscriptionPaymentRegister
        self.assertFalse(SubscriptionPaymentRegister.objects.exists())

    def test_selection_requires_authentication(self):
        response = self.client.post(self.endpoint, {
            "tier": "SILVER", "organization_slug": self.org.slug,
        }, format="json")
        self.assertEqual(response.status_code, 401)
