from django.db import migrations


def grant_recommendation_creation(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")
    OrganizationMembership = apps.get_model("organizations", "OrganizationMembership")

    content_type, _ = ContentType.objects.get_or_create(
        app_label="recommendations",
        model="recommendation",
    )
    permission, _ = Permission.objects.get_or_create(
        content_type=content_type,
        codename="add_recommendation",
        defaults={"name": "Can add recommendation"},
    )
    research_analyst_group = Group.objects.filter(name="RESEARCH_ANALYST").first()
    if research_analyst_group is not None:
        research_analyst_group.permissions.add(permission)

    role_groups = {
        group.name: group
        for group in Group.objects.filter(
            name__in=(
                "ORG_ADMIN",
                "ADMIN",
                "RESEARCH_ANALYST",
                "SUPPORT",
                "ORG_MEMBER",
                "USER",
            )
        )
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
        ("organizations", "0002_organization_is_platform_org"),
        ("recommendations", "0003_alter_recommendation_category"),
    ]

    operations = [
        migrations.RunPython(
            grant_recommendation_creation,
            migrations.RunPython.noop,
        ),
    ]
