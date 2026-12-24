from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("organizations", "0014_enquiry_rejected")]
    operations = [
        migrations.CreateModel(
            name="LocalMemberAuthEgressCredential",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("credential_encrypted", models.TextField(editable=False)),
                ("verified_at", models.DateTimeField()),
                ("assignment", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="organizations.organizationegressassignment")),
            ],
        ),
    ]
