"""Shared password policy for changed and reset credentials."""
from django.contrib.auth.hashers import check_password
from django.core.exceptions import ValidationError


class CurrentPasswordReuseValidator:
    """Reject reuse of the current account password without modifying its hash."""

    def validate(self, password, user=None):
        if user is None or user.pk is None or not user.has_usable_password():
            return
        # Pending public registration can be restarted with the same initial password.
        if not user.is_active and not user.is_verified:
            return
        if check_password(password, user.password):
            raise ValidationError(
                "New password must be different from your current password.",
                code="password_reused",
            )

    def get_help_text(self):
        return "Choose a password different from your current password."
