"""Serializers for user profile and admin user management."""
from django.conf import settings
from django.db import transaction
from rest_framework import serializers

from apps.accounts.serializers import UserSerializer
from apps.users.models import UserProfile


class ProfilePhotoField(serializers.ImageField):
    """Bound new uploads without changing the stored photo or allowed image formats."""

    def to_internal_value(self, data):
        if getattr(data, "size", 0) > getattr(settings, "PROFILE_PHOTO_MAX_BYTES", 5 * 1024 * 1024):
            raise serializers.ValidationError("Profile photo exceeds the allowed file size.")
        # Retain DRF/Django ImageField content verification, including validation
        # of the real decoded image rather than client MIME type alone.
        verified = super().to_internal_value(data)
        width, height = verified.image.size
        max_dimension = getattr(settings, "PROFILE_PHOTO_MAX_DIMENSION", 4096)
        if min(width, height) < 1 or max(width, height) > max_dimension:
            raise serializers.ValidationError("Profile photo exceeds the allowed dimensions.")
        return verified


class UserProfileSerializer(serializers.ModelSerializer):
    profile_photo = ProfilePhotoField(required=False, allow_null=True, max_length=100)
    user = UserSerializer(read_only=True)
    first_name = serializers.CharField(source="user.first_name", max_length=100, required=False, write_only=True)
    last_name = serializers.CharField(source="user.last_name", max_length=100, required=False, allow_blank=True, write_only=True)
    mobile = serializers.RegexField(
        r"\A\+?[1-9][0-9]{6,14}\Z", source="user.mobile", required=False,
        max_length=20, allow_blank=True, allow_null=True, write_only=True,
    )

    @transaction.atomic
    def update(self, instance, validated_data):
        identity = validated_data.pop("user", {})
        profile = super().update(instance, validated_data)
        if identity:
            user = profile.user
            for field, value in identity.items():
                setattr(user, field, value)
            user.save(update_fields=[*identity, "updated_at"])
        return profile

    class Meta:
        model = UserProfile
        fields = [
            "id",
            "user",
            "first_name",
            "last_name",
            "mobile",
            "date_of_birth",
            "profile_photo",
            "address",
            "city",
            "state",
            "pincode",
            "risk_profile",
            "preferred_language",
            "investment_experience",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "user", "created_at", "updated_at"]
