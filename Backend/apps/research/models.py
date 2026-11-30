"""ResearchArticle and ResearchAttachment models."""
from django.conf import settings
from django.db import models


class ResearchArticle(models.Model):
    class Visibility(models.TextChoices):
        FREE = "FREE", "Free"
        PREMIUM = "PREMIUM", "Premium"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        ARCHIVED = "ARCHIVED", "Archived"

    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        "organizations.Organization",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="research_articles",
    )
    title = models.CharField(max_length=255)
    summary = models.TextField(blank=True, default="")
    body = models.TextField()
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="research_articles",
    )
    visibility = models.CharField(
        max_length=20, choices=Visibility.choices, default=Visibility.FREE
    )
    published_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "research_articles"
        ordering = ["-published_at", "-created_at"]
        indexes = [
            models.Index(
                fields=["organization", "status"],
                name="idx_research_org_status",
            )
        ]


class ResearchAttachment(models.Model):
    id = models.BigAutoField(primary_key=True)
    article = models.ForeignKey(
        ResearchArticle,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    file_reference = models.CharField(max_length=500)
    file_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=120, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "research_attachments"
