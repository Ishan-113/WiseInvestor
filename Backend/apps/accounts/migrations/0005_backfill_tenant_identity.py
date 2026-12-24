from django.db import migrations


def backfill(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    Membership = apps.get_model("organizations", "OrganizationMembership")
    using = schema_editor.connection.alias
    for user in User.objects.using(using).filter(is_superuser=False, account_organization_id__isnull=True).iterator():
        if user.user_roles.using(using).filter(role__role_name="SUPER_ADMIN").exists():
            continue
        ids = list(Membership.objects.using(using).filter(
            user_id=user.pk, organization__is_platform_org=False
        ).values_list("organization_id", flat=True).distinct()[:2])
        if len(ids) == 1:
            User.objects.using(using).filter(pk=user.pk).update(account_organization_id=ids[0])


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0004_remove_user_uq_users_mobile_nonempty_and_more"),
        ("organizations", "0015_local_member_auth_egress"),
    ]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
