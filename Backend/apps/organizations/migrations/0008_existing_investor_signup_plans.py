from django.db import migrations
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone


STAFF_ROLES = ("SUPER_ADMIN", "ORG_ADMIN", "ADMIN", "RESEARCH_ANALYST", "SUPPORT")


def mark_existing_investors(apps, schema_editor):
    alias = schema_editor.connection.alias
    memberships = apps.get_model("organizations", "OrganizationMembership").objects.using(alias)
    global_roles = apps.get_model("accounts", "UserRole").objects.using(alias)
    subscriptions = apps.get_model("subscriptions", "UserSubscription").objects.using(alias)
    now = timezone.now()

    staff_memberships = memberships.filter(
        user_id=OuterRef("user_id"),
        is_active=True,
        organization__is_active=True,
        role__role_name__in=STAFF_ROLES,
    )
    staff_roles = global_roles.filter(
        user_id=OuterRef("user_id"), role__role_name__in=STAFF_ROLES,
    )
    active_plans = subscriptions.filter(
        user_id=OuterRef("user_id"), status="ACTIVE",
        start_date__lte=now, end_date__gt=now,
    ).filter(
        Q(subscription_plan__organization_id=OuterRef("organization_id"))
        | Q(subscription_plan__organization__isnull=True)
    )

    memberships.filter(
        signup_plan="", is_active=True, organization__is_active=True,
        organization__is_platform_org=False,
        role__role_name__in=("USER", "ORG_MEMBER"),
        user__is_active=True, user__is_verified=True,
        user__is_staff=False, user__is_superuser=False,
    ).filter(
        ~Exists(staff_memberships), ~Exists(staff_roles), ~Exists(active_plans),
    ).update(signup_plan="PENDING")


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0007_signup_plan"),
        ("subscriptions", "0002_subscriptionplan_organization"),
    ]

    operations = [
        # A reverse cannot distinguish backfilled rows from new pending signups.
        migrations.RunPython(mark_existing_investors, migrations.RunPython.noop),
    ]
