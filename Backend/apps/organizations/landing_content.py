"""Allowlisted public landing content in the tenant's existing settings JSON."""
import re
from pathlib import PurePosixPath

from django.urls import reverse


# Field name, editor label, maximum number of characters.
COPY_FIELDS = (
    ("hero_eyebrow", "Hero small heading", 70),
    ("hero_title", "Hero headline", 120),
    ("features_title", "Feature section heading", 90),
    ("portfolio_title", "Portfolio card title", 60),
    ("portfolio_text", "Portfolio card description", 180),
    ("research_title", "Research card title", 60),
    ("research_text", "Research card description", 180),
    ("strategies_title", "Strategies card title", 60),
    ("strategies_text", "Strategies card description", 180),
    ("reviews_title", "Customer review card title", 60),
    ("reviews_text", "Customer review card description", 180),
    ("footer_text", "Footer description", 250),
)


DEFAULT_BRAND_COLOR = "#006B60"


def public_brand_color(organization):
    settings_dict = organization.settings if isinstance(organization.settings, dict) else {}
    color = settings_dict.get("brand_color")
    return color.upper() if isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color) else DEFAULT_BRAND_COLOR


def public_landing_copy(organization):
    settings_dict = organization.settings if isinstance(organization.settings, dict) else {}
    raw = settings_dict.get("landing_copy", {})
    if not isinstance(raw, dict):
        return {}
    return {
        key: raw[key].strip()[:limit]
        for key, _, limit in COPY_FIELDS
        if isinstance(raw.get(key), str) and raw[key].strip()
    }


def uploaded_logo_path(organization):
    settings_dict = organization.settings if isinstance(organization.settings, dict) else {}
    path = settings_dict.get("landing_logo_path")
    expected = rf"organization_landing/{organization.pk}/[a-f0-9]{{32}}\.png"
    return path if isinstance(path, str) and re.fullmatch(expected, path) else ""


def uploaded_logo_url(organization):
    path = uploaded_logo_path(organization)
    if not path:
        return ""
    url = reverse("organizations:landing-logo", kwargs={"slug": organization.slug})
    return f"{url}?v={PurePosixPath(path).stem}"
