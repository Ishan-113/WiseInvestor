import io
from datetime import timedelta
from django.utils import timezone
from django.core.cache import cache
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase, APITransactionTestCase

from apps.accounts.models import Role
from apps.audit.models import AdminAuditLog
from apps.organizations.models import Organization, OrganizationMembership
from apps.payments.models import MerchantQRConfiguration, ManualQRProof, SubscriptionPaymentRegister


def png(color="white"):
    f = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(f, format="PNG")
    return SimpleUploadedFile("synthetic.png", f.getvalue(), content_type="image/png")


class QRFixtures:
    base = "/api/v1/payments/manual-qr/"

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.org = Organization.objects.create(name="Alpha", slug="alpha", code="ALPHA")
        self.other = Organization.objects.create(name="Beta", slug="beta", code="BETA")
        self.user, self.member = self.member_for(self.org, "member", "ORG_MEMBER")
        self.admin, _ = self.member_for(self.org, "billing", "ORG_ADMIN")
        self.foreign, _ = self.member_for(self.other, "foreign", "ORG_ADMIN")
        self.other_user, self.other_member = self.member_for(self.org, "second", "ORG_MEMBER")

        self.enterContext(override_settings(MANUAL_QR_OWNERS=[f"{self.org.pk}={self.admin.pk}", f"{self.other.pk}={self.foreign.pk}"]))

    def member_for(self, org, name, role_name):
        user = get_user_model().objects.create_user(email=name+"@example.test", password="fixture-password", is_verified=True)
        role, _ = Role.objects.get_or_create(role_name=role_name)
        return user, OrganizationMembership.objects.create(user=user, organization=org, role=role, signup_plan="PENDING")

    def configure(self, actor=None, verified="true", image=None):
        self.client.force_authenticate(actor or self.admin)
        return self.client.post(self.base+"configure/", {"organization_slug":"alpha", "payee":"Fixture Beneficiary",
                                                        "verified":verified, "qr":image or png()}, format="multipart")

    def start(self, actor=None, tier="GOLD"):
        self.client.force_authenticate(actor or self.user)
        return self.client.post(self.base+"start/", {"organization_slug":"alpha","tier":tier,"amount":1}, format="json")

    def setup_checkout(self):
        self.assertEqual(self.configure().status_code, 200)
        response = self.start()
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]["reference"]

    def submit(self, ref, utr="123456789012", actor=None, image=None):
        self.client.force_authenticate(actor or self.user)
        return self.client.post(self.base+f"proof/{ref}/", {"organization_slug":"alpha","utr":utr,
                                                            "screenshot":image or png()}, format="multipart")

    def review(self, ref, actor=None, **changes):
        self.client.force_authenticate(actor or self.admin)
        payload = {"organization_slug":"alpha","utr":"123456789012","amount":"1000.00",
                   "payee":"Fixture Beneficiary","statement_reference":"synthetic-bank-entry","verified":True,
                   "action":"approve","currency":"INR","reason":"Matched ledger"}
        payload.update(changes)
        return self.client.post(self.base+f"review/{ref}/", payload, format="json")

