from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("recommendations", "0016_alter_recommendation_analysis_report")]
    operations = [migrations.AddField(model_name="recommendation", name="investor_defined_quantity", field=models.BooleanField(default=False))]
