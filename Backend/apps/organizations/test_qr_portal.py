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
        self.client.force_login(self.other)
        self.assertRedirects(self.client.get(self.url), "/o/alpha/subscriptions/", fetch_redirect_response=False)
        self.assertEqual(self.client.get(self.proof_url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"action":"configure"}).status_code, 403)
        self.client.force_login(self.investor.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.get(self.proof_url).status_code, 403)


@override_settings(PAYMENT_CHECKOUT_MODE="MANUAL_QR")
class PlatformQRSetupTests(TestCase):
    def setUp(self):
        self.org_a = Organization.objects.create(name="Fixture Alpha", slug="fixture-alpha", code="FIXA")
        self.org_b = Organization.objects.create(name="Fixture Beta", slug="fixture-beta", code="FIXB")
        self.org_c = Organization.objects.create(name="Fixture Gamma", slug="fixture-gamma", code="FIXC")
        role = Role.objects.get_or_create(role_name="ORG_ADMIN")[0]
        def owner(org, label):
            user = get_user_model().objects.create_user(email=label+"@example.test", is_verified=True)
            OrganizationMembership.objects.create(user=user, organization=org, role=role)
            return user
        self.owner_a = owner(self.org_a, "billing-a")
        self.owner_b = owner(self.org_b, "billing-b")
        self.nonowner = owner(self.org_a, "other-admin")
        self.enterContext(override_settings(MANUAL_QR_OWNERS=[f"{self.org_a.pk}={self.owner_a.pk}", f"{self.org_b.pk}={self.owner_b.pk}"]))
        self.a = "/o/fixture-alpha/subscriptions/qr/"
        self.b = "/o/fixture-beta/subscriptions/qr/"
        self.client = Client(enforce_csrf_checks=True)

    def submit(self, actor, path, payee, image, verified="on", use_csrf=True):
        self.client.force_login(actor)
        self.client.get(path)
        data = {"action": "configure", "payee": payee, "qr": image, "verified": verified}
        if use_csrf and "csrftoken" in self.client.cookies:
            data["csrfmiddlewaretoken"] = self.client.cookies["csrftoken"].value
        return self.client.post(path, data)

    def test_two_organizations_configure_and_superadmin_sees_status_only(self):
        from apps.payments.models import MerchantQRConfiguration
        self.client.force_login(self.owner_a)
        page = self.client.get(self.a)
        self.assertContains(page, "Save approved payment QR")
        self.assertContains(page, "Payment setup pending")
        self.assertEqual(self.submit(self.owner_a, self.a, "Fixture Payee Alpha", png("blue")).status_code, 302)
        self.assertEqual(self.submit(self.owner_b, self.b, "Fixture Payee Beta", png("red")).status_code, 302)
        a = MerchantQRConfiguration.objects.get(organization=self.org_a, active=True)
        b = MerchantQRConfiguration.objects.get(organization=self.org_b, active=True)
        self.assertNotEqual(bytes(a.qr_image), bytes(b.qr_image))
        self.assertEqual(a.approved_by, self.owner_a)
        self.assertEqual(b.approved_by, self.owner_b)
        self.assertContains(self.client.get(self.b), "Fixture Payee Beta")
        self.assertNotContains(self.client.get(self.b), "Fixture Payee Alpha")
        superadmin = get_user_model().objects.create_superuser(email="platform-owner@example.test", password="test-only-pass", is_verified=True)
        self.client.force_login(superadmin)
        status = self.client.get("/superadmin/payment-gateway/")
        self.assertContains(status, "Effective mode: <strong>MANUAL_QR</strong>", html=False)
        self.assertContains(status, "Fixture Gamma")
        self.assertContains(status, "Setup pending")
        self.assertNotContains(status, "Fixture Payee Alpha")
        self.assertNotContains(status, "Fixture Payee Beta")
        self.assertIn("no-store", status["Cache-Control"])

    def test_subscription_payment_navigation_and_readiness(self):
        subscription = "/o/fixture-alpha/subscriptions/"
        self.client.force_login(self.nonowner)
        with override_settings(PAYMENT_CHECKOUT_MODE="DISABLED", MANUAL_QR_OWNERS=[]):
            page = self.client.get(subscription)
            self.assertContains(page, "Manual QR disabled")
            self.assertContains(page, 'href="#payment-register"')
            self.assertNotContains(page, 'href="/o/fixture-alpha/subscriptions/qr/"')
            self.assertRedirects(self.client.get(self.a), subscription, fetch_redirect_response=False)
        with override_settings(MANUAL_QR_OWNERS=[]):
            page = self.client.get(subscription)
            self.assertContains(page, "Payment setup pending")
            self.assertContains(page, "Only the designated billing administrator")
            self.assertNotContains(page, "Review QR payments")
            self.assertRedirects(self.client.get(self.a), subscription, fetch_redirect_response=False)
        self.client.force_login(self.owner_a)
        page = self.client.get(subscription)
        self.assertContains(page, "Payment setup pending")
        self.assertContains(page, 'href="/o/fixture-alpha/subscriptions/qr/"')
        self.assertContains(page, 'href="/o/fixture-alpha/subscriptions/qr/?history=1"')
        self.assertNotContains(page, "Fixture Beta")
        self.assertContains(self.client.get(self.a), "Configure approved payment QR")
        self.assertEqual(self.client.get(self.b).status_code, 403)
        superadmin = get_user_model().objects.create_superuser(email="nav-admin@example.test", password="fixture-only", is_verified=True)
        self.client.force_login(superadmin)
        status = self.client.get("/superadmin/payment-gateway/")
        self.assertContains(status, 'href="/o/fixture-alpha/subscriptions/#payment-register"')
        self.assertNotContains(status, 'href="/o/fixture-alpha/subscriptions/qr/"')

    def test_unapproved_wrong_tenant_csrf_and_invalid_image_rejected(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.payments.models import MerchantQRConfiguration
        self.assertEqual(self.submit(self.owner_a,self.a,"Fixture",png(),use_csrf=False).status_code,403)
        self.assertEqual(self.submit(self.nonowner,self.a,"Fixture",png()).status_code,403)
        self.assertEqual(self.submit(self.owner_a,self.b,"Fixture",png()).status_code,403)
        self.assertEqual(self.submit(self.owner_a,self.a,"Fixture",png(),verified="").status_code,400)
        bad=SimpleUploadedFile("invalid.png",b"not a PNG",content_type="image/png")
        self.assertEqual(self.submit(self.owner_a,self.a,"Fixture",bad).status_code,400)
        self.assertFalse(MerchantQRConfiguration.objects.exists())
