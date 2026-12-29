"""Rename only the built-in platform organization; preserve tenant identities."""
from django.db import migrations


def rename_platform(apps, schema_editor):
    Organization = apps.get_model("organizations", "Organization")
    platforms = Organization.objects.using(schema_editor.connection.alias).filter(code__iexact="SUPERADMIN")
    platforms.filter(name="WiseInvestor SuperAdmin").update(name="Intuvane SuperAdmin")
    platforms.filter(name="WiseInvestor Platform").update(name="Intuvane Platform")


class Migration(migrations.Migration):
    dependencies = [("organizations", "0015_local_member_auth_egress")]
    operations = [migrations.RunPython(rename_platform, migrations.RunPython.noop)]
