"""Django Forms for Super Admin and Organization Portals."""
import json
import re

from django import forms
from django.contrib.auth.models import Permission
from django.contrib.auth.password_validation import validate_password
from django.utils.text import slugify

from apps.accounts.models import Role, User
from apps.organizations.models import Organization


class PortalEmailLoginForm(forms.Form):
    email = forms.EmailField(
        label="Email Address",
        widget=forms.EmailInput(
            attrs={"class": "wi-input", "placeholder": "admin@wiseinvestor.in", "autocomplete": "email"}
        ),
    )
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(
            attrs={"class": "wi-input", "placeholder": "Enter password", "autocomplete": "current-password"}
        ),
    )
    remember_me = forms.BooleanField(required=False, initial=False)


class PortalPasswordResetRequestForm(forms.Form):
    email = forms.EmailField(
        label="Account Email Address",
        widget=forms.EmailInput(
            attrs={"class": "wi-input", "placeholder": "you@company.com", "autocomplete": "email"}
        ),
    )


class PasswordSetupForm(forms.Form):
    new_password1 = forms.CharField(
        label="New Password",
        widget=forms.PasswordInput(
            attrs={"class": "wi-input", "placeholder": "Minimum 8 characters", "autocomplete": "new-password"}
        ),
    )
    new_password2 = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput(
            attrs={"class": "wi-input", "placeholder": "Repeat password", "autocomplete": "new-password"}
        ),
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("new_password1")
        p2 = cleaned.get("new_password2")
        if p1 and p2 and p1 != p2:
            self.add_error("new_password2", "Passwords do not match.")
        elif p1:
            validate_password(p1, user=self.user)
        return cleaned


class SuperAdminOrgCreateForm(forms.Form):
    name = forms.CharField(
        max_length=150,
        label="Organization Name",
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "ABC Securities"}),
    )
    code = forms.CharField(
        max_length=32,
        required=False,
        label="Organization Code",
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "ABCSEC (optional)"}),
    )
    slug = forms.SlugField(
        max_length=80,
        required=False,
        label="Organization Slug (URL Username)",
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "abcsecurities"}),
    )
    contact_email = forms.EmailField(
        required=False,
        label="Contact Email",
        widget=forms.EmailInput(attrs={"class": "wi-input", "placeholder": "contact@abcsecurities.in"}),
    )
    description = forms.CharField(
        required=False,
        label="Organization Details",
        widget=forms.Textarea(attrs={"class": "wi-textarea", "rows": 3}),
    )
    is_active = forms.BooleanField(required=False, initial=True, label="Active Organization")
    logo_url = forms.URLField(
        required=False,
        label="Logo URL (Optional)",
        widget=forms.URLInput(attrs={"class": "wi-input", "placeholder": "https://..."}),
    )
    welcome_message = forms.CharField(
        required=False,
        max_length=250,
        label="Portal Welcome Message (Optional)",
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "Sign in to access your advisory portal"}),
    )
    admin_email = forms.EmailField(
        required=True,
        label="Organization Admin Email",
        widget=forms.EmailInput(attrs={"class": "wi-input", "placeholder": "admin@abcsecurities.in"}),
    )
    admin_first_name = forms.CharField(
        required=False,
        max_length=100,
        label="Admin First Name",
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )
    admin_last_name = forms.CharField(
        required=False,
        max_length=100,
        label="Admin Last Name",
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )
    admin_password = forms.CharField(
        required=False,
        label="Initial Admin Password (leave blank to send password-setup invite)",
        widget=forms.PasswordInput(attrs={"class": "wi-input", "autocomplete": "new-password"}),
    )

    def clean_slug(self):
        raw_slug = (self.cleaned_data.get("slug") or "").strip()
        if raw_slug:
            normalized = slugify(raw_slug)
            if not normalized:
                raise forms.ValidationError("Enter a valid URL slug using letters, numbers, or hyphens.")
            if Organization.objects.filter(slug__iexact=normalized).exists():
                raise forms.ValidationError("An organization with this slug already exists.")
            return normalized
        return ""

    def clean_code(self):
        raw_code = (self.cleaned_data.get("code") or "").strip().upper()
        if raw_code and Organization.objects.filter(code__iexact=raw_code).exists():
            raise forms.ValidationError("An organization with this code already exists.")
        return raw_code

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("code"):
            base_source = cleaned.get("slug") or cleaned.get("name") or "ORG"
            candidate = re.sub(r"[^A-Z0-9]", "", base_source.upper())[:24] or "ORG"
            suffix = 1
            unique_code = candidate
            while Organization.objects.filter(code__iexact=unique_code).exists():
                unique_code = f"{candidate[:20]}{suffix}"
                suffix += 1
            cleaned["code"] = unique_code

        pw = cleaned.get("admin_password") or ""
        if pw:
            validate_password(pw)
        return cleaned


class SuperAdminOrgUpdateForm(forms.Form):
    name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )
    slug = forms.SlugField(
        max_length=80,
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )
    contact_email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={"class": "wi-input"}),
    )
    description = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "wi-textarea", "rows": 3}),
    )
    is_active = forms.BooleanField(required=False)
    logo_url = forms.URLField(
        required=False,
        widget=forms.URLInput(attrs={"class": "wi-input"}),
    )
    welcome_message = forms.CharField(
        required=False,
        max_length=250,
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )

    def __init__(self, *args, organization: Organization, **kwargs):
        self.organization = organization
        super().__init__(*args, **kwargs)

    def clean_slug(self):
        normalized = slugify(self.cleaned_data["slug"])
        if not normalized:
            raise forms.ValidationError("Invalid slug.")
        qs = Organization.objects.filter(slug__iexact=normalized).exclude(id=self.organization.id)
        if qs.exists():
            raise forms.ValidationError("This slug is already in use by another organization.")
        return normalized


