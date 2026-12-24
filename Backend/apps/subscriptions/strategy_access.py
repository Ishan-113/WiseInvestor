"""Restrict strategy-only resources for free/pending tenant investors."""
from rest_framework.permissions import BasePermission

from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from common.exceptions import SubscriptionRequiredError
from common.permissions import is_platform_super_admin


def restricted_strategy_memberships(user):
    return OrganizationMembership.objects.filter(
        user=user, is_active=True, organization__is_active=True,
        role__role_name__in=("USER", "ORG_MEMBER"),
        signup_plan__in=("FREE", "PENDING"),
    )


class HasStrategyPlan(BasePermission):
    def has_permission(self, request, view):
        org = resolve_request_organization(request, required=False)
        if is_platform_super_admin(request.user):
            return True
        memberships = restricted_strategy_memberships(request.user)
        if org is not None:
            memberships = memberships.filter(organization=org)
        # An unscoped query must not expose either Free tenant in a multi-org
        # account; an explicit authorized paid scope continues to work.
        if memberships.exists():
            raise SubscriptionRequiredError(
                message="Upgrade your subscription to unlock Strategies and Signals.",
            )
        return True
