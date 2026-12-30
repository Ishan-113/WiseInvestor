from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings

from apps.accounts.models import Role
from apps.organizations.models import Organization, OrganizationMembership
from apps.payments import manual_qr
from apps.payments.test_manual_qr import png


@override_settings(PAYMENT_CHECKOUT_MODE="MANUAL_QR")
class QRPortalTests(TestCase):
    url = "/o/alpha/subscriptions/qr/"

    def setUp(self):
        org = Organization.objects.create(name="Alpha", slug="alpha", code="ALPHA")

        def member(name, role):
            user = get_user_model().objects.create_user(email=name + "@example.test", is_verified=True)
            return OrganizationMembership.objects.create(
                user=user, organization=org, role=Role.objects.get_or_create(role_name=role)[0],
                signup_plan="PENDING",
            )

        self.owner = member("owner", "ORG_ADMIN").user
        self.other = member("other", "ORG_ADMIN").user
        self.investor = member("investor", "ORG_MEMBER")
        self.enterContext(override_settings(MANUAL_QR_OWNERS=[f"{org.pk}={self.owner.pk}"]))
        manual_qr.configure(self.owner, org, "Fixture Beneficiary", png(), True)
        self.reference = manual_qr.start(self.investor, "GOLD").checkout.reference
        manual_qr.submit(self.investor, self.reference, "123456789012", png("blue"))
        self.proof_url = f"{self.url}{self.reference}/"
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.owner)

    def test_reconciliation(self):
        self.assertContains(self.client.get("/o/alpha/subscriptions/"), "Review QR payments")
        page = self.client.get(self.url)
        self.assertContains(page, "123456789012")
        self.assertIn("no-store", page["Cache-Control"])
        self.assertIn("no-store", self.client.get(self.proof_url)["Cache-Control"])
        data = dict(action="approve", reason="Matched deposit", amount="1000.00", currency="INR",
                    utr="123456789012", payee="Fixture Beneficiary", statement_reference="SYNTH-001")
        self.assertEqual(self.client.post(self.proof_url, data).status_code, 403)
        data["csrfmiddlewaretoken"] = self.client.cookies["csrftoken"].value
        self.client.post(self.proof_url, data)
        self.investor.refresh_from_db()
        self.assertEqual(self.investor.signup_plan, "PENDING")
        self.client.post(self.proof_url, {**data, "verified": "on"})
        self.investor.refresh_from_db()
        self.assertEqual(self.investor.signup_plan, "GOLD")
        self.assertContains(self.client.get(self.url + "?history=1"), "Matched deposit")

    def test_denial(self):
        for user in (self.other, self.investor.user):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.get(self.proof_url).status_code, 403)
