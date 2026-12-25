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

    def test_signup_requires_plan_resume_and_no_charge(self):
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
        selection = {"tier": "GOLD", "organization_slug": self.org.slug, "confirmed": True}
        for _ in range(2):
            result = self.client.post(self.endpoint + "demo-payment/", selection, format="json", HTTP_HOST="127.0.0.1")
            self.assertEqual(result.status_code, 200, result.data)
            self.assertTrue(result.data["data"]["strategy_onboarding_required"])
            self.assertTrue(result.data["data"]["strategy_broker_required"])
        self.assertEqual(self.client.post(self.endpoint, {
            **selection, "tier": "PLATINUM",
        }, format="json").status_code, 409)
        self.assertEqual(self.client.post(self.endpoint + "demo-payment/", {
            **selection, "tier": "SILVER",
        }, format="json", HTTP_HOST="127.0.0.1").status_code, 409)
        me = self.client.get("/api/v1/auth/me/").data["data"]
        membership = me["organizations"][0]
        self.assertFalse(membership["signup_plan_required"])
        self.assertEqual(membership["signup_plan_tier"], "GOLD")
        self.assertTrue(membership["strategy_onboarding_required"])
        from apps.recommendations.preferences import v55_selected
        user=User.objects.get(email=self.email)
        self.assertFalse(v55_selected(user,self.org.pk))
        path="/api/v1/recommendations/strategy-preferences/"
        answers={"experience":"new","capital":"limited","loss":"avoid","market":["unsure"],"availability":"limited"}
        submission={"action":"confirm","questionnaire_version":3,"answers":answers,"match_code":None}
        headers={"HTTP_X_ORGANIZATION_ID":str(self.org.pk)}
        self.assertTrue(self.client.get(path, **headers).data["data"]["broker_required"])
        self.assertEqual(self.client.post(path,submission,format="json",**headers).status_code,403)
        from apps.brokers.models import Broker, UserBrokerAccount
        from django.utils import timezone
        from datetime import timedelta
        broker=Broker.objects.create(broker_code="FIXTURE-CONNECT",broker_name="Fixture broker")
        account=UserBrokerAccount(user=user,organization=self.other,broker=broker,broker_client_id="FIXTURE")
        account.mark_connected(access_token="fixture-token", refresh_token=None, expires_at=timezone.now()+timedelta(hours=1))
        account.save()
        self.assertEqual(self.client.post(path,submission,format="json",**headers).status_code,403)
        account.organization=self.org
        account.token_expiry=timezone.now()-timedelta(minutes=1)
        account.save(update_fields=["organization","token_expiry"])
        self.assertTrue(self.client.get(path,**headers).data["data"]["broker_required"])
        account.token_expiry=timezone.now()+timedelta(hours=1)
        account.save(update_fields=["token_expiry"])
        self.assertFalse(self.client.get(path,**headers).data["data"]["broker_required"])
        result=self.client.post(path,submission,format="json",**headers)
        self.assertEqual(result.status_code,200,result.data)
        self.assertTrue(result.data["data"]["completed"])
        completed_membership=self.client.get("/api/v1/auth/me/").data["data"]["organizations"][0]
        self.assertFalse(completed_membership["strategy_onboarding_required"])
        self.assertTrue(completed_membership["strategy_onboarding_completed"])
        self.assertFalse(completed_membership["strategy_broker_required"])
        self.assertFalse(UserSubscription.objects.filter(user__email=self.email).exists())

    def test_selection_requires_authentication(self):
        response = self.client.post(self.endpoint, {
            "tier": "SILVER", "organization_slug": self.org.slug,
        }, format="json")
        self.assertEqual(response.status_code, 401)
