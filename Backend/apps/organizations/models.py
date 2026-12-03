"""Organization and OrganizationMembership models for multi-tenant isolation."""
from django.conf import settings as django_settings
from django.db import models, router, transaction


class Organization(models.Model):
    """Represents a tenant / advisory organization on WiseInvestor."""

    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True)
    code = models.CharField(max_length=32, unique=True)
    contact_email = models.EmailField(max_length=255, blank=True, default="")
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    is_platform_org = models.BooleanField(default=False)
    settings = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_organizations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "organizations"
        ordering = ["name", "id"]
        indexes = [
            models.Index(fields=["is_active"], name="idx_org_is_active"),
            models.Index(fields=["code"], name="idx_org_code"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"

    def delete(self, using=None, keep_parents=False):
        db = using or router.db_for_write(self.__class__, instance=self)
        with transaction.atomic(using=db):
            return super().delete(using=using, keep_parents=keep_parents)


class OrganizationMembership(models.Model):
    """
    Many-to-many membership linking a User to an Organization with a scoped RBAC role.
    A user can belong to multiple organizations with different roles in each.
    """

    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        django_settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organization_memberships",
    )
    role = models.ForeignKey(
        "accounts.Role",
        on_delete=models.PROTECT,
        related_name="organization_memberships",
    )
    is_active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    invited_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invited_organization_memberships",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "organization_memberships"
        ordering = ["organization__name", "user__email"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"],
                name="uq_org_membership_org_user",
            )
        ]
        indexes = [
            models.Index(
                fields=["user", "is_active"],
                name="idx_org_mem_user_active",
            ),
            models.Index(
                fields=["organization", "is_active"],
                name="idx_org_mem_org_active",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user.email} @ {self.organization.code} ({self.role.role_name})"

