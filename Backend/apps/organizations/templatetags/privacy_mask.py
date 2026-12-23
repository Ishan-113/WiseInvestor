"""Server-rendered display masks. Original values stay in authorized forms and storage."""
from ipaddress import ip_address
from django import template

register = template.Library()


@register.filter
def mask_email(value):
    if not value:
        return "-"
    local, sep, domain = str(value).rpartition("@")
    if not sep or not local or not domain:
        return "****"
    head, dot, suffix = domain.rpartition(".")
    masked_domain = (head[:1] + "***." + suffix) if dot and head and suffix.isalpha() else domain[:1] + "***"
    return local[:1] + "***@" + masked_domain


@register.filter
def mask_identity(value):
    return mask_email(value) if value and "@" in str(value) else value


@register.filter
def mask_ip(value):
    if not value:
        return "-"
    try:
        address = ip_address(str(value))
    except ValueError:
        return "****"
    if address.version == 4:
        first, _, _, last = str(address).split(".")
        return f"{first}.***.***.{last}"
    parts = address.exploded.split(":")
    return f"{parts[0]}:****:****:****:****:****:****:{parts[-1]}"


@register.filter
def mask_phone(value):
    if not value:
        return "-"
    digits = "".join(ch for ch in str(value) if ch.isdecimal())
    return "****" + digits[-4:] if len(digits) > 4 else "****"


def _can_unhide(context):
    request = context.get("request")
    if request is None:
        return False
    from apps.organizations.portal_utils import is_valid_superadmin_user
    return bool(request.user.is_authenticated and
                (context.get("is_org_admin") or is_valid_superadmin_user(request.user)))


def _unhidden(context):
    request = context.get("request")
    return bool(request and request.GET.get("unhide") == "1" and _can_unhide(context))


@register.simple_tag(takes_context=True)
def privacy_field(context, value, kind="email"):
    if _unhidden(context):
        return value if value else "-"
    masker = {"email": mask_email, "identity": mask_identity, "ip": mask_ip, "phone": mask_phone}[kind]
    return masker(value)


@register.simple_tag(takes_context=True)
def privacy_toggle(context):
    from django.utils.html import format_html
    if not _can_unhide(context):
        return ""
    request = context["request"]
    params = request.GET.copy()
    shown = _unhidden(context)
    if shown:
        params.pop("unhide", None)
    else:
        params["unhide"] = "1"
    url = "?" + params.urlencode()
    return format_html(
        '<div class="wi-table-actions" style="justify-content:flex-end"><a class="wi-btn wi-btn--ghost wi-btn--sm" href="{}">{}</a></div>',
        url, "Hide sensitive data" if shown else "Show sensitive data",
    )
