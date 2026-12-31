"""Django Forms for Super Admin and Organization Portals."""
from datetime import datetime as dt_datetime, timezone as dt_timezone
import json
import re
from zoneinfo import ZoneInfo

from django import forms
from django.contrib.auth.models import Permission
from django.contrib.auth.password_validation import validate_password
from django.db.models import Q
from django.forms import BaseFormSet, formset_factory
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import Role, User
from apps.instruments.models import Exchange, Instrument
from apps.organizations.models import Organization
from apps.organizations.services import generate_organization_code
from apps.recommendations.models import (
    CATEGORY_ALLOWED_INSTRUMENT_TYPES, Recommendation, RecommendationLeg, product_error,
)
from apps.recommendations.services import DEFAULT_MAX_RECOMMENDATION_LEGS, _get_max_legs

MAX_DB_POSITIVE_INT = 2_147_483_647
IST = ZoneInfo("Asia/Kolkata")
_TIME_24H_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_COMPACT_TIME_24H_RE = re.compile(r"^([01]\d|2[0-3])([0-5]\d)$")
_EXPLICIT_TZ_RE = re.compile(r"(Z|[+-]\d{2}:?\d{2})$", re.IGNORECASE)


class PortalEmailLoginForm(forms.Form):
    email = forms.EmailField(
        label="Email Address",
        widget=forms.EmailInput(
            attrs={"class": "wi-input", "placeholder": "admin@example.com", "autocomplete": "email"}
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
        required=True,
        strip=False,
        label="Initial Admin Password",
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
            cleaned["code"] = generate_organization_code(cleaned.get("slug") or cleaned.get("name") or "ORG")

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


class RecommendationAuthoringForm(forms.Form):
    """Server-validated authoring form for researcher recommendations (create & edit)."""

    title = forms.CharField(
        max_length=200,
        label="Strategy Title",
        widget=forms.TextInput(
            attrs={"class": "wi-input", "placeholder": "e.g. NIFTY Bull Call Spread"}
        ),
    )
    description = forms.CharField(
        required=False,
        label="Thesis & Entry Rationale",
        widget=forms.Textarea(
            attrs={
                "class": "wi-textarea",
                "rows": 3,
                "placeholder": "Research thesis, market outlook, entry conditions, and risk notes...",
            }
        ),
    )
    analysis_report = forms.FileField(
        required=False,
        label="Recommendation Analysis Report (optional PDF)",
        widget=forms.ClearableFileInput(attrs={"class": "wi-input", "accept": ".pdf,application/pdf"}),
    )
    strategy_type = forms.ChoiceField(
        choices=Recommendation.StrategyType.choices,
        initial=Recommendation.StrategyType.CUSTOM,
        required=False,
        label="Strategy Bias / Type",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    equity_direction = forms.ChoiceField(
        choices=[("", "N/A"), ("BUY", "Buy"), ("SELL", "Sell")],
        initial="",
        required=False,
        label="Recommendation Direction",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    category = forms.ChoiceField(
        choices=[
            choice
            for choice in Recommendation.Category.choices
            if choice[0] != Recommendation.Category.INDEX
        ],
        initial=Recommendation.Category.OPTIONS,
        label="Category",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    underlying_symbol = forms.CharField(
        max_length=50,
        required=False,
        label="Underlying Symbol",
        widget=forms.HiddenInput(),
    )
    exchange = forms.ModelChoiceField(
        queryset=Exchange.objects.none(),
        label="Exchange",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    expiry_date = forms.DateField(
        required=False,
        label="Expiry Date (if applicable)",
        input_formats=["%d-%b-%Y", "%d-%B-%Y", "%Y-%m-%d", "%d/%m/%Y"],
        widget=forms.DateInput(
            format="%d-%b-%Y",
            attrs={
                "class": "wi-input wi-date-input",
                "placeholder": "Select expiry date",
                "autocomplete": "off",
            },
        ),
    )
    entry_start = forms.DateTimeField(
        required=False,
        label="Start Window (IST)",
        input_formats=[
            "%d %b %Y %H:%M",
            "%d %b %Y",
            "%d %B %Y %H:%M",
            "%d %B %Y",
            "%d-%b-%Y %H:%M",
            "%d-%b-%Y",
            "%Y-%m-%d",
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%dT%H:%M:%S%z",
        ],
        widget=forms.DateTimeInput(
            format="%d %b %Y",
            attrs={
                "class": "wi-input wi-date-input",
                "placeholder": "DD MMM YYYY",
                "autocomplete": "off",
            },
        ),
    )
    entry_start_time = forms.CharField(
        required=False,
        max_length=5,
        label="Start Time (24h IST)",
        widget=forms.TextInput(
            attrs={
                "class": "wi-input wi-window-time-input wi-font-mono",
                "placeholder": "HH:MM",
                "maxlength": "5",
                "inputmode": "numeric",
                "autocomplete": "off",
                "aria-label": "Start Window Time (24-hour IST)",
            }
        ),
    )
    entry_end = forms.DateTimeField(
        required=False,
        label="End Window (IST)",
        input_formats=[
            "%d %b %Y %H:%M",
            "%d %b %Y",
            "%d %B %Y %H:%M",
            "%d %B %Y",
            "%d-%b-%Y %H:%M",
            "%d-%b-%Y",
            "%Y-%m-%d",
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%dT%H:%M:%S%z",
        ],
        widget=forms.DateTimeInput(
            format="%d %b %Y",
            attrs={
                "class": "wi-input wi-date-input",
                "placeholder": "DD MMM YYYY",
                "autocomplete": "off",
            },
        ),
    )
    entry_end_time = forms.CharField(
        required=False,
        max_length=5,
        label="End Time (24h IST)",
        widget=forms.TextInput(
            attrs={
                "class": "wi-input wi-window-time-input wi-font-mono",
                "placeholder": "HH:MM",
                "maxlength": "5",
                "inputmode": "numeric",
                "autocomplete": "off",
                "aria-label": "End Window Time (24-hour IST)",
            }
        ),
    )
    target_value = forms.DecimalField(
        max_digits=14,
        decimal_places=4,
        required=False,
        label="Take Profit (price)",
        widget=forms.NumberInput(attrs={"class": "wi-input", "step": "any", "min": "0"}),
    )
    stop_loss_value = forms.DecimalField(
        max_digits=14,
        decimal_places=4,
        required=False,
        label="Stop Loss (price)",
        widget=forms.NumberInput(attrs={"class": "wi-input", "step": "any", "min": "0"}),
    )
    risk_level = forms.ChoiceField(
        choices=Recommendation.RiskLevel.choices,
        initial=Recommendation.RiskLevel.MEDIUM,
        label="Risk Level",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    estimated_capital = forms.DecimalField(
        max_digits=16,
        decimal_places=2,
        required=False,
        label="Estimated Capital (INR)",
        widget=forms.NumberInput(attrs={"class": "wi-input", "step": "0.01", "min": "0"}),
    )
    capital_source = forms.CharField(
        max_length=80,
        required=False,
        label="Capital Source / Basis",
        widget=forms.TextInput(
            attrs={"class": "wi-input", "placeholder": "e.g. Margin Calculator / Broker Estimate"}
        ),
    )
    validity = forms.ChoiceField(
        choices=Recommendation.Validity.choices,
        initial=Recommendation.Validity.INTRADAY,
        required=False,
        label="Validity",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    recommendation_type = forms.ChoiceField(
        choices=Recommendation.RecommendationType.choices,
        initial=Recommendation.RecommendationType.LIVE,
        label="Recommendation Type",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    visibility = forms.ChoiceField(
        choices=Recommendation.Visibility.choices,
        initial=Recommendation.Visibility.FREE,
        label="Visibility",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    required_plan_code = forms.CharField(
        max_length=50,
        required=False,
        label="Required Plan Code (for Plan-Specific visibility)",
        widget=forms.TextInput(attrs={"class": "wi-input", "placeholder": "e.g. PRO_OPTIONS"}),
    )
    change_reason = forms.CharField(
        required=False,
        max_length=300,
        label="Change Reason (recorded in version history)",
        widget=forms.TextInput(
            attrs={"class": "wi-input", "placeholder": "Reason for edit or adjustment"}
        ),
    )

    def __init__(self, *args, organization: Organization | None = None, is_edit: bool = False, **kwargs):
        self.organization = organization
        self.is_edit = is_edit
        super().__init__(*args, **kwargs)
        from apps.recommendations.models import CATEGORY_EXCHANGES
        self.category_exchanges = CATEGORY_EXCHANGES
        exchanges_qs = Exchange.objects.filter(is_active=True)
        if organization is not None:
            exchanges_qs = exchanges_qs.filter(
                Q(organization=organization) | Q(organization__isnull=True)
            )
        self.fields["exchange"].queryset = exchanges_qs.order_by("exchange_code")
        if not is_edit and not self.is_bound and not self.initial.get("exchange"):
            nse_ex = exchanges_qs.filter(exchange_code="NSE").first()
            if nse_ex is not None:
                self.fields["exchange"].initial = nse_ex.id
        if not is_edit:
            self.fields["change_reason"].widget = forms.HiddenInput()
        if self.initial.get("category") == Recommendation.Category.EQUITY and not self.initial.get("equity_direction"):
            st = self.initial.get("strategy_type")
            self.initial["equity_direction"] = {
                Recommendation.StrategyType.BULLISH: "BUY",
                Recommendation.StrategyType.BEARISH: "SELL",
            }.get(st, "")
        for dt_field in ("entry_start", "entry_end"):
            time_field = f"{dt_field}_time"
            dt_val = self.initial.get(dt_field)
            if dt_val is not None and hasattr(dt_val, "hour"):
                dt_ist = (
                    timezone.localtime(dt_val, IST)
                    if timezone.is_aware(dt_val)
                    else dt_val.replace(tzinfo=IST)
                )
                self.initial[dt_field] = dt_ist.strftime("%d %b %Y")
                if dt_ist.hour or dt_ist.minute:
                    self.initial[time_field] = dt_ist.strftime("%H:%M")
                else:
                    self.initial.setdefault(time_field, "")
                self.fields[dt_field].widget.format = "%d %b %Y"

    def clean_title(self):
        return (self.cleaned_data.get("title") or "").strip()

    def clean_underlying_symbol(self):
        return (self.cleaned_data.get("underlying_symbol") or "").strip().upper()

    def clean_required_plan_code(self):
        return (self.cleaned_data.get("required_plan_code") or "").strip().upper()

    def _resolve_ist_window_datetime(self, date_field: str, time_field: str, cleaned: dict):
        dt_val = cleaned.get(date_field)
        raw_time = (cleaned.get(time_field) or "").strip()
        parsed_hm: tuple[int, int] | None = None

        if raw_time:
            m = _TIME_24H_RE.match(raw_time) or _COMPACT_TIME_24H_RE.match(raw_time)
            if not m:
                self.add_error(
                    time_field,
                    "Enter time in 24-hour HH:MM IST format (00:00–23:59), e.g. 09:15 or 19:40.",
                )
            else:
                parsed_hm = (int(m.group(1)), int(m.group(2)))
                cleaned[time_field] = f"{parsed_hm[0]:02d}:{parsed_hm[1]:02d}"

        if dt_val is None:
            if parsed_hm is not None and not self.errors.get(date_field):
                self.add_error(
                    date_field,
                    "Select a date before specifying a 24-hour IST time.",
                )
            return None

        raw_date = ""
        if self.is_bound:
            raw_date = (self.data.get(self.add_prefix(date_field)) or "").strip()

        if raw_date and _EXPLICIT_TZ_RE.search(raw_date) and parsed_hm is None:
            dt_aware = (
                dt_val if timezone.is_aware(dt_val) else dt_val.replace(tzinfo=dt_timezone.utc)
            )
            return dt_aware.astimezone(dt_timezone.utc)

        hour, minute = parsed_hm if parsed_hm is not None else (dt_val.hour, dt_val.minute)
        dt_ist = dt_datetime(
            dt_val.year, dt_val.month, dt_val.day, hour, minute, 0, tzinfo=IST
        )
        return dt_ist.astimezone(dt_timezone.utc)

    def clean(self):
        cleaned = super().clean()
        report = cleaned.get("analysis_report")
        if report:
            if report.size > 20 * 1024 * 1024:
                self.add_error("analysis_report", "PDF must be 20 MB or smaller.")
            elif not report.name.lower().endswith(".pdf"):
                self.add_error("analysis_report", "Upload a PDF file.")
            elif report.read(5) != b"%PDF-":
                self.add_error("analysis_report", "The uploaded file is not a valid PDF.")
            report.seek(0)
        entry_start = self._resolve_ist_window_datetime("entry_start", "entry_start_time", cleaned)
        entry_end = self._resolve_ist_window_datetime("entry_end", "entry_end_time", cleaned)
        if entry_start is not None:
            cleaned["entry_start"] = entry_start
        if entry_end is not None:
            cleaned["entry_end"] = entry_end
        if entry_start and entry_end and entry_start > entry_end:
            self.add_error("entry_end", "Entry window end cannot be earlier than entry start.")

        for field_name in ("target_value", "stop_loss_value", "estimated_capital"):
            val = cleaned.get(field_name)
            if val is not None and val < 0:
                self.add_error(field_name, "Value cannot be negative.")

        allowed = self.category_exchanges.get(cleaned.get("category"))
        if allowed and cleaned.get("exchange") and cleaned["exchange"].exchange_code not in allowed:
            self.add_error("exchange", "Choose an exchange compatible with this category.")

        if cleaned.get("category") == Recommendation.Category.EQUITY:
            cleaned["expiry_date"] = None
            if not cleaned.get("validity"):
                cleaned["validity"] = Recommendation.Validity.POSITIONAL
            direction = (cleaned.get("equity_direction") or "").upper()
            direction_map = {
                "BUY": Recommendation.StrategyType.BULLISH,
                "SELL": Recommendation.StrategyType.BEARISH,
                "HOLD": Recommendation.StrategyType.NEUTRAL,
            }
            if direction in direction_map:
                cleaned["strategy_type"] = direction_map[direction]
            else:
                cleaned["strategy_type"] = Recommendation.StrategyType.NEUTRAL
        else:
            if not cleaned.get("validity"):
                self.add_error("validity", "Validity is required for this category.")
            if not cleaned.get("strategy_type"):
                self.add_error("strategy_type", "Strategy Bias / Type is required for this category.")

        return cleaned


class RecommendationLegForm(forms.Form):
    """Single leg row within a single-leg or multi-leg recommendation strategy."""

    leg_number = forms.IntegerField(
        min_value=1,
        max_value=MAX_DB_POSITIVE_INT,
        required=False,
        label="Leg #",
        widget=forms.NumberInput(
            attrs={"class": "wi-input", "min": "1", "max": str(MAX_DB_POSITIVE_INT)}
        ),
    )
    instrument = forms.ModelChoiceField(
        queryset=Instrument.objects.none(),
        label="Instrument",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    transaction_type = forms.ChoiceField(
        choices=RecommendationLeg.TransactionType.choices,
        initial=RecommendationLeg.TransactionType.BUY,
        label="Side",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    product_type = forms.ChoiceField(
        choices=RecommendationLeg.ProductType.choices,
        initial=RecommendationLeg.ProductType.NRML,
        label="Product",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    quantity_type = forms.ChoiceField(
        choices=RecommendationLeg.QuantityType.choices,
        initial=RecommendationLeg.QuantityType.LOTS,
        label="Qty Type",
        widget=forms.Select(attrs={"class": "wi-select"}),
    )
    recommended_quantity = forms.IntegerField(
        min_value=1,
        max_value=MAX_DB_POSITIVE_INT,
        initial=1,
        label="Quantity",
        widget=forms.NumberInput(
            attrs={"class": "wi-input", "min": "1", "max": str(MAX_DB_POSITIVE_INT)}
        ),
    )
    entry_price_min = forms.DecimalField(
        max_digits=14,
        decimal_places=4,
        required=False,
        label="Entry Min",
        widget=forms.NumberInput(attrs={"class": "wi-input", "step": "any", "min": "0"}),
    )
    entry_price_max = forms.DecimalField(
        max_digits=14,
        decimal_places=4,
        required=False,
        label="Entry Max",
        widget=forms.NumberInput(attrs={"class": "wi-input", "step": "any", "min": "0"}),
    )
    target_price = forms.DecimalField(
        max_digits=14,
        decimal_places=4,
        required=False,
        label="Target Point",
        widget=forms.NumberInput(attrs={"class": "wi-input", "step": "any", "min": "0"}),
    )
    stop_loss_price = forms.DecimalField(
        max_digits=14,
        decimal_places=4,
        required=False,
        label="Stop-Loss Point",
        widget=forms.NumberInput(attrs={"class": "wi-input", "step": "any", "min": "0"}),
    )
    notes = forms.CharField(
        required=False,
        label="Leg Notes",
        widget=forms.TextInput(
            attrs={"class": "wi-input", "placeholder": "Optional strike/execution note"}
        ),
    )

    def __init__(
        self,
        *args,
        organization: Organization | None = None,
        category: str | None = None,
        **kwargs,
    ):
        self.category = (category or "").strip().upper()
        super().__init__(*args, **kwargs)
        inst_qs = Instrument.objects.filter(is_active=True).select_related("exchange")
        if organization is not None:
            inst_qs = inst_qs.filter(
                Q(organization=organization) | Q(organization__isnull=True)
            )
        instrument_field = self.fields["instrument"]
        instrument_field.queryset = inst_qs.order_by(
            "exchange__exchange_code", "trading_symbol"
        )

        # The visible workbench picker searches the scoped catalog over JSON.
        # Rendering the full ModelChoiceField iterator for each leg (including
        # the empty-form template) was duplicating thousands of hidden options.
        # Keep the full queryset for server-side validation, but hydrate only
        # the selected option in the actual widget.
        selected = (
            self.data.get(self.add_prefix("instrument"))
            if self.is_bound else self.initial.get("instrument")
        )
        choices = [("", instrument_field.empty_label)]
        if selected:
            try:
                selected_id = int(instrument_field.prepare_value(selected))
            except (TypeError, ValueError, OverflowError):
                selected_id = None
            if selected_id is not None and 0 < selected_id <= 2**63 - 1:
                instrument = inst_qs.filter(pk=selected_id).first()
                if instrument is not None:
                    choices.append((instrument.pk, instrument_field.label_from_instance(instrument)))
        instrument_field.widget.choices = choices

    def clean(self):
        cleaned = super().clean()
        if not cleaned or cleaned.get("DELETE"):
            return cleaned
        inst = cleaned.get("instrument")
        qty_type = cleaned.get("quantity_type")
        qty = cleaned.get("recommended_quantity")
        is_equity = self.category == Recommendation.Category.EQUITY or (
            inst is not None and inst.instrument_type == Instrument.InstrumentType.EQ
        )
        if is_equity:
            cleaned["quantity_type"] = RecommendationLeg.QuantityType.UNITS
        elif inst is not None:
            if not inst.lot_size or inst.lot_size < 1:
                self.add_error(
                    "recommended_quantity",
                    "Selected instrument is missing valid lot size metadata.",
                )
            elif (
                qty_type == RecommendationLeg.QuantityType.UNITS
                and inst.instrument_type
                in (
                    Instrument.InstrumentType.FUT,
                    Instrument.InstrumentType.CE,
                    Instrument.InstrumentType.PE,
                )
                and inst.lot_size > 1
                and qty is not None
                and qty % inst.lot_size != 0
            ):
                self.add_error(
                    "recommended_quantity",
                    f"Quantity in units must be a multiple of lot size ({inst.lot_size}) for {inst.trading_symbol}.",
                )
        p_min = cleaned.get("entry_price_min")
        p_max = cleaned.get("entry_price_max")
        if p_min is not None and p_max is not None and p_min > p_max:
            self.add_error(
                "entry_price_max",
                "Entry price max cannot be lower than entry price min.",
            )
        for price_field in (
            "entry_price_min",
            "entry_price_max",
            "target_price",
            "stop_loss_price",
        ):
            val = cleaned.get(price_field)
            if val is not None and val < 0:
                self.add_error(price_field, "Price cannot be negative.")
        return cleaned


class BaseRecommendationLegFormSet(BaseFormSet):
    """Validates min/max legs and leg number uniqueness per organization policy."""

    default_error_messages = {
        **BaseFormSet.default_error_messages,
        "too_many_forms": "Recommendation cannot exceed %(num)d legs (BR-002).",
    }

    def __init__(
        self,
        *args,
        organization: Organization | None = None,
        category: str | None = None,
        **kwargs,
    ):
        self.organization = organization
        self.category = (category or "").strip().upper()
        max_legs = max(1, min(_get_max_legs(organization=organization), 50))
        self.max_num = max_legs
        self.validate_max = True
        self.absolute_max = min(max_legs + 10, 60)
        super().__init__(*args, **kwargs)

    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)
        kwargs["organization"] = self.organization
        if self.category:
            kwargs["category"] = self.category
        return kwargs

    def clean(self):
        super().clean()
        if self.is_bound and self.management_form.is_valid():
            raw_total = self.management_form.cleaned_data.get("TOTAL_FORMS", 0)
            raw_initial = self.management_form.cleaned_data.get("INITIAL_FORMS", 0)
            if raw_total < 0 or raw_initial < 0:
                raise forms.ValidationError("Invalid leg form count.")
        if any(self.errors):
            return

        active_forms = []
        for form in self.forms:
            if not getattr(form, "cleaned_data", None):
                continue
            if form.cleaned_data.get("DELETE"):
                continue
            if not form.cleaned_data.get("instrument"):
                continue
            active_forms.append(form)

        if not active_forms:
            raise forms.ValidationError(
                "Every recommendation must contain at least one leg (BR-001)."
            )

        max_legs = _get_max_legs(organization=self.organization)
        if len(active_forms) > max_legs:
            raise forms.ValidationError(
                f"Recommendation cannot exceed {max_legs} legs (BR-002)."
            )

        seen_numbers: set[int] = set()
        next_auto = 1
        for form in active_forms:
            num = form.cleaned_data.get("leg_number")
            if num is None:
                while next_auto in seen_numbers:
                    next_auto += 1
                num = next_auto
                form.cleaned_data["leg_number"] = num
            if num in seen_numbers:
                raise forms.ValidationError(f"Duplicate leg number {num}.")
            seen_numbers.add(num)


def validate_leg_instruments_for_category(category: str, leg_formset, exchange) -> bool:
    """Validate that every active leg's instrument matches the selected recommendation category."""
    allowed = CATEGORY_ALLOWED_INSTRUMENT_TYPES.get(category)
    if not allowed:
        return True
    all_valid = True
    for leg_form in leg_formset.forms:
        lcd = getattr(leg_form, "cleaned_data", None)
        if not lcd or lcd.get("DELETE"):
            continue
        inst = lcd.get("instrument")
        if inst is not None and lcd.get("product_type"):
            error = product_error(lcd["product_type"], inst)
            if error:
                leg_form.add_error("product_type", error)
                all_valid = False
        if inst is not None and inst.exchange_id != exchange.pk:
            leg_form.add_error("instrument", "Select an instrument from the chosen exchange.")
            all_valid = False
        if inst is not None and inst.instrument_type not in allowed:
            leg_form.add_error(
                "instrument",
                f"'{inst.trading_symbol}' ({inst.get_instrument_type_display()}) is not compatible with {category.title()} category.",
            )
            all_valid = False
    return all_valid


RecommendationLegFormSet = formset_factory(
    RecommendationLegForm,
    formset=BaseRecommendationLegFormSet,
    extra=0,
    min_num=1,
    max_num=DEFAULT_MAX_RECOMMENDATION_LEGS,
    absolute_max=DEFAULT_MAX_RECOMMENDATION_LEGS + 10,
    validate_min=False,
    validate_max=True,
    can_delete=True,
)


class RecommendationTransitionForm(forms.Form):
    target_status = forms.ChoiceField(choices=Recommendation.Status.choices)
    reason = forms.CharField(
        required=False,
        max_length=300,
        widget=forms.TextInput(
            attrs={"class": "wi-input", "placeholder": "Optional reason for status change"}
        ),
    )
