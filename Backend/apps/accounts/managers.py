"""Custom user manager for email-based authentication."""
from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    """Manager for WiseInvestor custom `User` model using `email` as USERNAME_FIELD."""

    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email: str | None) -> str:
        """Normalize and lowercase the entire email address."""
        normalized = super().normalize_email(email or "")
        return normalized.strip().lower()

    def _create_user(self, email: str, password: str | None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        """Create and return a standard user."""
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("is_verified", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        """Create and return a verified superuser with the ADMIN role."""
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("is_verified", True)
        extra_fields.setdefault("first_name", "Admin")

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        user = self._create_user(email, password, **extra_fields)

        # Ensure ADMIN role is assigned cleanly when Role table exists
        from apps.accounts.models import Role, UserRole
        from apps.accounts.constants import DEFAULT_ROLE_DESCRIPTIONS

        role, _ = Role.objects.get_or_create(
            role_name=Role.RoleName.SUPER_ADMIN,
            defaults={"description": DEFAULT_ROLE_DESCRIPTIONS[Role.RoleName.SUPER_ADMIN]},
        )
        UserRole.objects.get_or_create(user=user, role=role)
        return user
