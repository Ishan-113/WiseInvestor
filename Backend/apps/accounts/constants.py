"""Constants and enumerations for the accounts app."""
from django.db import models


class OTPPurpose(models.TextChoices):
    REGISTER_VERIFY = "REGISTER_VERIFY", "Registration Verification"
    LOGIN_OTP = "LOGIN_OTP", "Passwordless Login"
    PASSWORD_RESET = "PASSWORD_RESET", "Password Reset"


DEFAULT_ROLE_DESCRIPTIONS = {
    "ADMIN": "Full platform administration, user management, and system configuration.",
    "RESEARCH_ANALYST": "Create, edit, publish, and close trading recommendations and research.",
    "SUPPORT": "Read-only monitoring of user accounts, executions, and support issues.",
    "USER": "Standard subscriber executing recommendations and tracking portfolio P&L.",
}
