"""Operator recovery of an exact pending Razorpay payment link (GET-only provider calls)."""
from django.core.management.base import BaseCommand, CommandError
from apps.payments.models import SubscriptionPaymentRegister
from apps.payments.signup_checkout import reconcile_checkout
from common.exceptions import WiseInvestorError

class Command(BaseCommand):
    help = "Verify an exact Razorpay link and reconcile its local checkout; never creates payments."

    def add_arguments(self, parser):
        parser.add_argument("--reference", required=True)
        parser.add_argument("--link-id", required=True)

    def handle(self, *args, **options):
        try:
            row = SubscriptionPaymentRegister.objects.get(reference=options["reference"])
            result = reconcile_checkout(row, options["link_id"])
        except (SubscriptionPaymentRegister.DoesNotExist, WiseInvestorError, ValueError) as exc:
            raise CommandError("Checkout could not be reconciled. Verify the exact reference and provider settings.") from None
        self.stdout.write(self.style.SUCCESS(f"Verified checkout status: {result.status}"))
