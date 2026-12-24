import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0001_initial"),
        ("organizations", "0012_trading_pause"),
    ]

    operations = [
        migrations.CreateModel(
            name="SubscriptionPaymentRegister",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tier", models.CharField(choices=[("SILVER","Silver"),("GOLD","Gold"),("PLATINUM","Platinum")], max_length=12)),
                ("amount", models.DecimalField(max_digits=12, decimal_places=2)),
                ("currency", models.CharField(default="INR", max_length=8)),
                ("reference", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("status", models.CharField(choices=[("DEMO_COMPLETED","Demo completed (no charge)")], default="DEMO_COMPLETED", max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("membership", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="subscription_payment_register", to="organizations.organizationmembership")),
            ],
            options={
                "db_table": "subscription_payment_register",
                "verbose_name": "Subscription payment register",
                "verbose_name_plural": "Subscription Payment Register",
                "ordering": ["-created_at", "-pk"],
            },
        ),
        migrations.AddConstraint(
            model_name="subscriptionpaymentregister",
            constraint=models.UniqueConstraint(fields=["membership","tier"], name="uq_signup_demo_membership_tier"),
        ),
    ]
