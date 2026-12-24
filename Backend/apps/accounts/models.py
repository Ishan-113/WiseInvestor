"""Custom User and RBAC models for WiseInvestor."""
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.accounts.managers import UserManager


class AuthProvider(models.TextChoices):
    EMAIL = "EMAIL", "Email"
    GOOGLE = "GOOGLE", "Google"


class ThemePreference(models.TextChoices):
    DARK = "dark", "Dark"
    LIGHT = "light", "Light"


class User(AbstractBaseUser, PermissionsMixin):
    """
    User identity scoped to an organization, or a legacy/platform identity.
    Supports email/password + OTP registration as well as Google OAuth2.
    """

    id = models.BigAutoField(primary_key=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True, default="")
    email = models.EmailField(max_length=255)
    # Stable tenant identity key. Retained even if a tenant with protected history is deleted.
    account_organization_id = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    mobile = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        validators=[
            RegexValidator(
                regex=r"^\+?[1-9]\d{6,14}$",
                message="Enter a valid mobile number (7 to 15 digits, optional leading '+').",
            )
        ],
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    auth_provider = models.CharField(
        max_length=20,
        choices=AuthProvider.choices,
        default=AuthProvider.EMAIL,
    )
    google_sub = models.CharField(max_length=255, blank=True, null=True)
    theme_preference = models.CharField(
        max_length=10,
        choices=ThemePreference.choices,
        default=ThemePreference.DARK,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name"]

    class Meta:
        db_table = "users"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["email"], name="idx_users_email"),
            models.Index(fields=["is_verified"], name="idx_users_is_verified"),
            models.Index(fields=["auth_provider"], name="idx_users_auth_provider"),
            models.Index(fields=["created_at"], name="idx_users_created_at"),
        ]
        constraints = [
            models.UniqueConstraint(Lower("email"), condition=Q(account_organization_id__isnull=True), name="uq_users_platform_email"),
            models.UniqueConstraint(Lower("email"), "account_organization_id", condition=Q(account_organization_id__isnull=False), name="uq_users_tenant_email"),
            models.UniqueConstraint(fields=["mobile"], condition=Q(account_organization_id__isnull=True, mobile__isnull=False) & ~Q(mobile=""), name="uq_users_platform_mobile"),
            models.UniqueConstraint(fields=["mobile", "account_organization_id"], condition=Q(account_organization_id__isnull=False, mobile__isnull=False) & ~Q(mobile=""), name="uq_users_tenant_mobile"),
            models.UniqueConstraint(fields=["google_sub"], condition=Q(account_organization_id__isnull=True, google_sub__isnull=False) & ~Q(google_sub=""), name="uq_users_platform_google"),
            models.UniqueConstraint(fields=["google_sub", "account_organization_id"], condition=Q(account_organization_id__isnull=False, google_sub__isnull=False) & ~Q(google_sub=""), name="uq_users_tenant_google"),
        ]

    def __str__(self) -> str:
        return self.email

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def get_role_names(self) -> list[str]:
        """Return sorted list of RBAC role names held by this user."""
        from common.permissions import get_user_roles

        return sorted(get_user_roles(self))


class Role(models.Model):
    """Canonical platform RBAC roles."""

    class RoleName(models.TextChoices):
        SUPER_ADMIN = "SUPER_ADMIN", "Super Admin"
        ORG_ADMIN = "ORG_ADMIN", "Organization Admin"
        ORG_MEMBER = "ORG_MEMBER", "Organization Member"
        ADMIN = "ADMIN", "Admin"
        RESEARCH_ANALYST = "RESEARCH_ANALYST", "Research Analyst"
        SUPPORT = "SUPPORT", "Support"
        USER = "USER", "User"

    id = models.BigAutoField(primary_key=True)
    role_name = models.CharField(
        max_length=32,
        choices=RoleName.choices,
        unique=True,
    )
    description = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "roles"
        ordering = ["role_name"]

    def __str__(self) -> str:
        return self.role_name


class UserRole(models.Model):
    """Many-to-many assignment linking users to RBAC roles."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="user_roles",
    )
    role = models.ForeignKey(
        Role,
        on_delete=models.PROTECT,
        related_name="user_roles",
    )
    assigned_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_user_roles",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_roles"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "role"],
                name="uq_user_roles_user_role",
            )
        ]
        indexes = [
            models.Index(fields=["user", "role"], name="idx_user_roles_user_role"),
        ]

    def __str__(self) -> str:
        return f"{self.user.email} -> {self.role.role_name}"
