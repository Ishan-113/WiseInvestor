"""Constants and enumerations for the accounts app."""
from django.db import models


class OTPPurpose(models.TextChoices):
    REGISTER_VERIFY = "REGISTER_VERIFY", "Registration Verification"
    LOGIN_OTP = "LOGIN_OTP", "Passwordless Login"
    PASSWORD_RESET = "PASSWORD_RESET", "Password Reset"


DEFAULT_ROLE_DESCRIPTIONS = {
    "SUPER_ADMIN": "Platform-wide Super Administrator with global access across all organizations.",
    "ORG_ADMIN": "Organization Administrator managing users, brokers, and settings within their assigned organization.",
    "ORG_MEMBER": "Organization member with access to permitted resources inside their organization.",
    "ADMIN": "Full platform administration, user management, and system configuration.",
    "RESEARCH_ANALYST": "Create, edit, publish, and close trading recommendations and research.",
    "SUPPORT": "Read-only monitoring of user accounts, executions, and support issues.",
    "USER": "Standard subscriber executing recommendations and tracking portfolio P&L.",
}
