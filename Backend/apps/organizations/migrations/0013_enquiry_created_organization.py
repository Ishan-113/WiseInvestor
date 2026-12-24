from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("organizations", "0012_trading_pause")]

    operations = [
        migrations.AddField(
            model_name="organizationenquiry",
            name="created_organization",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="source_enquiries", to="organizations.organization",
            ),
        ),
    ]
