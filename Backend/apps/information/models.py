"""Editable public information pages, FAQs, and announcements."""
from copy import deepcopy

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.information.content_blocks import validate_content_blocks


class PublicationStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PUBLISHED = "PUBLISHED", "Published"
    ARCHIVED = "ARCHIVED", "Archived"


class InformationPage(models.Model):
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="information_pages",
    )
    slug = models.SlugField(max_length=180)
    version = models.PositiveIntegerField(default=1)
    title = models.CharField(max_length=200)
    summary = models.TextField(blank=True, default="")
    content_blocks = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=16, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT
    )
    is_current = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)
    effective_from = models.DateField(null=True, blank=True)
    display_order = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="information_pages_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="information_pages_updated",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "information_pages"
        ordering = ["display_order", "slug", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "slug", "version"],
                condition=Q(organization__isnull=False),
                name="uq_info_page_org_slug_version",
            ),
            models.UniqueConstraint(
                fields=["slug", "version"],
                condition=Q(organization__isnull=True),
                name="uq_info_page_global_slug_version",
            ),
            models.UniqueConstraint(
                fields=["organization", "slug"],
                condition=Q(is_current=True, organization__isnull=False),
                name="uq_info_page_org_current_slug",
            ),
            models.UniqueConstraint(
                fields=["slug"],
                condition=Q(is_current=True, organization__isnull=True),
                name="uq_info_page_global_current_slug",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "is_current", "published_at"],
                name="idx_info_page_public",
            ),
            models.Index(
                fields=["organization", "status", "is_current", "published_at"],
                name="idx_info_page_org_public",
            ),
        ]

    def __str__(self):
        prefix = f"[{self.organization.code}] " if self.organization_id else ""
        return f"{prefix}{self.title} ({self.slug} v{self.version})"

    def clean(self):
        errors = {}
        try:
            validate_content_blocks(self.content_blocks)
        except ValidationError as error:
            errors["content_blocks"] = error

        if self.is_current and self.status != PublicationStatus.PUBLISHED:
            errors["is_current"] = "Only a published page can be current."
        if self.status == PublicationStatus.PUBLISHED:
            if not self.summary.strip():
                errors["summary"] = "A summary is required before publication."
            if not self.content_blocks:
                errors["content_blocks"] = "At least one content block is required before publication."
            if self.published_at is None:
                errors["published_at"] = "A publication timestamp is required."

        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).first()
            if previous is not None and previous.published_at is not None:
                immutable_fields = (
                    "organization_id",
                    "slug",
                    "version",
                    "title",
                    "summary",
                    "content_blocks",
                    "published_at",
                    "effective_from",
                    "display_order",
                    "created_by_id",
                )
                if any(
                    getattr(previous, field) != getattr(self, field)
                    for field in immutable_fields
                ):
                    errors["title"] = (
                        "Published page versions are immutable. Create a new version instead."
                    )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def publish_as_current(self, *, actor=None):
        if self.status != PublicationStatus.DRAFT:
            raise ValidationError("Only a draft page can be published as current.")

        now = timezone.now()
        with transaction.atomic():
            list(
                type(self).objects.select_for_update()
                .filter(organization_id=self.organization_id, slug=self.slug)
                .values_list("pk", flat=True)
            )
            previous_current_updates = {"is_current": False, "updated_at": now}
            if actor is not None:
                previous_current_updates["updated_by"] = actor
            type(self).objects.filter(
                organization_id=self.organization_id,
                slug=self.slug,
                is_current=True,
            ).update(**previous_current_updates)
            self.status = PublicationStatus.PUBLISHED
            self.is_current = True
            self.published_at = now
            if actor is not None:
                self.updated_by = actor
            self.save()

    def archive(self, *, actor=None):
        if self.status != PublicationStatus.PUBLISHED:
            raise ValidationError("Only a published page can be archived.")
        self.status = PublicationStatus.ARCHIVED
        self.is_current = False
        if actor is not None:
            self.updated_by = actor
        self.save()

    def create_next_draft_version(self, *, actor=None):
        if self.published_at is None:
            raise ValidationError("A draft version cannot be copied as a new version.")
        latest_version = (
            type(self)
            .objects.filter(organization_id=self.organization_id, slug=self.slug)
            .aggregate(value=Max("version"))["value"]
            or 0
        )
        return type(self).objects.create(
            organization=self.organization,
            slug=self.slug,
            version=latest_version + 1,
            title=self.title,
            summary=self.summary,
            content_blocks=deepcopy(self.content_blocks),
            status=PublicationStatus.DRAFT,
            effective_from=self.effective_from,
            display_order=self.display_order,
            created_by=actor,
            updated_by=actor,
        )


