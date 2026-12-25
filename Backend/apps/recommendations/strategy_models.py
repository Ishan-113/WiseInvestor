"""Tenant-scoped strategy registry and immutable analytical scan records."""
from django.core.exceptions import ValidationError
from django.db import models
from django.conf import settings


class StrategyDefinition(models.Model):
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT)
    code = models.SlugField(max_length=60)
    name = models.CharField(max_length=120)
    version = models.CharField(max_length=40, default="1")
    enabled = models.BooleanField(default=False)
    symbols = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="unique_org_strategy_code")]

    def __str__(self):
        return f"{self.organization.name}: {self.name}"


class StrategyAssignment(models.Model):
    strategy = models.ForeignKey(StrategyDefinition, on_delete=models.PROTECT, related_name="assignments")
    membership = models.ForeignKey("organizations.OrganizationMembership", on_delete=models.CASCADE)
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["strategy", "membership"], name="unique_strategy_membership")]

    def clean(self):
        if self.strategy_id and self.membership_id and self.strategy.organization_id != self.membership.organization_id:
            raise ValidationError("Strategy and member must belong to the same organization.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class StrategyScan(models.Model):
    """An input snapshot result, not an order or broker fill."""
    strategy = models.ForeignKey(StrategyDefinition, on_delete=models.PROTECT, related_name="scans")
    version = models.CharField(max_length=40)
    symbol = models.CharField(max_length=50)
    observed_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    source = models.CharField(max_length=120)
    result = models.JSONField()
    status = models.CharField(max_length=16, choices=[("rejected","Rejected"),("candidate","Candidate"),("published","Published")], default="rejected")
    published_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["strategy","symbol","observed_at"], name="unique_strategy_scan_time")]
        indexes = [models.Index(fields=["strategy","status","expires_at"], name="strategy_active_signals")]

    def __str__(self):
        return f"{self.strategy.code} {self.symbol} {self.observed_at}"


class StrategyPreference(models.Model):
    """Explicit investor selections; absence preserves existing access."""
    membership = models.OneToOneField("organizations.OrganizationMembership", on_delete=models.CASCADE)
    codes = models.JSONField(default=list)
    completed = models.BooleanField(default=True)
    initial_answers = models.JSONField(default=dict, blank=True)
    answers = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

class RadarPaperSession(models.Model):
    """Private local research aggregates; never a production signal or order."""
    strategy = models.ForeignKey(StrategyDefinition, on_delete=models.PROTECT, related_name="paper_sessions")
    day = models.DateField()
    observed_at = models.DateTimeField()
    summary = models.JSONField(default=dict)
    history = models.JSONField(default=list)
    imported_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["strategy", "day"], name="unique_radar_paper_session")]


class HybridResearchRun(models.Model):
    """Tenant-scoped published research evidence; not an assignable trading strategy."""
    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="hybrid_research_runs")
    fingerprint = models.CharField(max_length=64)
    version = models.CharField(max_length=40)
    scope = models.CharField(max_length=40)
    capital = models.PositiveIntegerField()
    start = models.DateField()
    end = models.DateField()
    summary = models.JSONField(default=dict)
    ledger = models.JSONField(default=list)
    published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "fingerprint"], name="unique_hybrid_research_run")]
