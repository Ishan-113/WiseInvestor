from django.db import migrations


PERMISSION_SPECS = (
    ("information", "informationpage", "view_informationpage", "Can view information page"),
    ("information", "informationpage", "add_informationpage", "Can add information page"),
    ("information", "informationpage", "change_informationpage", "Can change information page"),
    ("information", "informationfaq", "view_informationfaq", "Can view information faq"),
    ("information", "informationfaq", "add_informationfaq", "Can add information faq"),
    ("information", "informationfaq", "change_informationfaq", "Can change information faq"),
    ("information", "publicannouncement", "view_publicannouncement", "Can view public announcement"),
    ("information", "publicannouncement", "add_publicannouncement", "Can add public announcement"),
    ("information", "publicannouncement", "change_publicannouncement", "Can change public announcement"),
    ("configuration", "riskdisclosure", "view_riskdisclosure", "Can view risk disclosure"),
    ("configuration", "riskdisclosure", "add_riskdisclosure", "Can add risk disclosure"),
    ("configuration", "riskdisclosure", "change_riskdisclosure", "Can change risk disclosure"),
)


def grant_information_management_permissions(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")
    OrganizationMembership = apps.get_model("organizations", "OrganizationMembership")

    permissions = []
    for app_label, model, codename, name in PERMISSION_SPECS:
        content_type, _ = ContentType.objects.get_or_create(
            app_label=app_label,
            model=model,
        )
        permission, _ = Permission.objects.get_or_create(
            content_type=content_type,
            codename=codename,
            defaults={"name": name},
        )
        permissions.append(permission)

    for group_name in ("ORG_ADMIN", "ADMIN"):
        group = Group.objects.filter(name=group_name).first()
        if group is not None:
            group.permissions.add(*permissions)

    role_groups = {
        group.name: group
        for group in Group.objects.filter(name__in=("ORG_ADMIN", "ADMIN"))
    }
    memberships = OrganizationMembership.objects.filter(
        is_active=True,
        organization__is_active=True,
        role__role_name__in=role_groups,
    ).select_related("role", "user")
    for membership in memberships.iterator():
        group = role_groups.get(membership.role.role_name)
        if group is not None:
            membership.user.groups.add(group)


class Migration(migrations.Migration):

    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("organizations", "0003_grant_research_analyst_recommendation_add"),
        ("information", "0002_remove_informationpage_uq_info_page_slug_version_and_more"),
        ("configuration", "0002_riskdisclosure_organization_and_more"),
    ]

    operations = [
        migrations.RunPython(
            grant_information_management_permissions,
            migrations.RunPython.noop,
        ),
    ]
