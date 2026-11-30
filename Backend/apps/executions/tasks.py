"""Celery asynchronous tasks for multi-leg broker order placement."""
from celery import shared_task

from apps.executions.services import process_assisted_execution_orders


@shared_task(
    bind=True,
    name="apps.executions.tasks.submit_execution_orders_task",
    max_retries=0,
)
def submit_execution_orders_task(
    self, execution_id: int, simulation_modes: dict | None = None
) -> dict:
    """
    Dispatch orders per execution leg asynchronously without blind order retries
    (BR-016: never blindly retry order placement; use reconciliation instead).
    """
    return process_assisted_execution_orders(
        execution_id, simulation_modes=simulation_modes
    )
