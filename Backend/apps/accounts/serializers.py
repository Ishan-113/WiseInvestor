"""DRF serializers for authentication, OTP, Google OAuth2, and RBAC."""
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.accounts.constants import OTPPurpose
from apps.accounts.models import Role, User


def _validate_otp_digits(value: str) -> str:
    cleaned = value.strip()
    expected_len = int(getattr(settings, "OTP_LENGTH", 6))
    if not cleaned.isdigit() or len(cleaned) != expected_len:
        raise serializers.ValidationError(
            f"OTP must be a {expected_len}-digit numeric code."
        )
    return cleaned


class UserSerializer(serializers.ModelSerializer):
    """Public representation of an authenticated WiseInvestor user."""

    full_name = serializers.CharField(read_only=True)
    roles = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    is_platform_admin = serializers.SerializerMethodField()
    organizations = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "first_name",
            "last_name",
            "full_name",
            "email",
            "mobile",
            "is_verified",
            "is_active",
            "is_platform_admin",
            "auth_provider",
            "roles",
            "permissions",
            "organizations",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_roles(self, obj: User) -> list[str]:
        return obj.get_role_names()

    def get_permissions(self, obj: User) -> list[str]:
        return sorted(obj.get_all_permissions())

    def get_is_platform_admin(self, obj: User) -> bool:
        from common.permissions import is_platform_super_admin

        return is_platform_super_admin(obj)

    def get_organizations(self, obj: User) -> list[dict]:
        from django.db.models import BooleanField, Case, Exists, F, OuterRef, Value, When
        from apps.organizations.models import OrganizationMembership
        from apps.organizations.landing_content import public_brand_color
        from apps.recommendations.preferences import usable_broker_accounts

        # A single response snapshot; never cache membership or broker state across requests.
        # The nullable one-to-one completion flag distinguishes legacy (no row) from pending.
        # Reuse the exact broker predicate used by the guarded onboarding endpoints.
        usable = usable_broker_accounts(
            user_id=OuterRef("user_id"), organization_id=OuterRef("organization_id"),
        )
        memberships = (
            obj.organization_memberships.filter(
                is_active=True, organization__is_active=True
            )
            .select_related("organization", "role")
            .annotate(
                onboarding_completed=F("strategypreference__completed"),
                onboarding_broker_required=Case(
                    When(strategypreference__completed=False, then=~Exists(usable)),
                    default=Value(False),
                    output_field=BooleanField(),
                ),
            )
            .order_by("-is_default", "organization__name")
        )
        pending = OrganizationMembership.SignupPlan.PENDING
        return [
            {
                "signup_plan_required": m.signup_plan == pending,
                "strategy_onboarding_required": m.onboarding_completed is False,
                "strategy_onboarding_completed": m.onboarding_completed is True,
                "strategy_broker_required": m.onboarding_broker_required,
                "signup_plan_tier": m.signup_plan if m.signup_plan and m.signup_plan != pending else None,
                "organization_id": m.organization_id,
                "organization_name": m.organization.name,
                "organization_slug": m.organization.slug,
                "organization_code": m.organization.code,
                "brand_color": public_brand_color(m.organization),
                "role_name": m.role.role_name,
                "is_default": m.is_default,
            }
            for m in memberships
        ]


class TokenPairSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


class AuthSuccessPayloadSerializer(serializers.Serializer):
    user = UserSerializer()
    tokens = TokenPairSerializer()


class RegisterSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    email = serializers.EmailField(max_length=255)
    mobile = serializers.RegexField(
        regex=r"^\+?[1-9]\d{6,14}$",
        required=False,
        allow_null=True,
        allow_blank=True,
        help_text="Optional mobile number (7-15 digits, optional leading '+').",
    )
    password = serializers.CharField(write_only=True, min_length=8, max_length=128)
    confirm_password = serializers.CharField(
        write_only=True, min_length=8, max_length=128
    )
    organization_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    organization_slug = serializers.SlugField(
        max_length=80, required=False, allow_blank=True, default=""
    )

    def validate(self, attrs):
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError(
                {"confirm_password": "Passwords do not match."}
            )
        validate_password(attrs["password"])
        return attrs


class VerifyOTPSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)
    otp = serializers.CharField(max_length=10)
    purpose = serializers.ChoiceField(
        choices=[OTPPurpose.REGISTER_VERIFY],
        default=OTPPurpose.REGISTER_VERIFY,
        required=False,
    )
    organization_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    organization_slug = serializers.SlugField(
        max_length=80, required=False, allow_blank=True, default=""
    )

    def validate_otp(self, value: str) -> str:
        return _validate_otp_digits(value)


class ResendOTPSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)
    purpose = serializers.ChoiceField(
        choices=[OTPPurpose.REGISTER_VERIFY, OTPPurpose.PASSWORD_RESET],
        default=OTPPurpose.REGISTER_VERIFY,
        required=False,
    )


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)
    password = serializers.CharField(write_only=True)
    organization_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    organization_slug = serializers.SlugField(
        max_length=80, required=False, allow_blank=True, default=""
    )


class LoginOTPRequestSerializer(serializers.Serializer):
    challenge = serializers.RegexField(r"^[a-zA-Z0-9_-]{43}$", write_only=True)
    email = serializers.EmailField(max_length=255)
    organization_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    organization_slug = serializers.SlugField(
        max_length=80, required=False, allow_blank=True, default=""
    )


class LoginOTPVerifySerializer(serializers.Serializer):
    challenge = serializers.RegexField(r"^[a-zA-Z0-9_-]{43}$", write_only=True)
    email = serializers.EmailField(max_length=255)
    otp = serializers.CharField(max_length=10)
    organization_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    organization_slug = serializers.SlugField(
        max_length=80, required=False, allow_blank=True, default=""
    )

    def validate_otp(self, value: str) -> str:
        return _validate_otp_digits(value)


class GoogleAuthSerializer(serializers.Serializer):
    id_token = serializers.CharField(
        write_only=True,
        help_text="Google OAuth2 ID token obtained by the Flutter/Web client.",
    )
    organization_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    organization_slug = serializers.SlugField(
        max_length=80, required=False, allow_blank=True, default=""
    )


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True)


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)


class PasswordResetConfirmSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=255)
    otp = serializers.CharField(max_length=10)
    new_password = serializers.CharField(
        write_only=True, min_length=8, max_length=128
    )
    confirm_password = serializers.CharField(
        write_only=True, min_length=8, max_length=128
    )

    def validate_otp(self, value: str) -> str:
        return _validate_otp_digits(value)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError(
                {"confirm_password": "Passwords do not match."}
            )
        validate_password(attrs["new_password"])
        return attrs


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, default=""
    )
    new_password = serializers.CharField(
        write_only=True, min_length=8, max_length=128
    )
    confirm_password = serializers.CharField(
        write_only=True, min_length=8, max_length=128
    )

    def validate(self, attrs):
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError(
                {"confirm_password": "Passwords do not match."}
            )
        validate_password(attrs["new_password"])
        return attrs


class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ["id", "role_name", "description", "created_at"]
        read_only_fields = fields


class UserRoleActionSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1)
    role_name = serializers.ChoiceField(choices=Role.RoleName.choices)
