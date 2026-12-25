from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("recommendations", "0012_hybrid_research_run")]
    operations = [migrations.DeleteModel(name="WeightedRiskyRun")]

