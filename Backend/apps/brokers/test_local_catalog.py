from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.brokers.apps import DEFAULT_BROKER_CATALOG
from apps.brokers.models import Broker, UserBrokerAccount
from apps.brokers.serializers import BrokerSerializer
from apps.organizations.models import Organization
from apps.organizations.services import provision_default_brokers_for_organization


@override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev",
                   SHOONYA_API_KEY="", SHOONYA_API_SECRET="", SHOONYA_REDIRECT_URL="",
                   ANGELONE_API_KEY="", ANGELONE_REDIRECT_URL="", UPSTOX_API_KEY="",
                   UPSTOX_API_SECRET="", UPSTOX_REDIRECT_URL="")
class LocalCatalogTests(TestCase):
    def test_existing_and_new_tenants_have_consistent_setup_without_enabling_orders(self):
        orgs = [Organization.objects.create(name=n, slug=n.lower(), code=n)
                for n in ("ALPHA", "BETA")]
        for org in orgs:
            for default in DEFAULT_BROKER_CATALOG:
                Broker.objects.create(organization=org, **default)
        # Old active-but-unconfigured Angel One override.
        Broker.objects.filter(organization=orgs[0], broker_code="ANGELONE").update(is_active=True)
        call_command("configure_local_broker_catalog", all_organizations=True, stdout=StringIO())
        self.assertFalse(Broker.objects.filter(organization__in=orgs, broker_code="GROWW").exists())
        call_command("configure_local_broker_catalog", all_organizations=True, apply=True, stdout=StringIO())
        future = Organization.objects.create(name="Future", slug="future", code="FUTURE")
        provision_default_brokers_for_organization(future)
        for org in [*orgs, future]:
            rows = {b.broker_code: BrokerSerializer(b).data for b in Broker.objects.filter(organization=org)}
            self.assertEqual(set(rows), {"MOCK", "ZERODHA", "DHAN", "SHOONYA", "ANGELONE", "GROWW", "UPSTOX", "ALICEBLUE"})
            for code in ("MOCK", "ZERODHA", "DHAN", "SHOONYA", "ANGELONE", "GROWW", "ALICEBLUE"):
                self.assertTrue(rows[code]["is_available_for_connection"], code)
            for code in ("SHOONYA", "ANGELONE", "GROWW", "ALICEBLUE"):
                self.assertEqual(rows[code]["connection_mode"], "CREDENTIALS", code)
                self.assertFalse(rows[code]["supports_orders"])
            self.assertFalse(rows["UPSTOX"]["is_available_for_connection"])
            self.assertTrue(rows["ALICEBLUE"]["is_available_for_connection"])
            self.assertEqual({f["key"] for f in rows["ALICEBLUE"]["setup_fields"]},
                             {"account_alias", "broker_client_id", "api_key", "api_secret", "request_token"})
            self.assertFalse(rows["ALICEBLUE"]["supports_orders"])
            self.assertEqual({f["key"] for f in rows["ANGELONE"]["setup_fields"]},
                             {"account_alias", "broker_client_id", "api_key", "broker_pin", "otp_code"})
        self.assertFalse(UserBrokerAccount.objects.exists())
        call_command("configure_local_broker_catalog", all_organizations=True, apply=True, stdout=StringIO())
        self.assertEqual(Broker.objects.filter(organization__in=[*orgs, future]).count(), 24)

    def _fresh_investor_catalog(self, slug):
        """Create a tenant through the actual service, register/verify via API, then list brokers."""
        from django.core import mail
        from django.core.cache import cache
        from django.urls import reverse
        from rest_framework.test import APIClient
        from apps.organizations.services import create_organization

        cache.clear()
        org = create_organization(name=slug, slug=slug, code=slug.upper(), created_by=None)
        client = APIClient(HTTP_HOST="localhost")
        email = f"{slug}@example.test"
        with self.captureOnCommitCallbacks(execute=True):
            response = client.post(reverse("accounts:register"), {
                "first_name": "Fixture", "last_name": "Investor", "email": email,
                "password": "StrongPassword!123", "confirm_password": "StrongPassword!123",
                "organization_slug": org.slug,
            }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        otp = next(line.strip() for line in mail.outbox[-1].body.splitlines()
                   if line.strip().isdigit() and len(line.strip()) == 6)
        response = client.post(reverse("accounts:verify-otp"), {
            "email": email, "otp": otp, "organization_slug": org.slug,
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        token = response.data["data"]["tokens"]["access"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        results = []
        for extra in ({}, {"HTTP_X_ORGANIZATION_ID": str(org.pk)}):
            response = client.get(reverse("brokers:broker-list"), {"include_inactive": "true"}, **extra)
            self.assertEqual(response.status_code, 200, response.data)
            results.append({b["broker_code"]: b for b in response.data["data"]})
        self.assertEqual(results[0], results[1])
        return org, results[0]

    @override_settings(DEBUG=True, SETTINGS_MODULE="config.settings.dev",
                       OTP_USE_DJANGO_CACHE=True, CELERY_TASK_ALWAYS_EAGER=True,
                       EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                       ALLOWED_HOSTS=["localhost", "testserver"])
    def test_real_new_investor_api_in_local_dev_inherits_personal_catalog(self):
        org, rows = self._fresh_investor_catalog("fresh-local")
        for code in ("SHOONYA", "ANGELONE", "GROWW", "ALICEBLUE"):
            self.assertEqual(rows[code]["organization_id"], org.pk)
            self.assertEqual(rows[code]["connection_mode"], "CREDENTIALS", code)
            self.assertTrue(rows[code]["is_available_for_connection"], code)
            self.assertFalse(rows[code]["supports_orders"], code)
        self.assertFalse(rows["UPSTOX"]["is_available_for_connection"])

    @override_settings(DEBUG=False, SETTINGS_MODULE="config.settings.prod",
                       OTP_USE_DJANGO_CACHE=True, CELERY_TASK_ALWAYS_EAGER=True,
                       EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                       ALLOWED_HOSTS=["localhost", "testserver"])
    def test_real_new_investor_hosted_mode_does_not_expose_local_pilots(self):
        _, rows = self._fresh_investor_catalog("fresh-hosted")
        for code in ("SHOONYA", "ANGELONE", "ALICEBLUE", "UPSTOX"):
            self.assertFalse(rows[code]["is_available_for_connection"], code)
            self.assertFalse(rows[code]["supports_orders"], code)
        self.assertNotIn("GROWW", rows)
        self.assertFalse(UserBrokerAccount.objects.exists())

    def test_preserve_custom_and_inactive_tenants(self):
        custom = Organization.objects.create(name="Custom", slug="custom", code="CUSTOM")
        inactive = Organization.objects.create(name="Inactive", slug="inactive", code="INACTIVE", is_active=False)
        row = Broker.objects.create(organization=custom, broker_code="ANGELONE", broker_name="Custom",
                                    connection_mode="REDIRECT", configuration={"custom": True})
        call_command("configure_local_broker_catalog", all_organizations=True, apply=True, stdout=StringIO())
        row.refresh_from_db()
        self.assertEqual(row.configuration, {"custom": True})
        self.assertEqual(row.connection_mode, "REDIRECT")
        self.assertFalse(Broker.objects.filter(organization=inactive).exists())

    @override_settings(DEBUG=False)
    def test_production_does_not_enable_local_credentials(self):
        from django.core.management.base import CommandError
        org = Organization.objects.create(name="Hosted", slug="hosted", code="HOSTED")
        provision_default_brokers_for_organization(org)
        self.assertFalse(Broker.objects.filter(organization=org, broker_code="GROWW").exists())
        self.assertEqual(Broker.objects.get(organization=org, broker_code="ANGELONE").connection_mode, "REDIRECT")
        with self.assertRaises(CommandError):
            call_command("configure_local_broker_catalog", all_organizations=True, apply=True)

    @override_settings(UPSTOX_API_KEY="fixture-approved-key", UPSTOX_API_SECRET="fixture-secret",
                       UPSTOX_REDIRECT_URL="https://wi.example/api/v1/brokers/callback/upstox/")
    def test_approved_hosted_rollout_reaches_existing_and_new_tenants(self):
        existing = Organization.objects.create(name="Existing", slug="existing", code="EXISTING")
        provision_default_brokers_for_organization(existing)
        custom = Organization.objects.create(name="Custom", slug="custom-hosted", code="CUSTOM")
        Broker.objects.create(organization=custom, broker_code="UPSTOX", broker_name="Custom",
                              connection_mode="OAUTH", configuration={"custom": True}, is_active=False)
        row = Broker.objects.get(organization=existing, broker_code="UPSTOX")
        self.assertFalse(row.is_available_for_connection)
        call_command("broker_catalog_rollout", "UPSTOX", stdout=StringIO())
        row.refresh_from_db()
        self.assertFalse(row.is_available_for_connection)
        call_command("broker_catalog_rollout", "UPSTOX", apply=True, stdout=StringIO())
        future = Organization.objects.create(name="Future", slug="future", code="FUTURE")
        provision_default_brokers_for_organization(future)
        for org in (existing, future):
            broker = Broker.objects.get(organization=org, broker_code="UPSTOX")
            self.assertTrue(broker.is_available_for_connection)
            self.assertFalse(broker.effective_capabilities["orders"])
            self.assertEqual(BrokerSerializer(broker).data["setup_redirect_url"],
                             "https://wi.example/api/v1/brokers/callback/upstox/")
        customized = Broker.objects.get(organization=custom, broker_code="UPSTOX")
        self.assertEqual(customized.configuration, {"custom": True})
        self.assertFalse(customized.is_active)
        self.assertFalse(UserBrokerAccount.objects.exists())
