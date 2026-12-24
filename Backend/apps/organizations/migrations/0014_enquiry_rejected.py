from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("organizations", "0013_enquiry_created_organization")]

    operations = [
        migrations.AlterField(
            model_name="organizationenquiry",
            name="status",
            field=models.CharField(
                choices=[("NEW", "New"), ("CONTACTED", "Contacted"),
                         ("CLOSED", "Closed"), ("REJECTED", "Rejected")],
                default="NEW", max_length=12,
            ),
        ),
    ]
