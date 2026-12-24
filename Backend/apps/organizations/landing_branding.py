"""Organization administrators can customise only their own public landing page."""
from io import BytesIO
import re
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from django import forms
from django.contrib import messages
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.decorators.http import require_safe

from apps.audit.services import log_admin_action
from apps.organizations.landing_content import (COPY_FIELDS, DEFAULT_BRAND_COLOR, public_brand_color, public_landing_copy, uploaded_logo_path)
from apps.organizations.models import Organization
from apps.organizations.portal_utils import OrganizationPortalMixin
from apps.organizations.serializers import PublicOrganizationSerializer
from common.utilities import get_client_ip


class LandingCustomizationForm(forms.Form):
    logo = forms.FileField(
        required=False,
        label="Logo image",
        help_text="PNG, JPEG or WebP, up to 2 MB and 1024 × 1024 pixels. Saved as a safe PNG.",
        widget=forms.ClearableFileInput(attrs={"class": "wi-input", "accept": "image/png,image/jpeg,image/webp"}),
    )
    remove_logo = forms.BooleanField(required=False, label="Remove current logo on save")
    brand_color = forms.CharField(
        required=False, max_length=64, label="Organization theme color",
        help_text="Choose the primary color for your investor landing and workspace. Text contrast is adjusted automatically.",
        widget=forms.TextInput(attrs={"type": "color", "class": "wi-input", "style": "height:48px;max-width:100px"}),
    )

    def clean_brand_color(self):
        value = self.cleaned_data.get("brand_color", "").strip()
        if value and not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise forms.ValidationError("Choose a valid hex color (#RRGGBB).")
        return value.upper() if value else DEFAULT_BRAND_COLOR
    welcome_message = forms.CharField(
        required=False, max_length=250, label="Hero introductory text",
        widget=forms.Textarea(attrs={"class": "wi-textarea", "rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for key, label, limit in COPY_FIELDS:
            widget = (
                forms.Textarea(attrs={"class": "wi-textarea", "rows": 2})
                if key.endswith("_text") else forms.TextInput(attrs={"class": "wi-input"})
            )
            self.fields[key] = forms.CharField(
                required=False, max_length=limit, label=label, widget=widget
            )

    def clean_logo(self):
        upload = self.cleaned_data["logo"]
        if not upload:
            return None
        if upload.size > 2 * 1024 * 1024:
            raise forms.ValidationError("Logo must be no more than 2 MB.")
        try:
            with Image.open(upload) as image:
                if image.format not in {"PNG", "JPEG", "WEBP"}:
                    raise ValueError("Unsupported image format")
                if max(image.size) > 1024 or min(image.size) < 1:
                    raise ValueError("Invalid image dimensions")
                if getattr(image, "n_frames", 1) != 1:
                    raise ValueError("Animated images are not supported")
                converted = image.convert("RGBA")
                # Re-encode pixel data only, never store the original upload or metadata.
                converted.info.clear()
                buffer = BytesIO()
                converted.save(buffer, format="PNG")
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise forms.ValidationError(
                "Upload a valid, non-animated PNG, JPEG or WebP logo within 1024 × 1024 pixels."
            )
        if buffer.tell() > 5 * 1024 * 1024:
            raise forms.ValidationError("Encoded logo is too large.")
        return buffer.getvalue()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("remove_logo") and cleaned.get("logo"):
            raise forms.ValidationError("Choose either upload a replacement or remove the logo.")
        return cleaned


class OrganizationLandingCustomizationView(OrganizationPortalMixin, View):
    require_org_admin = True
    required_permissions = ("organizations.change_organization",)
    template_name = "organization/customise_landing.html"

    def _render(self, request, form):
        if self.organization.is_platform_org:
            return HttpResponseForbidden("Only a tenant landing page can be customised here.")
        return render(request, self.template_name, {
            **self.get_context_data(),
            "active_nav": "org_customise_landing",
            "page_title": "Customise landing page",
            "form": form,
            "logo_url": PublicOrganizationSerializer(self.organization).data["logo_url"],
        })

    def get(self, request, organization_slug):
        settings_dict = self.organization.settings if isinstance(self.organization.settings, dict) else {}
        return self._render(request, LandingCustomizationForm(initial={
            **public_landing_copy(self.organization),
            "brand_color": public_brand_color(self.organization),
            "welcome_message": settings_dict.get("welcome_message", ""),
        }))

    def post(self, request, organization_slug):
        if self.organization.is_platform_org:
            return HttpResponseForbidden("Only a tenant landing page can be customised here.")
        if request.POST.get("action") == "remove_logo":
            with transaction.atomic():
                org = Organization.objects.select_for_update().get(pk=self.organization.pk)
                previous = uploaded_logo_path(org)
                settings_dict = dict(org.settings) if isinstance(org.settings, dict) else {}
                settings_dict.pop("landing_logo_path", None)
                settings_dict.pop("logo_url", None)
                org.settings = settings_dict
                org.save(update_fields=["settings", "updated_at"])
                if previous:
                    transaction.on_commit(lambda: default_storage.delete(previous), robust=True)
                log_admin_action(
                    actor=request.user, action="ORG_LANDING_LOGO_REMOVED", entity_type="Organization",
                    entity_id=org.pk, organization=org, ip_address=get_client_ip(request),
                )
            messages.success(request, "Organization logo removed. Refresh your investor portal.")
            return redirect("org_portal:customise_landing", organization_slug=organization_slug)
        form = LandingCustomizationForm(request.POST, request.FILES)
        if not form.is_valid():
            return self._render(request, form)
        cleaned = form.cleaned_data
        with transaction.atomic():
            org = Organization.objects.select_for_update().get(pk=self.organization.pk)
            settings_dict = dict(org.settings) if isinstance(org.settings, dict) else {}
            previous = uploaded_logo_path(org)
            settings_dict["brand_color"] = cleaned["brand_color"]
            settings_dict["landing_copy"] = {
                key: cleaned[key] for key, _, _ in COPY_FIELDS if cleaned[key]
            }
            if cleaned["welcome_message"]:
                settings_dict["welcome_message"] = cleaned["welcome_message"]
            else:
                settings_dict.pop("welcome_message", None)
            if cleaned["logo"]:
                path = f"organization_landing/{org.pk}/{uuid4().hex}.png"
                settings_dict["landing_logo_path"] = default_storage.save(path, ContentFile(cleaned["logo"]))
            elif cleaned["remove_logo"]:
                settings_dict.pop("landing_logo_path", None)
                settings_dict.pop("logo_url", None)
            org.settings = settings_dict
            org.save(update_fields=["settings", "updated_at"])
            if previous and (cleaned["remove_logo"] or cleaned["logo"]):
                transaction.on_commit(lambda: default_storage.delete(previous), robust=True)
            log_admin_action(
                actor=request.user, action="ORG_LANDING_CUSTOMIZED", entity_type="Organization",
                entity_id=org.pk, organization=org,
                after_data={"customized_fields": sorted(settings_dict["landing_copy"])},
                ip_address=get_client_ip(request),
            )
        messages.success(request, "Landing page customization saved.")
        return redirect("org_portal:customise_landing", organization_slug=organization_slug)


@require_safe
def public_landing_logo(request, slug):
    # Only the current validated image for an active, exact public tenant is served.
    org = get_object_or_404(Organization, slug=slug, is_active=True, is_platform_org=False)
    path = uploaded_logo_path(org)
    if not path or not default_storage.exists(path):
        raise Http404("Landing logo not available.")
    response = FileResponse(default_storage.open(path, "rb"), content_type="image/png")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "no-store"
    return response
