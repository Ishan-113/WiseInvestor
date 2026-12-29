"""Research article serializers and API views."""
from datetime import datetime, timezone

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.views import APIView

from apps.audit.services import log_admin_action
from apps.organizations.context import resolve_organization_scope
from apps.research.models import ResearchArticle, ResearchAttachment
from apps.subscriptions.services import user_has_entitlement
from common import api_schema as schema
from common.exceptions import NotFoundError, SubscriptionRequiredError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsAdminOrResearchAnalyst, IsVerifiedUser
from common.utilities import get_client_ip, success_response


class ResearchAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResearchAttachment
        fields = ["id", "file_reference", "file_name", "mime_type", "uploaded_at"]


class ResearchArticleSerializer(serializers.ModelSerializer):
    author_email = serializers.EmailField(source="author.email", read_only=True)
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )
    attachments = ResearchAttachmentSerializer(many=True, read_only=True)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        has_access = self.context.get("has_access")
        if has_access is not None and not has_access(instance):
            data["body"] = ""
            data["attachments"] = []
        return data

    class Meta:
        model = ResearchArticle
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "title",
            "summary",
            "body",
            "author_email",
            "visibility",
            "status",
            "published_at",
            "attachments",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "organization_id",
            "organization_code",
            "author_email",
            "published_at",
            "created_at",
        ]


def _get_subscriber_research_queryset(request):
    qs = ResearchArticle.objects.filter(
        status=ResearchArticle.Status.PUBLISHED
    ).select_related("author", "organization")

    org, _ = resolve_organization_scope(request)
    if org is not None:
        return qs.filter(organization=org)

    return qs.filter(Q(organization__is_active=True) | Q(organization__isnull=True))


def _research_access(request, article):
    if article.visibility == ResearchArticle.Visibility.FREE:
        return True
    if not hasattr(request, "_research_entitlements"):
        request._research_entitlements = {}
    decisions = request._research_entitlements
    if article.organization_id not in decisions:
        decisions[article.organization_id] = user_has_entitlement(
            request.user, organization_id=article.organization_id,
        )
    return decisions[article.organization_id]


class ResearchArticleListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Research"], summary="List published research articles",
        operation_id="research_list",
        responses={200: schema.page(ResearchArticleSerializer)},
    )
    def get(self, request):
        qs = _get_subscriber_research_queryset(request).prefetch_related("attachments")
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            ResearchArticleSerializer(page, many=True, context={
                "has_access": lambda article: _research_access(request, article),
            }).data
        )


ARTICLE = schema.success("ResearchArticle", ResearchArticleSerializer())


class ResearchArticleDetailView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Research"], summary="Read research article",
        responses={200: ARTICLE},
    )
    def get(self, request, article_id: int):
        article = (
            _get_subscriber_research_queryset(request)
            .filter(id=article_id)
            .prefetch_related("attachments")
            .first()
        )
        if article is None:
            raise NotFoundError("Research article not found.", code="ARTICLE_NOT_FOUND")
        if not _research_access(request, article):
            raise SubscriptionRequiredError(
                message="Premium subscription required for this research article.",
                code="PREMIUM_SUBSCRIPTION_REQUIRED",
            )
        return success_response(data=ResearchArticleSerializer(article).data)


class AdminResearchArticleCreateView(APIView):
    permission_classes = [IsAdminOrResearchAnalyst]

    @extend_schema(
        tags=["Admin - Research"],
        summary="List research articles (Admin/Analyst)",
        responses={200: ResearchArticleSerializer(many=True)},
    )
    def get(self, request):
        qs = ResearchArticle.objects.select_related("author", "organization").prefetch_related(
            "attachments"
        )
        org = getattr(request, "organization", None)
        if org is not None:
            qs = qs.filter(organization=org)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            ResearchArticleSerializer(page, many=True).data
        )

    @extend_schema(
        tags=["Admin - Research"], summary="Create research article", request=ResearchArticleSerializer,
        responses={201: ARTICLE},
    )
    def post(self, request):
        serializer = ResearchArticleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org = getattr(request, "organization", None)
        article_status = serializer.validated_data.get(
            "status", ResearchArticle.Status.DRAFT
        )
        article = ResearchArticle.objects.create(
            organization=org,
            author=request.user,
            published_at=datetime.now(timezone.utc)
            if article_status == ResearchArticle.Status.PUBLISHED
            else None,
            **serializer.validated_data,
        )
        log_admin_action(
            actor=request.user,
            organization=org,
            action="RESEARCH_ARTICLE_CREATE",
            entity_type="ResearchArticle",
            entity_id=str(article.id),
            after_data={"title": article.title, "status": article.status},
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=ResearchArticleSerializer(article).data,
            status_code=status.HTTP_201_CREATED,
        )
