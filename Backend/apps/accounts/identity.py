"""Tenant-specific identity and authentication resolution."""
from django.db.models import Q
from apps.accounts.models import User


def identity_candidates(*, organization=None, queryset=None, **filters):
    qs = User.objects.all() if queryset is None else queryset
    qs = qs.filter(**filters)
    from apps.organizations.models import OrganizationMembership
    if organization is not None:
        org_id = getattr(organization, "pk", organization)
        member_ids = OrganizationMembership.objects.filter(organization_id=org_id).values("user_id")
        qs = qs.filter(
            Q(account_organization_id=org_id) |
            Q(account_organization_id__isnull=True, pk__in=member_ids)
        )
    else:
        active_ids = OrganizationMembership.objects.filter(is_active=True, organization__is_active=True).values("user_id")
        qs = qs.filter(Q(account_organization_id__isnull=True) | Q(pk__in=active_ids))
    return qs


def find_identity(*, organization=None, queryset=None, **filters):
    # Never use .first() when the mailbox can represent multiple accounts.
    rows = list(identity_candidates(organization=organization, queryset=queryset, **filters)[:2])
    return rows[0] if len(rows) == 1 else None


def otp_identity(user):
    # Existing unscoped fixture/platform identities keep their legacy OTP keys.
    if user.account_organization_id is None:
        return user.email
    return f"{user.email}|tenant:{user.account_organization_id}|user:{user.pk}"
