"""Serializers for organizations and organization memberships."""
from urllib.parse import urlsplit

from rest_framework import serializers

from apps.accounts.models import Role
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.landing_content import public_brand_color, public_landing_copy, uploaded_logo_url


class OrganizationSerializer(serializers.ModelSerializer):
    member_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Organization
        fields = [
            "id",
            "name",
            "slug",
            "code",
            "contact_email",
            "description",
            "is_active",
            "is_platform_org",
            "settings",
            "member_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_platform_org", "member_count", "created_at", "updated_at"]


class PublicOrganizationSerializer(serializers.ModelSerializer):
    """Public organization identity for landing pages, login and information."""

    logo_url = serializers.SerializerMethodField()
    welcome_message = serializers.SerializerMethodField()
    landing_copy = serializers.SerializerMethodField()
    brand_color = serializers.SerializerMethodField()

    @staticmethod
    def get_brand_color(obj) -> str:
        return public_brand_color(obj)

    @staticmethod
    def get_landing_copy(obj) -> dict[str, str]:
        return public_landing_copy(obj)

    @staticmethod
    def get_logo_url(obj) -> str:
        uploaded = uploaded_logo_url(obj)
        if uploaded:
            return uploaded
        branding = obj.settings if isinstance(obj.settings, dict) else {}
        url = branding.get("logo_url", "")
        if not isinstance(url, str):
            return ""
        url = url.strip()
        if not url or any(char.isspace() or ord(char) < 32 for char in url) or "\\" in url:
            return ""
        try:
            parsed = urlsplit(url)
            if parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username and not parsed.password:
                return url
            if not parsed.scheme and not parsed.netloc and parsed.path.startswith("/media/"):
                return url
        except ValueError:
            pass
        return ""

    @staticmethod
    def get_welcome_message(obj) -> str:
        branding = obj.settings if isinstance(obj.settings, dict) else {}
        message = branding.get("welcome_message", "")
        return message.strip()[:250] if isinstance(message, str) else ""

    class Meta:
        model = Organization
        fields = [
            "id",
            "name",
            "slug",
            "code",
            "description",
            "logo_url",
            "welcome_message",
            "landing_copy",
            "brand_color",
        ]
        read_only_fields = fields


class OrganizationCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    code = serializers.CharField(max_length=32)
    slug = serializers.SlugField(max_length=80, required=False, allow_blank=True, default="")
    contact_email = serializers.EmailField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    description = serializers.CharField(required=False, allow_blank=True, default="")
    is_platform_org = serializers.BooleanField(required=False, default=False)
    settings = serializers.JSONField(required=False, default=dict)
    admin_user_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    admin_email = serializers.EmailField(required=False, allow_blank=True, default="")
    admin_password = serializers.CharField(
        required=False, allow_blank=True, default="", write_only=True
    )
    admin_first_name = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    admin_last_name = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )


class OrganizationUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = [
            "name",
            "contact_email",
            "description",
            "is_active",
            "settings",
        ]


class OrganizationMembershipSerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(source="organization.id", read_only=True)
    organization_name = serializers.CharField(source="organization.name", read_only=True)
    organization_slug = serializers.CharField(source="organization.slug", read_only=True)
    organization_code = serializers.CharField(source="organization.code", read_only=True)
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    user_email = serializers.EmailField(source="user.email", read_only=True)
    user_full_name = serializers.CharField(source="user.full_name", read_only=True)
    role_name = serializers.CharField(source="role.role_name", read_only=True)

    class Meta:
        model = OrganizationMembership
        fields = [
            "id",
            "organization_id",
            "organization_name",
            "organization_slug",
            "organization_code",
            "user_id",
            "user_email",
            "user_full_name",
            "role_name",
            "is_active",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class OrganizationMemberUpsertSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    email = serializers.EmailField(max_length=255, required=False, allow_blank=True)
    password = serializers.CharField(
        required=False, allow_blank=True, default="", write_only=True
    )
    first_name = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    last_name = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    role_name = serializers.ChoiceField(
        choices=Role.RoleName.choices, default=Role.RoleName.USER
    )
    is_active = serializers.BooleanField(required=False, default=True)
    is_default = serializers.BooleanField(required=False, allow_null=True, default=None)

    def validate(self, attrs):
        if not attrs.get("user_id") and not (attrs.get("email") or "").strip():
            raise serializers.ValidationError(
                "Either `user_id` or `email` must be provided."
            )
        return attrs


class OrganizationMemberUpdateSerializer(serializers.Serializer):
    role_name = serializers.ChoiceField(choices=Role.RoleName.choices, required=False)
    is_active = serializers.BooleanField(required=False)
    is_default = serializers.BooleanField(required=False)
