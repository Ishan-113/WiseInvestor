from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("brokers", "0005_userbrokeraccount_api_key_encrypted_and_more"),
        ("organizations", "0005_organization_egress"),
    ]
    operations = [
        migrations.CreateModel(
            name="LocalZerodhaEgressCredential",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("credential_encrypted", models.TextField(editable=False)),
                ("verified_at", models.DateTimeField()),
                ("account", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="brokers.userbrokeraccount")),
                ("assignment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="organizations.organizationegressassignment")),
            ],
        ),
    ]
