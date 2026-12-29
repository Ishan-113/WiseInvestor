"""Update only the exact legacy default catalog help text."""
from django.db import migrations


def rename_catalog_copy(apps, schema_editor):
    Broker = apps.get_model("brokers", "Broker")
    for broker in Broker.objects.using(schema_editor.connection.alias).filter(broker_code="DHAN").iterator():
        config = broker.configuration or {}
        if not isinstance(config, dict) or not isinstance(config.get("setup_fields"), list):
            continue
        changed = False
        for field in config["setup_fields"]:
            if isinstance(field, dict) and field.get("help_text") == "Friendly label shown in your WiseInvestor account list.":
                field["help_text"] = "Friendly label shown in your Intuvane account list."
                changed = True
        if changed:
            broker.configuration = config
            broker.save(using=schema_editor.connection.alias, update_fields=["configuration"])


class Migration(migrations.Migration):
    dependencies = [("brokers", "0006_activate_dhan_catalog")]
    operations = [migrations.RunPython(rename_catalog_copy, migrations.RunPython.noop)]
