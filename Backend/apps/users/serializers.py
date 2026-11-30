"""Serializers for user profile and admin user management."""
from rest_framework import serializers

from apps.accounts.serializers import UserSerializer
from apps.users.models import UserProfile


class UserProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)

    class Meta:
        model = UserProfile
        fields = [
            "id",
            "user",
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
