"""Operator recovery after an interrupted on-commit queue publish. Never enqueues orders."""
from django.core.management.base import BaseCommand, CommandError

from apps.executions.models import TradeExecution
from apps.executions.services import cancel_undispatched


class Command(BaseCommand):
    help = "Inspect one execution or cancel it only if the whole batch is provably unclaimed."

    def add_arguments(self, parser):
        parser.add_argument("execution_code")
        parser.add_argument("--user-id", type=int, required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, execution_code, user_id, apply, **options):
        batch = TradeExecution.objects.filter(execution_code=execution_code, user_id=user_id).first()
        if not batch:
            raise CommandError("No matching user and execution.")
        if not apply:
            state = batch.recommendation_snapshot.get("entry_budget", {}).get("dispatch_state", "UNKNOWN")
            return f"Inspection only: {batch.execution_status}, dispatch {state}."
        if not cancel_undispatched(batch.pk):
            raise CommandError("Reservation unchanged. Reconcile the execution and broker book before proceeding.")
        return "Cancelled before dispatch. A new investor confirmation is required."