class MemberCreateForm(forms.Form):
    email = forms.EmailField(
        label="Member Email",
        widget=forms.EmailInput(attrs={"class": "wi-input", "placeholder": "member@company.com"}),
    )
    first_name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "First name"}),
    )
    last_name = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "Last name"}),
    )
    role_name = forms.ChoiceField(
        choices=[
            (Role.RoleName.ORG_MEMBER, "Organization Member (ORG_MEMBER)"),
            (Role.RoleName.ORG_ADMIN, "Organization Admin (ORG_ADMIN)"),
            (Role.RoleName.RESEARCH_ANALYST, "Research Analyst"),
            (Role.RoleName.SUPPORT, "Support"),
        ],
        initial=Role.RoleName.ORG_MEMBER,
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    is_active = forms.BooleanField(required=False, initial=True)
    password = forms.CharField(
        required=False,
        label="Initial Password (leave blank to send password-setup invite)",
        widget=forms.PasswordInput(attrs={"class": "wi-input", "autocomplete": "new-password"}),
    )
    permissions = forms.ModelMultipleChoiceField(
        queryset=Permission.objects.none(),
        required=False,
        label="Module Permissions",
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, organizations_qs=None, allowed_role_choices=None, permissions_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        if permissions_qs is not None:
            self.fields["permissions"].queryset = permissions_qs
        if allowed_role_choices is not None:
            self.fields["role_name"].choices = allowed_role_choices
        if organizations_qs is not None:
            self.fields["organization"] = forms.ModelChoiceField(
                queryset=organizations_qs,
                widget=forms.Select(attrs={"class": "wi-select"}),
                label="Organization",
            )

    def clean_password(self):
        pw = self.cleaned_data.get("password") or ""
        if pw:
            validate_password(pw)
        return pw


class MemberUpdateForm(forms.Form):
    first_name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )
    last_name = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )
    role_name = forms.ChoiceField(
        choices=[
            (Role.RoleName.ORG_MEMBER, "Organization Member (ORG_MEMBER)"),
            (Role.RoleName.ORG_ADMIN, "Organization Admin (ORG_ADMIN)"),
            (Role.RoleName.RESEARCH_ANALYST, "Research Analyst"),
            (Role.RoleName.SUPPORT, "Support"),
            (Role.RoleName.USER, "Legacy User"),
            (Role.RoleName.ADMIN, "Legacy Admin"),
        ],
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    is_active = forms.BooleanField(required=False)
    permissions = forms.ModelMultipleChoiceField(
        queryset=Permission.objects.none(),
        required=False,
        label="Module Permissions",
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, permissions_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        if permissions_qs is not None:
            self.fields["permissions"].queryset = permissions_qs


class GlobalUserUpdateForm(forms.Form):
    first_name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )
    last_name = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )
    is_active = forms.BooleanField(required=False)
    is_verified = forms.BooleanField(required=False)
    organization = forms.ModelChoiceField(
        queryset=Organization.objects.order_by("name"),
        required=False,
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    role_name = forms.ChoiceField(
        required=False,
        choices=[("", "— No org change —"), *Role.RoleName.choices],
        widget=forms.Select(attrs={"class": "wi-select"}),
    )


class SystemSettingForm(forms.Form):
    organization = forms.ModelChoiceField(
        queryset=Organization.objects.order_by("name"),
        required=False,
        empty_label="Global Platform Setting",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    setting_key = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "e.g. default_risk_cap"}),
    )
    setting_value = forms.CharField(
        label="Value (JSON or plain text)",
        widget=forms.Textarea(attrs={"class": "wi-textarea", "rows": 3, "placeholder": '{"enabled": true}'}),
    )

    def clean_setting_value(self):
        raw = (self.cleaned_data["setting_value"] or "").strip()
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"value": raw}


class OrgProfileUpdateForm(forms.Form):
    """Organization Admin self-service profile & branding form (tenant-scoped)."""

    name = forms.CharField(
        max_length=150,
        label="Organization Name",
        widget=forms.TextInput(attrs={"class": "wi-input"}),
    )
    contact_email = forms.EmailField(
        required=False,
        label="Contact Email",
        widget=forms.EmailInput(attrs={"class": "wi-input", "placeholder": "contact@company.com"}),
    )
    description = forms.CharField(
        required=False,
        label="Organization Description",
        widget=forms.Textarea(attrs={"class": "wi-textarea", "rows": 3}),
    )
    logo_url = forms.URLField(
        required=False,
        label="Logo URL (Optional)",
        widget=forms.URLInput(attrs={"class": "wi-input", "placeholder": "https://..."}),
    )
    welcome_message = forms.CharField(
        required=False,
        max_length=250,
        label="Portal Welcome Message (Optional)",
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "Sign in to access your advisory portal"}),
    )


class OrgSystemSettingForm(forms.Form):
    """Tenant-scoped system setting form for Organization Admins."""

    setting_key = forms.CharField(
        max_length=100,
        label="Setting Key",
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "e.g. default_risk_cap"}),
    )
    setting_value = forms.CharField(
        label="Value (JSON or plain text)",
        widget=forms.Textarea(attrs={"class": "wi-textarea", "rows": 3, "placeholder": '{"enabled": true}'}),
    )

    def clean_setting_value(self):
        raw = (self.cleaned_data["setting_value"] or "").strip()
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"value": raw}
