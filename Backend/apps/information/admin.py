from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.information.models import InformationFAQ, InformationPage, PublicAnnouncement
from apps.organizations.admin_mixins import TenantAdminMixin


@admin.action(description="Publish selected draft pages as current", permissions=["change"])
def publish_pages_as_current(modeladmin, request, queryset):
    pages = list(queryset)
    if len({(page.organization_id, page.slug) for page in pages}) != len(pages):
        modeladmin.message_user(
            request,
            "Publish only one version of each page per organization at a time.",
            level=messages.ERROR,
        )
        return
    try:
        with transaction.atomic():
            for page in pages:
                page.publish_as_current(actor=request.user)
    except ValidationError as error:
        modeladmin.message_user(request, str(error), level=messages.ERROR)
        return
    modeladmin.message_user(
        request,
        f"Published {len(pages)} information page version(s).",
        level=messages.SUCCESS,
    )


@admin.action(description="Archive selected published pages", permissions=["change"])
def archive_pages(modeladmin, request, queryset):
    pages = list(queryset)
    try:
        with transaction.atomic():
            for page in pages:
                page.archive(actor=request.user)
    except ValidationError as error:
        modeladmin.message_user(request, str(error), level=messages.ERROR)
        return
    modeladmin.message_user(
        request,
        f"Archived {len(pages)} information page version(s).",
        level=messages.SUCCESS,
    )


@admin.action(
    description="Create the next draft version from selected pages",
    permissions=["add", "change"],
)
def create_next_page_versions(modeladmin, request, queryset):
    pages = list(queryset)
    if len({(page.organization_id, page.slug) for page in pages}) != len(pages):
        modeladmin.message_user(
            request,
            "Create a version from only one selected row per page per organization.",
            level=messages.ERROR,
        )
        return
    try:
        with transaction.atomic():
            for page in pages:
                page.create_next_draft_version(actor=request.user)
    except ValidationError as error:
        modeladmin.message_user(request, str(error), level=messages.ERROR)
        return
    modeladmin.message_user(
        request,
        f"Created {len(pages)} next draft version(s).",
        level=messages.SUCCESS,
    )


def _publish_records(modeladmin, request, queryset):
    records = list(queryset)
    try:
        with transaction.atomic():
            for record in records:
                record.publish(actor=request.user)
    except ValidationError as error:
        modeladmin.message_user(request, str(error), level=messages.ERROR)
        return
    modeladmin.message_user(
        request,
        f"Published {len(records)} item(s).",
        level=messages.SUCCESS,
    )


def _archive_records(modeladmin, request, queryset):
    records = list(queryset)
    try:
        with transaction.atomic():
            for record in records:
                record.archive(actor=request.user)
    except ValidationError as error:
        modeladmin.message_user(request, str(error), level=messages.ERROR)
        return
    modeladmin.message_user(
        request,
        f"Archived {len(records)} item(s).",
        level=messages.SUCCESS,
    )


@admin.action(description="Publish selected draft FAQs", permissions=["change"])
def publish_faqs(modeladmin, request, queryset):
    _publish_records(modeladmin, request, queryset)


@admin.action(description="Archive selected published FAQs", permissions=["change"])
def archive_faqs(modeladmin, request, queryset):
    _archive_records(modeladmin, request, queryset)


@admin.action(description="Publish selected draft announcements", permissions=["change"])
def publish_announcements(modeladmin, request, queryset):
    _publish_records(modeladmin, request, queryset)


@admin.action(description="Archive selected published announcements", permissions=["change"])
def archive_announcements(modeladmin, request, queryset):
    _archive_records(modeladmin, request, queryset)


@admin.register(InformationPage)
class InformationPageAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = [
        "organization",
        "slug",
        "title",
        "version",
        "status",
        "is_current",
        "effective_from",
        "published_at",
        "display_order",
        "updated_by",
    ]
    list_filter = ["organization", "status", "is_current", "effective_from"]
    search_fields = ["slug", "title", "summary", "organization__name", "organization__code"]
    ordering = ["organization__name", "display_order", "slug", "-version"]
    actions = [publish_pages_as_current, archive_pages, create_next_page_versions]
    readonly_fields = [
        "status",
        "is_current",
        "published_at",
        "created_by",
        "updated_by",
        "created_at",
        "updated_at",
    ]
    fieldsets = [
        ("Page", {"fields": ["organization", "slug", "version", "title", "summary", "content_blocks"]}),
        ("Publication", {"fields": ["status", "is_current", "published_at", "effective_from", "display_order"]}),
        ("Audit", {"fields": ["created_by", "updated_by", "created_at", "updated_at"]}),
    ]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.published_at is not None:
            fields.extend(
                [
                    "organization",
                    "slug",
                    "version",
                    "title",
                    "summary",
                    "content_blocks",
                    "effective_from",
                    "display_order",
                ]
            )
        return fields

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.published_at is not None:
            return False
        return super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        if queryset.filter(published_at__isnull=False).exists():
            raise PermissionDenied("Published information page versions cannot be deleted.")
        super().delete_queryset(request, queryset)


@admin.register(InformationFAQ)
class InformationFAQAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ["organization", "question", "category", "status", "display_order", "published_at", "updated_by"]
    list_filter = ["organization", "status", "category"]
    search_fields = ["question", "answer", "category", "organization__name", "organization__code"]
    ordering = ["organization__name", "category", "display_order", "id"]
    actions = [publish_faqs, archive_faqs]
    readonly_fields = ["status", "published_at", "created_by", "updated_by", "created_at", "updated_at"]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(PublicAnnouncement)
class PublicAnnouncementAdmin(TenantAdminMixin, admin.ModelAdmin):
    list_display = ["organization", "title", "status", "published_at", "expires_at", "display_order", "updated_by"]
    list_filter = ["organization", "status", "published_at"]
    search_fields = ["title", "summary", "organization__name", "organization__code"]
    ordering = ["organization__name", "display_order", "-published_at", "id"]
    actions = [publish_announcements, archive_announcements]
    readonly_fields = ["status", "published_at", "created_by", "updated_by", "created_at", "updated_at"]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)
