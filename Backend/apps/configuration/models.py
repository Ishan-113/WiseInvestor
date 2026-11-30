"""SystemSetting, RiskDisclosure, and UserDisclosureAcceptance models."""
from django.conf import settings
from django.db import models


class SystemSetting(models.Model):
    id = models.BigAutoField(primary_key=True)
    setting_key = models.CharField(max_length=100, unique=True)
    setting_value = models.JSONField(default=dict)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_settings",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "system_settings"
        ordering = ["setting_key"]


class RiskDisclosure(models.Model):
    id = models.BigAutoField(primary_key=True)
    version = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=200, default="Market Risk Disclosure")
    content = models.TextField(blank=True, default="")
    document_reference = models.CharField(max_length=255)
    effective_from = models.DateField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "risk_disclosures"
        ordering = ["-effective_from"]


class UserDisclosureAcceptance(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="disclosure_acceptances",
    )
    disclosure = models.ForeignKey(
        RiskDisclosure,
        on_delete=models.PROTECT,
        related_name="acceptances",
    )
    accepted_at = models.DateTimeField(auto_now_add=True)
    acceptance_context = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "user_disclosure_acceptances"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "disclosure"],
                name="uq_user_disclosure_acceptance",
            )
        ]
