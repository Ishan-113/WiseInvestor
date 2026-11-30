"""Executions app configuration."""
from django.apps import AppConfig


class ExecutionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.executions"
    verbose_name = "Trade Executions"