class InformationFAQ(models.Model):
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="information_faqs",
    )
    question = models.CharField(max_length=300, blank=True, default="")
    answer = models.TextField(blank=True, default="")
    category = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(
        max_length=16, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT
    )
    display_order = models.PositiveIntegerField(default=0)
    published_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="information_faqs_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="information_faqs_updated",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "information_faqs"
        ordering = ["category", "display_order", "id"]
        indexes = [
            models.Index(
                fields=["organization", "status", "published_at"],
                name="idx_info_faq_org_public",
            )
        ]

    def __str__(self):
        prefix = f"[{self.organization.code}] " if self.organization_id else ""
        label = self.question or f"FAQ #{self.pk or 'new'}"
        return f"{prefix}{label}"

    def clean(self):
        if self.status == PublicationStatus.PUBLISHED:
            errors = {}
            if not self.question.strip():
                errors["question"] = "A question is required before publication."
            if not self.answer.strip():
                errors["answer"] = "An answer is required before publication."
            if self.published_at is None:
                errors["published_at"] = "A publication timestamp is required."
            if errors:
                raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def publish(self, *, actor=None):
        if self.status != PublicationStatus.DRAFT:
            raise ValidationError("Only a draft FAQ can be published.")
        self.status = PublicationStatus.PUBLISHED
        self.published_at = timezone.now()
        if actor is not None:
            self.updated_by = actor
        self.save()

    def archive(self, *, actor=None):
        if self.status != PublicationStatus.PUBLISHED:
            raise ValidationError("Only a published FAQ can be archived.")
        self.status = PublicationStatus.ARCHIVED
        if actor is not None:
            self.updated_by = actor
        self.save()


class PublicAnnouncement(models.Model):
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="public_announcements",
    )
    title = models.CharField(max_length=200, blank=True, default="")
    summary = models.TextField(blank=True, default="")
    content_blocks = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=16, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT
    )
    published_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    display_order = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="public_announcements_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="public_announcements_updated",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "public_announcements"
        ordering = ["display_order", "-published_at", "id"]
        indexes = [
            models.Index(
                fields=["organization", "status", "published_at"],
                name="idx_info_ann_org_public",
            )
        ]

    def __str__(self):
        prefix = f"[{self.organization.code}] " if self.organization_id else ""
        label = self.title or f"Announcement #{self.pk or 'new'}"
        return f"{prefix}{label}"

    def clean(self):
        errors = {}
        try:
            validate_content_blocks(self.content_blocks)
        except ValidationError as error:
            errors["content_blocks"] = error

        if self.status == PublicationStatus.PUBLISHED:
            if not self.title.strip():
                errors["title"] = "A title is required before publication."
            if not self.summary.strip():
                errors["summary"] = "A summary is required before publication."
            if not self.content_blocks:
                errors["content_blocks"] = "At least one content block is required before publication."
            if self.published_at is None:
                errors["published_at"] = "A publication timestamp is required."
        if (
            self.expires_at is not None
            and self.published_at is not None
            and self.expires_at <= self.published_at
        ):
            errors["expires_at"] = "Expiry must be later than publication."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def publish(self, *, actor=None):
        if self.status != PublicationStatus.DRAFT:
            raise ValidationError("Only a draft announcement can be published.")
        self.status = PublicationStatus.PUBLISHED
        self.published_at = timezone.now()
        if actor is not None:
            self.updated_by = actor
        self.save()

    def archive(self, *, actor=None):
        if self.status != PublicationStatus.PUBLISHED:
            raise ValidationError("Only a published announcement can be archived.")
        self.status = PublicationStatus.ARCHIVED
        if actor is not None:
            self.updated_by = actor
        self.save()
