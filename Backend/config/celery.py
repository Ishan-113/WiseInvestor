"""Celery application configuration for WiseInvestor."""
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("wiseinvestor")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

# Dedicated queues isolate broker order execution from market data & email tasks.
app.conf.task_routes = {
    "apps.accounts.tasks.*": {"queue": "notifications"},
    "apps.executions.tasks.*": {"queue": "orders"},
    "apps.orders.tasks.*": {"queue": "orders"},
    "apps.marketdata.tasks.*": {"queue": "marketdata"},
    "apps.portfolio.tasks.*": {"queue": "analytics"},
}
app.conf.task_default_queue = "default"
