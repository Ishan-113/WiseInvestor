from django.db import migrations,models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[("recommendations","0011_weighted_risky_run")]
    operations=[migrations.CreateModel(name="HybridResearchRun",fields=[
        ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
        ("fingerprint",models.CharField(max_length=64)),("version",models.CharField(max_length=40)),
        ("scope",models.CharField(max_length=40)),("capital",models.PositiveIntegerField()),
        ("start",models.DateField()),("end",models.DateField()),("summary",models.JSONField(default=dict)),
        ("ledger",models.JSONField(default=list)),("published",models.BooleanField(default=False)),
        ("created_at",models.DateTimeField(auto_now_add=True)),
        ("organization",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="hybrid_research_runs",to="organizations.organization"))
    ],options={"constraints":[models.UniqueConstraint(fields=("organization","fingerprint"),name="unique_hybrid_research_run")]})]

