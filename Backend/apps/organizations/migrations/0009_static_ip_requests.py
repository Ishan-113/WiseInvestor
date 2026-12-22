from django.db import migrations, models
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone


def reserve_for_existing_investors(apps, schema_editor):
    alias = schema_editor.connection.alias
    memberships = apps.get_model("organizations", "OrganizationMembership").objects.using(alias)
    endpoints = apps.get_model("organizations", "OrganizationEgressEndpoint").objects.using(alias)
    assigned = apps.get_model("organizations", "OrganizationEgressAssignment").objects.using(alias)
    subscriptions = apps.get_model("subscriptions", "UserSubscription").objects.using(alias)
    now = timezone.now()
    active = assigned.filter(released_at__isnull=True)
    paid_here = subscriptions.filter(
        user_id=OuterRef("user_id"), status="ACTIVE", start_date__lte=now, end_date__gt=now,
    ).filter(
        Q(subscription_plan__organization_id=OuterRef("organization_id"))
        | Q(subscription_plan__organization__isnull=True)
    )
    eligible = memberships.filter(
        is_active=True, user__is_active=True, user__is_verified=True,
        organization__is_active=True, organization__is_platform_org=False,
        role__role_name__in=("USER", "ORG_MEMBER"),
    ).filter(
        Q(signup_plan__in=("SILVER", "GOLD", "PLATINUM")) | Exists(paid_here)
    ).exclude(
        pk__in=active.values("membership_id"),
    ).order_by("pk")
    for member_id, organization_id in list(eligible.values_list("pk", "organization_id")):
        endpoint_id = endpoints.filter(
            organization_id=organization_id, is_active=True,
        ).exclude(pk__in=active.values("endpoint_id")).order_by("pk").values_list("pk", flat=True).first()
        if endpoint_id is not None:
            assigned.create(endpoint_id=endpoint_id, membership_id=member_id)


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0008_existing_investor_signup_plans"),
    ]

    operations = [
        migrations.AddField(
            model_name="organizationmembership",
            name="static_ip_requested_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        # Do not release existing reservations on rollback.
        migrations.RunPython(reserve_for_existing_investors, migrations.RunPython.noop),
    ]
