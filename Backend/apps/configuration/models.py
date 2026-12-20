"""SystemSetting, RiskDisclosure, and UserDisclosureAcceptance models."""
from django.conf import settings
from django.db import models
from django.db.models import Q


class SystemSetting(models.Model):
    AUTO_PUBLISH = "recommendations.auto_publish"

    @classmethod
    def auto_publish_enabled(cls, organization):
        if not organization:
            return False
        return cls.objects.filter(organization=organization, setting_key=cls.AUTO_PUBLISH).values_list(
            "setting_value", flat=True
        ).first() is True


    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="system_settings",
    )
    setting_key = models.CharField(max_length=100)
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
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "setting_key"],
                condition=Q(organization__isnull=False),
                name="uq_sys_setting_org_key",
            ),
            models.UniqueConstraint(
                fields=["setting_key"],
                condition=Q(organization__isnull=True),
                name="uq_sys_setting_global_key",
            ),
        ]


class RiskDisclosure(models.Model):
    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="risk_disclosures",
    )
    version = models.CharField(max_length=32)
    title = models.CharField(max_length=200, default="Market Risk Disclosure")
    content = models.TextField(blank=True, default="")
    document_reference = models.CharField(max_length=255)
    effective_from = models.DateField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "risk_disclosures"
        ordering = ["-effective_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "version"],
                condition=Q(organization__isnull=False),
                name="uq_disclosure_org_version",
            ),
            models.UniqueConstraint(
                fields=["version"],
                condition=Q(organization__isnull=True),
                name="uq_disclosure_global_version",
            ),
        ]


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
