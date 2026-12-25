from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("recommendations", "0010_radar_paper_session")]
    operations = [migrations.CreateModel(name="WeightedRiskyRun", fields=[
        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
        ("fingerprint", models.CharField(max_length=64)),
        ("version", models.CharField(max_length=40)),
        ("source", models.CharField(max_length=40)),
        ("start", models.DateField()), ("end", models.DateField()),
        ("summary", models.JSONField(default=dict)),
        ("diagnostics", models.JSONField(default=list)),
        ("ledger", models.JSONField(default=list)),
        ("created_at", models.DateTimeField(auto_now_add=True)),
        ("organization", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="weighted_risky_runs", to="organizations.organization")),
    ], options={"constraints":[models.UniqueConstraint(fields=("organization","fingerprint"),name="unique_weighted_risky_run")]})]
