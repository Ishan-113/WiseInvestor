"""Tenant-scoped execution IP inventory, allocation and request status."""
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.organizations.models import (
    OrganizationEgressAssignment,
    OrganizationEgressEndpoint,
    OrganizationMembership,
)

_PLAN_TIERS = ("SILVER", "GOLD", "PLATINUM")


def _reservations():
    return OrganizationEgressAssignment.objects.filter(released_at__isnull=True)


def eligible_for_static_ip(membership):
    if (
        membership.role.role_name not in ("USER", "ORG_MEMBER")
        or not membership.user.is_active
        or not membership.user.is_verified
        or not membership.is_active
        or not membership.organization.is_active
        or membership.organization.is_platform_org
    ):
        return False
    if membership.signup_plan == "FREE":
        return False
    if membership.signup_plan in _PLAN_TIERS:
        return True
    from apps.subscriptions.models import UserSubscription

    now = timezone.now()
    return UserSubscription.objects.filter(
        user_id=membership.user_id, status=UserSubscription.Status.ACTIVE,
        start_date__lte=now, end_date__gt=now,
    ).filter(
        Q(subscription_plan__organization_id=membership.organization_id)
        | Q(subscription_plan__organization__isnull=True)
    ).exists()


def assigned_public_ip(membership):
    if membership.signup_plan == "FREE":
        return None
    return _reservations().filter(
        membership=membership,
        endpoint__organization_id=membership.organization_id,
        endpoint__is_active=True,
    ).values_list("endpoint__public_ip", flat=True).first()


def pending_static_ip_requests(organization):
    return OrganizationMembership.objects.filter(
        organization=organization, is_active=True, user__is_active=True,
        static_ip_requested_at__isnull=False,
    ).exclude(signup_plan="FREE").exclude(
        pk__in=_reservations().filter(endpoint__is_active=True,
            endpoint__organization=organization).values("membership_id"),
    ).select_related("user").order_by("static_ip_requested_at", "pk")


def clear_static_ip_request(membership_id):
    OrganizationMembership.objects.filter(
        pk=membership_id, static_ip_requested_at__isnull=False,
    ).update(static_ip_requested_at=None)


@transaction.atomic
def reserve_static_ip(membership_id):
    """Reserve at most one enabled, free IP; all choices stay within the tenant."""
    membership = OrganizationMembership.objects.select_for_update().get(pk=membership_id)
    if _reservations().filter(membership=membership).exists():
        return assigned_public_ip(membership)
    if not eligible_for_static_ip(membership):
        return None

    skipped = []
    while True:
        endpoint = OrganizationEgressEndpoint.objects.select_for_update().filter(
            organization_id=membership.organization_id, is_active=True,
        ).exclude(pk__in=_reservations().values("endpoint_id")).exclude(
            pk__in=skipped,
        ).order_by("pk").first()
        if endpoint is None:
            return None
        try:
            with transaction.atomic():
                OrganizationEgressAssignment.objects.create(
                    membership=membership, endpoint=endpoint,
                )
        except IntegrityError:
            # A concurrent manual or automatic caller may have claimed it.
            if _reservations().filter(membership=membership).exists():
                return assigned_public_ip(membership)
            skipped.append(endpoint.pk)
        else:
            clear_static_ip_request(membership.pk)
            return endpoint.public_ip


def static_ip_status(membership, *, request_ip=False):
    if membership is None:
        return {"status": "unavailable", "ip": None}
    public_ip = assigned_public_ip(membership)
    if public_ip:
        return {"status": "assigned", "ip": public_ip}
    if not eligible_for_static_ip(membership):
        return {"status": "not_eligible", "ip": None}
    if request_ip and membership.static_ip_requested_at is None:
        OrganizationMembership.objects.filter(
            pk=membership.pk, static_ip_requested_at__isnull=True,
        ).update(static_ip_requested_at=timezone.now())
        return {"status": "requested", "ip": None}
    return {
        "status": "requested" if membership.static_ip_requested_at else "available",
        "ip": None,
    }
