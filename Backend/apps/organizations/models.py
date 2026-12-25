"""Organization and OrganizationMembership models for multi-tenant isolation."""
from django.conf import settings as django_settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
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

    class SignupPlan(models.TextChoices):
        PENDING = "PENDING", "Plan choice pending"
        FREE = "FREE", "Free"
        SILVER = "SILVER", "Silver"
        GOLD = "GOLD", "Gold"
        PLATINUM = "PLATINUM", "Platinum"

    # Blank means this membership predates signup plan selection or was invited.
    static_ip_requested_at = models.DateTimeField(null=True, blank=True)
    broker_onboarding_skipped = models.BooleanField(default=False)
    signup_plan = models.CharField(
        max_length=12, choices=SignupPlan.choices, blank=True, default="",
    )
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

    def clean(self):
        super().clean()
        if self.user_id and self.organization_id:
            from django.core.exceptions import ValidationError
            if self.user.account_organization_id not in (None, self.organization_id):
                raise ValidationError("This account belongs to another organization.")

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)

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


class OrganizationEgressEndpoint(models.Model):
    """Static IP inventory belonging to one organization."""

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="egress_endpoints"
    )
    public_ip = models.GenericIPAddressField(unique=True, unpack_ipv4=True)
    proxy_scheme = models.CharField(
        max_length=5, choices=[("https", "HTTPS"), ("http", "HTTP")], default="https"
    )
    proxy_host = models.CharField(
        max_length=253,
        validators=[RegexValidator(
            r"\A(?:[A-Za-z0-9][A-Za-z0-9.-]*|[0-9A-Fa-f:]+)\Z",
            "Enter a hostname or IP, without a URL or credentials.",
        )],
    )
    proxy_port = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(65535)]
    )
    secret_ref = models.SlugField(
        max_length=120, blank=True, help_text="Secret store reference only. Do not enter credentials."
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.public_ip)


class OrganizationEgressAssignment(models.Model):
    """An IP reservation for a member of the endpoint's organization."""

    endpoint = models.ForeignKey(
        OrganizationEgressEndpoint, on_delete=models.CASCADE, related_name="assignments"
    )
    membership = models.ForeignKey(
        OrganizationMembership, on_delete=models.CASCADE, related_name="egress_assignments"
    )
    assigned_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
        related_name="created_org_egress_assignments",
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["endpoint"], condition=models.Q(released_at__isnull=True),
                name="uq_org_egress_endpoint_active",
            ),
            models.UniqueConstraint(
                fields=["membership"], condition=models.Q(released_at__isnull=True),
                name="uq_org_egress_member_active",
            ),
        ]

    def clean(self):
        super().clean()
        if self.endpoint_id and self.membership_id:
            if self.endpoint.organization_id != self.membership.organization_id:
                raise ValidationError("The IP and member must belong to the same organization.")
            if self.released_at is None and self.membership.signup_plan == "FREE":
                raise ValidationError("Free tier does not include a static IP.")
            if self.released_at is None and (
                not self.endpoint.is_active or not self.membership.is_active
                or not self.membership.user.is_active
            ):
                raise ValidationError("Choose an active IP and an active organization member.")


class LocalZerodhaEgressCredential(models.Model):
    """Server-only, verified credential envelope for a local broker route."""

    account = models.OneToOneField(
        "brokers.UserBrokerAccount", on_delete=models.CASCADE, related_name="+",
    )
    assignment = models.ForeignKey(
        "organizations.OrganizationEgressAssignment", on_delete=models.CASCADE, related_name="+",
    )
    credential_encrypted = models.TextField(editable=False)
    verified_at = models.DateTimeField()


class LocalMemberAuthEgressCredential(models.Model):
    """Server-only enrollment for pre-connection authentication, never orders."""

    assignment = models.OneToOneField(
        OrganizationEgressAssignment, on_delete=models.CASCADE, related_name="+",
    )
    credential_encrypted = models.TextField(editable=False)
    verified_at = models.DateTimeField()


class OrganizationEnquiry(models.Model):
    """Private inbound B2B enquiries; never provision a tenant automatically."""
    class Status(models.TextChoices):
        NEW = "NEW", "New"
        CONTACTED = "CONTACTED", "Contacted"
        CLOSED = "CLOSED", "Closed"
        REJECTED = "REJECTED", "Rejected"

    organization_name = models.CharField(max_length=150)
    contact_name = models.CharField(max_length=120)
    email = models.EmailField(max_length=254)
    phone = models.CharField(max_length=40, blank=True)
    requirements = models.TextField(blank=True, max_length=2000)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    created_organization = models.ForeignKey(
        Organization, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="source_enquiries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class TradingPause(models.Model):
    '''A distinct, audited source of an entry pause; one scope cannot override another.'''
    key = models.CharField(max_length=96, unique=True)
    organization = models.ForeignKey(Organization, null=True, blank=True, on_delete=models.CASCADE)
    investor = models.ForeignKey(django_settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.CASCADE, related_name="entry_pauses")
    active = models.BooleanField(default=False)
    reason = models.CharField(max_length=240, blank=True)
    updated_by = models.ForeignKey(django_settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="updated_entry_pauses")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]