@override_settings(PAYMENT_CHECKOUT_MODE="MANUAL_QR")
class ManualQRTests(QRFixtures, APITestCase):
    def test_subscription_checkout_uses_manual_reviewed_qr_plan(self):
        self.configure()
        self.client.force_authenticate(self.user)
        response = self.client.post("/api/v1/subscriptions/signup-plan/checkout/",
                                    {"organization_slug":"alpha", "tier":"GOLD", "amount":1}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data["data"]["mode"], response.data["data"]["amount"],
                          response.data["data"]["status"]), ("MANUAL_QR", "1000.00", "PENDING"))
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")

    def test_unconfigured_does_not_offer_payment(self):
        self.assertEqual(self.start().status_code, 403)
        self.assertFalse(SubscriptionPaymentRegister.objects.exists())

    @override_settings(PAYMENT_CHECKOUT_MODE="DISABLED")
    def test_disabled_encounters_no_checkout_even_with_config(self):
        self.assertEqual(self.configure().status_code, 403)
        self.assertEqual(self.start().status_code, 403)

    def test_org_admin_only_and_config_requires_verification(self):
        self.assertEqual(self.configure(actor=self.user).status_code, 403)
        self.assertEqual(self.configure(actor=self.foreign).status_code, 403)
        self.assertEqual(self.configure(verified="false").status_code, 400)
        self.assertEqual(self.configure(image=SimpleUploadedFile("bad.png",b"not image")).status_code, 400)
        self.assertFalse(MerchantQRConfiguration.objects.exists())

    def test_amount_from_server_and_idempotent_start(self):
        ref = self.setup_checkout()
        another = self.start()
        self.assertEqual(another.data["data"]["amount"], "1000.00")
        self.assertEqual(another.data["data"]["reference"], ref)
        self.assertEqual(self.start(tier="PLATINUM").status_code, 409)

    def test_proof_is_private_and_pending_until_reconciled(self):
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code, 200)
        self.assertEqual(self.submit(ref).status_code, 200)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")
        self.assertEqual(SubscriptionPaymentRegister.objects.get().status, "REVIEW_REQUIRED")
        self.client.force_authenticate(self.other_user)
        self.assertEqual(self.client.get(self.base+f"proof/{ref}/", {"organization_slug":"alpha"}).status_code, 404)
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get(self.base+f"review/{ref}/", {"organization_slug":"alpha"}).status_code, 403)
        self.client.force_authenticate(self.admin)
        result = self.client.get(self.base+f"review/{ref}/", {"organization_slug":"alpha"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result["Content-Type"], "image/png")
        self.assertIn("no-store",result["Cache-Control"])

    def test_invalid_screenshot_and_utr(self):
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref, utr="invalid").status_code, 400)
        self.assertEqual(self.submit(ref,image=SimpleUploadedFile("fake.png",b"invalid")).status_code, 400)
        self.assertEqual(self.submit(ref,image=SimpleUploadedFile("large.png",b"x"*(2*1024*1024+1))).status_code, 400)
        self.assertIsNone(ManualQRProof.objects.get().utr)

    def test_duplicate_utr_for_another_checkout(self):
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code,200)
        new_ref = self.start(actor=self.other_user).data["data"]["reference"]
        self.assertNotEqual(new_ref,ref)
        self.assertEqual(self.submit(new_ref,actor=self.other_user).status_code,409)

    def test_cannot_reconcile_without_proof_or_independent_confirmation(self):
        ref=self.setup_checkout()
        self.assertEqual(self.review(ref).status_code,400)
        self.assertEqual(self.submit(ref).status_code,200)
        self.assertEqual(self.review(ref,verified=False).status_code,400)
        self.assertEqual(self.review(ref,amount="1").status_code,400)
        self.assertEqual(self.review(ref,payee="Wrong beneficiary").status_code,400)
        self.assertEqual(self.review(ref,utr="999999999999").status_code,400)
        self.assertEqual(self.review(ref,statement_reference="").status_code,400)
        self.assertEqual(self.review(ref,actor=self.foreign).status_code,403)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan,"PENDING")

    def test_reconciliation_is_idempotent_and_audited(self):
        ref=self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code,200)
        with patch("apps.payments.manual_qr.activate_paid_member", wraps=__import__("apps.payments.signup_checkout",fromlist=["activate_paid_member"]).activate_paid_member) as activate:
            self.assertEqual(self.review(ref).status_code,200)
            self.assertEqual(self.review(ref).status_code,200)
            self.assertEqual(activate.call_count,1)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan,"GOLD")
        self.assertEqual(SubscriptionPaymentRegister.objects.get().status,"CAPTURED")
        self.assertEqual(AdminAuditLog.objects.filter(action="manual_qr_reconciled",organization=self.org,actor=self.admin).count(),1)

    def test_demo_and_razorpay_routes_do_not_bypass_manual_mode(self):
        self.client.force_authenticate(self.user)
        response=self.client.post("/api/v1/subscriptions/signup-plan/demo-payment/",{"organization_slug":"alpha","tier":"GOLD","confirmed":True},format="json")
        self.assertEqual(response.status_code,403)
        self.assertFalse(SubscriptionPaymentRegister.objects.exists())


    def test_tenant_review_queue_contains_only_pending_private_metadata(self):
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code, 200)
        self.client.force_authenticate(self.admin)
        response = self.client.get(self.base+"review/", {"organization_slug":"alpha"})
        self.assertEqual(response.status_code, 200)
        data = response.data["data"]["results"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["utr"], "123456789012")
        self.assertNotIn("screenshot", data[0])
        self.assertNotIn("qr_png_base64", data[0])
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get(self.base+"review/", {"organization_slug":"alpha"}).status_code, 403)

    def test_rotated_merchant_cannot_continue_displaying_old_qr(self):
        ref = self.setup_checkout()
        self.assertEqual(self.configure().status_code, 200)
        self.assertEqual(self.start().data["data"]["status"], "EXPIRED")
        self.client.force_authenticate(self.user)
        data = self.client.get(self.base+f"proof/{ref}/", {"organization_slug":"alpha"}).data["data"]
        self.assertNotIn("qr_png_base64", data)
        self.assertEqual(MerchantQRConfiguration.objects.filter(active=True).count(), 1)


    def test_proof_replay_must_match_and_cannot_cross_receipts(self):
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code, 200)
        self.assertEqual(self.submit(ref, image=png("black")).status_code, 409)
        other = self.start(actor=self.other_user).data["data"]["reference"]
        self.assertEqual(self.submit(other, actor=self.other_user, utr="888888888888").status_code, 409)
        self.assertEqual(self.submit(other, actor=self.other_user, utr="888888888888", image=png("red")).status_code, 200)

    def test_review_stops_when_disabled(self):
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code, 200)
        with override_settings(PAYMENT_CHECKOUT_MODE="DISABLED"):
            self.assertEqual(self.review(ref).status_code, 403)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")
    def test_timer_expiry_and_late_credit_one_disposition(self):
        ref = self.setup_checkout()
        SubscriptionPaymentRegister.objects.update(created_at=timezone.now() - timedelta(minutes=16))
        url = "/api/v1/subscriptions/signup-plan/checkout/"
        receipt = self.client.get(url, {"organization_slug": "alpha"}).data["data"]
        self.assertEqual((receipt["mode"], receipt["status"], receipt["reference"]), ("MANUAL_QR", "EXPIRED", ref))
        detail = self.client.get(self.base+f"proof/{ref}/", {"organization_slug": "alpha"}).data["data"]
        self.assertNotIn("qr_png_base64", detail)
        for _ in range(2):
            result = self.submit(ref)
            self.assertTrue(result.data["data"]["late"])
            self.assertEqual(result.data["data"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(self.review(ref, currency="USD").status_code, 400)
        self.assertEqual(self.review(ref, verified="true").status_code, 400)
        self.assertEqual(self.review(ref, action="refund").status_code, 400)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")
        for _ in range(2):
            self.assertEqual(self.review(ref).status_code, 200)
        self.assertEqual(self.review(ref, action="reject").status_code, 409)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "GOLD")
        self.assertEqual(AdminAuditLog.objects.filter(entity_id=ref, action="manual_qr_reconciled").count(), 1)
        self.assertEqual(AdminAuditLog.objects.filter(entity_id=ref, action="manual_qr_submitted").count(), 1)

    def test_closed_unpaid_link_accepts_late_proof_even_with_open_replacement(self):
        ref = self.setup_checkout()
        data = {"action": "close_unpaid", "unpaid": True, "organization_slug": "alpha"}
        url = self.base+f"proof/{ref}/"
        self.assertEqual(self.client.post(url, data, format="json").status_code, 409)
        SubscriptionPaymentRegister.objects.update(created_at=timezone.now()-timedelta(hours=1))
        self.assertEqual(self.client.post(url, {**data, "unpaid": False}, format="json").status_code, 400)
        self.assertTrue(self.client.post(url, data, format="json").data["data"]["closed"])
        replacement = self.start().data["data"]["reference"]
        self.assertNotEqual(ref, replacement)
        self.assertEqual(self.submit(ref).status_code, 409)
        self.assertEqual(SubscriptionPaymentRegister.objects.get(reference=replacement).status, "PENDING")
        self.assertEqual(self.client.post(self.base+f"proof/{replacement}/", {"organization_slug":"alpha","utr":"123456789012"}, format="json").status_code, 400)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.review(ref, action="reject", reason="No credit found").status_code, 409)
        SubscriptionPaymentRegister.objects.filter(reference=replacement).update(created_at=timezone.now()-timedelta(hours=1))
        self.client.force_authenticate(self.user)
        cache.clear()
        close_replacement = {"organization_slug":"alpha", "action":"close_unpaid", "unpaid":True}
        closed = self.client.post(self.base+f"proof/{replacement}/", close_replacement, format="json")
        self.assertEqual(closed.status_code, 200, closed.data)
        self.assertTrue(closed.data["data"]["closed"])
        cache.clear()
        self.assertTrue(self.submit(ref).data["data"]["late"])
        self.assertEqual(self.start().status_code, 409)
        self.assertEqual(self.review(ref).status_code, 200)
        self.assertEqual(SubscriptionPaymentRegister.objects.get(reference=replacement).status, "EXPIRED")

    def test_late_review_reserves_unique_open_slot_and_can_be_approved_idempotently(self):
        ref = self.setup_checkout()
        SubscriptionPaymentRegister.objects.filter(reference=ref).update(created_at=timezone.now()-timedelta(minutes=16))
        self.assertEqual(self.submit(ref).data["data"]["status"], "REVIEW_REQUIRED")
        self.assertEqual(SubscriptionPaymentRegister.objects.get(reference=ref).status, "LATE_REVIEW")
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            SubscriptionPaymentRegister.objects.create(membership=self.member, tier="PLATINUM", amount="1500.00", gateway="MANUAL_QR", status="PENDING")
        self.assertEqual(self.review(ref).status_code, 200)
        self.assertEqual(self.review(ref).status_code, 200)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "GOLD")

    def test_manual_admin_config_endpoint_is_tenant_private(self):
        self.assertEqual(self.configure().status_code, 200)
        self.client.force_authenticate(self.admin)
        response = self.client.get(self.base+"configure/", {"organization_slug":"alpha"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["data"]["active"])
        self.assertNotIn("qr_png_base64", response.data["data"])
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get(self.base+"configure/", {"organization_slug":"alpha"}).status_code, 403)

    def test_reject_requires_reason_and_cannot_reopen(self):
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code, 200)
        self.assertEqual(self.review(ref, action="reject", reason=" ").status_code, 400)
        for _ in range(2):
            self.assertEqual(self.review(ref, action="reject", reason="Not credited").status_code, 200)
        self.assertEqual(self.review(ref).status_code, 409)
        self.assertEqual(self.review(ref, action="reject", reason="Changed").status_code, 409)
        self.assertEqual(AdminAuditLog.objects.filter(action="manual_qr_reject").count(), 1)
        history = self.client.get(self.base+"review/", {"organization_slug":"alpha", "history":"true"})
        self.assertEqual(history.data["data"]["results"][0]["reason"], "Not credited")
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PENDING")

    def test_duplicate_statement_and_price_tamper(self):
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code, 200)
        self.assertEqual(self.review(ref).status_code, 200)
        other = self.start(actor=self.other_user).data["data"]["reference"]
        utr = "777777777777"
        self.assertEqual(self.submit(other, actor=self.other_user, utr=utr, image=png("blue")).status_code, 200)
        self.assertEqual(self.review(other, utr=utr, statement_reference="SYNTHETIC-bank-entry").status_code, 409)
        SubscriptionPaymentRegister.objects.filter(reference=other).update(amount=1)
        self.assertEqual(self.review(other, utr=utr, amount="1", statement_reference="other").status_code, 400)

    def test_denial_upload_rate_and_tenant_binding(self):
        ref = self.setup_checkout()
        for _ in range(5):
            self.assertEqual(self.submit(ref, utr="invalid").status_code, 400)
        self.assertEqual(self.submit(ref).status_code, 429)
        self.assertEqual(self.submit(ref, actor=self.other_user).status_code, 404)
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get(self.base+f"review/{ref}/", {"organization_slug":"beta"}).status_code, 404)
        with override_settings(MANUAL_QR_OWNERS=[]):
            self.assertEqual(self.configure().status_code, 403)
            self.assertEqual(self.start().status_code, 403)

    def test_upgrade_preserves_higher_tier(self):
        self.member.signup_plan = "SILVER"
        self.member.save()
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code, 200)
        self.member.signup_plan = "PLATINUM"
        self.member.save()
        self.assertEqual(self.review(ref).status_code, 409)
        self.member.refresh_from_db()
        self.assertEqual(self.member.signup_plan, "PLATINUM")


