from django import template
from django.db import DatabaseError
from apps.organizations.models import TradingPause
from apps.organizations.risk_controls import PLATFORM, org_key, strategy_key

register = template.Library()


@register.simple_tag(takes_context=True)
def portal_risk_warning(context):
    organization=context.get("organization")
    labels={PLATFORM:"Platform"}
    if organization:
        labels[org_key(organization.pk)]="Organization"
        labels[strategy_key(organization.pk)]="V55 Long"
    try:
        keys=TradingPause.objects.filter(key__in=labels,active=True).values_list("key",flat=True)
        return ", ".join(labels[k] for k in keys)
    except DatabaseError:
        return "Risk-control status unavailable"
