from django import template
from django.urls import reverse

register = template.Library()


@register.simple_tag(takes_context=True)
def information_url(context, name, **kwargs):
    if context.get("information_platform_scope"):
        return reverse(f"superadmin:{name}", kwargs=kwargs)
    kwargs["organization_slug"] = context["organization"].slug
    return reverse(f"org_portal:{name}", kwargs=kwargs)