@override_settings(PAYMENT_CHECKOUT_MODE="MANUAL_QR")
class ConcurrentQRTests(QRFixtures, APITransactionTestCase):
    def test_parallel_approval(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connection, connections
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import sqlite3
        from apps.payments.manual_qr_views import review_payment
        from common.exceptions import ConflictError
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code, 200)
        barrier = Barrier(2)
        data = dict(action="approve", reason="Matched ledger", currency="INR", amount="1000.00",
                    verified=True, payee="Fixture Beneficiary", utr="123456789012",
                    statement_reference="synthetic-bank-entry")

        # Give each worker a fresh connection to one isolated copy of the fixture.
        if connection.vendor == "sqlite":
            db = Path(self.enterContext(TemporaryDirectory())) / "parallel.sqlite3"
            target = sqlite3.connect(db)
            try:
                connection.connection.backup(target)
            finally:
                target.close()
            self.enterContext(patch.dict(connections.settings["default"], NAME=str(db)))

        def approve():
            try:
                barrier.wait(timeout=10)
                return review_payment(self.admin, self.org, ref, data).checkout.status
            except ConflictError as exc:
                self.assertIn("busy", str(exc))
                return "BUSY"
            finally:
                connections.close_all()

        def replay():
            try:
                self.assertEqual(review_payment(self.admin, self.org, ref, data).checkout.status, "CAPTURED")
                self.assertEqual(AdminAuditLog.objects.filter(action="manual_qr_reconciled").count(), 1)
                self.assertEqual(SubscriptionPaymentRegister.objects.get().status, "CAPTURED")
                self.assertEqual(OrganizationMembership.objects.get(pk=self.member.pk).signup_plan, "GOLD")
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: approve(), range(2)))
            self.assertIn("CAPTURED", outcomes)
            self.assertTrue(set(outcomes) <= {"CAPTURED", "BUSY"})
            pool.submit(replay).result()

    def test_two_designated_admins_race_on_same_payment(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connection, connections
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import sqlite3
        from apps.payments.manual_qr_views import review_payment
        from common.exceptions import ConflictError

        second_admin, _ = self.member_for(self.org, "billing2", "ORG_ADMIN")
        self.enterContext(override_settings(MANUAL_QR_OWNERS=[
            f"{self.org.pk}={self.admin.pk}", f"{self.org.pk}={second_admin.pk}",
            f"{self.other.pk}={self.foreign.pk}",
        ]))
        ref = self.setup_checkout()
        self.assertEqual(self.submit(ref).status_code, 200)
        barrier = Barrier(2)
        data = dict(action="approve", reason="Matched ledger", currency="INR", amount="1000.00",
                    verified=True, payee="Fixture Beneficiary", utr="123456789012",
                    statement_reference="synthetic-two-admin-entry")
        if connection.vendor == "sqlite":
            db = Path(self.enterContext(TemporaryDirectory())) / "two-admin.sqlite3"
            target = sqlite3.connect(db)
            try:
                connection.connection.backup(target)
            finally:
                target.close()
            self.enterContext(patch.dict(connections.settings["default"], NAME=str(db)))

        def decide(actor):
            try:
                barrier.wait(timeout=10)
                return review_payment(actor, self.org, ref, data).checkout.status
            except ConflictError as exc:
                self.assertIn("busy", str(exc))
                return "BUSY"
            finally:
                connections.close_all()

        def verify():
            try:
                self.assertEqual(SubscriptionPaymentRegister.objects.get().status, "CAPTURED")
                self.assertEqual(AdminAuditLog.objects.filter(action="manual_qr_reconciled").count(), 1)
                self.assertEqual(OrganizationMembership.objects.get(pk=self.member.pk).signup_plan, "GOLD")
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(decide, (self.admin, second_admin)))
            pool.submit(verify).result()
        self.assertIn("CAPTURED", outcomes)
        self.assertTrue(set(outcomes) <= {"CAPTURED", "BUSY"})
