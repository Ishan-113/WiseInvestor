"""Tenant-scoped forms for Organization Portal information management."""
import json

from django import forms
from django.core.exceptions import ValidationError

from apps.configuration.models import RiskDisclosure
from apps.information.content_blocks import validate_content_blocks
from apps.information.editor import (
    content_blocks_to_editor_html,
    extract_supplemental_blocks,
    html_to_content_blocks,
    merge_editor_and_supplemental_blocks,
    parse_supplemental_blocks_json,
)
from apps.information.models import InformationFAQ, InformationPage, PublicAnnouncement


class InformationPageForm(forms.ModelForm):
    editor_mode = forms.CharField(
        required=False,
        initial="rich_text",
        widget=forms.HiddenInput(),
    )
    editor_html = forms.CharField(
        required=False,
        label="Content",
        widget=forms.Textarea(
            attrs={
                "class": "wi-textarea",
                "rows": 14,
                "placeholder": "Write page content in plain English. Blank lines separate paragraphs.",
            }
        ),
    )
    supplemental_blocks_json = forms.CharField(
        required=False,
        widget=forms.HiddenInput(),
    )

    class Meta:
        model = InformationPage
        fields = ["title", "summary", "content_blocks", "effective_from", "display_order"]
        widgets = {
            "title": forms.TextInput(
                attrs={"class": "wi-input", "placeholder": "Page title"}
            ),
            "summary": forms.Textarea(
                attrs={
                    "class": "wi-textarea",
                    "rows": 3,
                    "placeholder": "Short summary shown on the public hub and in search results.",
                }
            ),
            "content_blocks": forms.HiddenInput(),
            "effective_from": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"class": "wi-input", "type": "date"},
            ),
            "display_order": forms.NumberInput(
                attrs={"class": "wi-input", "min": "0"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["content_blocks"].required = False
        existing_blocks = (
            self.instance.content_blocks
            if self.instance and isinstance(self.instance.content_blocks, list)
            else []
        )
        if not self.is_bound:
            self.initial["editor_mode"] = "rich_text"
            self.initial["editor_html"] = content_blocks_to_editor_html(existing_blocks)
            self.initial["supplemental_blocks_json"] = json.dumps(
                extract_supplemental_blocks(existing_blocks)
            )
        elif (self.data.get("editor_mode") or "").strip() != "rich_text":
            # Keep editor fields synced if an older/direct JSON payload failed validation elsewhere.
            raw_blocks = self.data.get("content_blocks")
            parsed_blocks = existing_blocks
            if raw_blocks:
                try:
                    candidate = json.loads(raw_blocks)
                    if isinstance(candidate, list):
                        parsed_blocks = candidate
                except (TypeError, ValueError):
                    pass
            mutable_initial = dict(self.initial)
            mutable_initial["editor_html"] = content_blocks_to_editor_html(parsed_blocks)
            mutable_initial["supplemental_blocks_json"] = json.dumps(
                extract_supplemental_blocks(parsed_blocks)
            )
            self.initial = mutable_initial

    def clean_content_blocks(self):
        return self.cleaned_data.get("content_blocks") or []

    def clean(self):
        cleaned_data = super().clean()
        mode = (cleaned_data.get("editor_mode") or "").strip()
        if mode == "rich_text":
            raw_html = cleaned_data.get("editor_html") or ""
            raw_supp = cleaned_data.get("supplemental_blocks_json") or ""
            try:
                prose_blocks = html_to_content_blocks(raw_html)
                supplemental_blocks = parse_supplemental_blocks_json(raw_supp)
                merged_blocks = merge_editor_and_supplemental_blocks(
                    prose_blocks, supplemental_blocks
                )
            except ValidationError as exc:
                self.add_error("editor_html", exc)
            else:
                cleaned_data["content_blocks"] = merged_blocks
        else:
            blocks = cleaned_data.get("content_blocks") or []
            try:
                validate_content_blocks(blocks)
            except ValidationError as exc:
                self.add_error("content_blocks", exc)
        return cleaned_data


class InformationFAQForm(forms.ModelForm):
    class Meta:
        model = InformationFAQ
        fields = ["question", "answer", "category", "display_order"]
        widgets = {
            "question": forms.TextInput(
                attrs={"class": "wi-input", "placeholder": "Question"}
            ),
            "answer": forms.Textarea(
                attrs={"class": "wi-textarea", "rows": 4, "placeholder": "Answer"}
            ),
            "category": forms.TextInput(
                attrs={"class": "wi-input", "placeholder": "General"}
            ),
            "display_order": forms.NumberInput(
                attrs={"class": "wi-input", "min": "0"}
            ),
        }


class PublicAnnouncementForm(forms.ModelForm):
    class Meta:
        model = PublicAnnouncement
        fields = ["title", "summary", "content_blocks", "expires_at", "display_order"]
        widgets = {
            "title": forms.TextInput(
                attrs={"class": "wi-input", "placeholder": "Announcement title"}
            ),
            "summary": forms.Textarea(
                attrs={"class": "wi-textarea", "rows": 3, "placeholder": "Summary"}
            ),
            "content_blocks": forms.Textarea(
                attrs={
                    "class": "wi-textarea wi-font-mono",
                    "rows": 10,
                    "placeholder": '[{"type": "paragraph", "text": "Announcement details."}]',
                }
            ),
            "expires_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"class": "wi-input", "type": "datetime-local"},
            ),
            "display_order": forms.NumberInput(
                attrs={"class": "wi-input", "min": "0"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["expires_at"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
        ]

    def clean_content_blocks(self):
        return self.cleaned_data.get("content_blocks") or []


class RiskDisclosureForm(forms.ModelForm):
    class Meta:
        model = RiskDisclosure
        fields = [
            "version",
            "title",
            "content",
            "document_reference",
            "effective_from",
            "is_active",
        ]
        widgets = {
            "version": forms.TextInput(
                attrs={"class": "wi-input", "placeholder": "e.g. 2026.1"}
            ),
            "title": forms.TextInput(
                attrs={"class": "wi-input", "placeholder": "Market Risk Disclosure"}
            ),
            "content": forms.Textarea(
                attrs={"class": "wi-textarea", "rows": 8, "placeholder": "Disclosure text"}
            ),
            "document_reference": forms.TextInput(
                attrs={"class": "wi-input", "placeholder": "Document reference"}
            ),
            "effective_from": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"class": "wi-input", "type": "date"},
            ),
            "is_active": forms.CheckboxInput(attrs={"class": "wi-checkbox"}),
        }

    def __init__(self, *args, organization=None, **kwargs):
        self.organization = organization
        super().__init__(*args, **kwargs)
        if not self.instance.pk and not self.is_bound:
            self.initial.setdefault("is_active", False)

    def clean_version(self):
        version = (self.cleaned_data.get("version") or "").strip()
        if version and self.organization is not None:
            qs = RiskDisclosure.objects.filter(
                organization=self.organization, version__iexact=version
            )
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError(
                    "This disclosure version already exists for your organization."
                )
        return version

    def clean(self):
        cleaned_data = super().clean()
        is_active = bool(cleaned_data.get("is_active"))
        content = (cleaned_data.get("content") or "").strip()
        title = (cleaned_data.get("title") or "").strip()
        document_reference = (cleaned_data.get("document_reference") or "").strip()

        if is_active:
            if not content:
                self.add_error(
                    "content",
                    "Disclosure content is required before activating a risk disclosure.",
                )
            if not title:
                self.add_error(
                    "title",
                    "A disclosure title is required before activating a risk disclosure.",
                )
            if not document_reference:
                self.add_error(
                    "document_reference",
                    "A document reference is required before activating a risk disclosure.",
                )
        return cleaned_data
