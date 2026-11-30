"""Research article serializers and API views."""
from datetime import datetime, timezone

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.views import APIView

from apps.research.models import ResearchArticle, ResearchAttachment
from apps.subscriptions.services import user_has_entitlement
from common.exceptions import NotFoundError, SubscriptionRequiredError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsAdminOrResearchAnalyst, IsVerifiedUser
from common.utilities import success_response


class ResearchAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResearchAttachment
        fields = ["id", "file_reference", "file_name", "mime_type", "uploaded_at"]


class ResearchArticleSerializer(serializers.ModelSerializer):
    author_email = serializers.EmailField(source="author.email", read_only=True)
    attachments = ResearchAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = ResearchArticle
        fields = [
            "id",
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
        read_only_fields = ["id", "author_email", "published_at", "created_at"]


class ResearchArticleListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Research"], summary="List published research articles")
    def get(self, request):
        qs = ResearchArticle.objects.filter(
            status=ResearchArticle.Status.PUBLISHED
        ).select_related("author")
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            ResearchArticleSerializer(page, many=True).data
        )


class ResearchArticleDetailView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Research"], summary="Read research article")
    def get(self, request, article_id: int):
        article = (
            ResearchArticle.objects.filter(
                id=article_id, status=ResearchArticle.Status.PUBLISHED
            )
            .select_related("author")
            .prefetch_related("attachments")
            .first()
        )
        if article is None:
            raise NotFoundError("Research article not found.", code="ARTICLE_NOT_FOUND")
        if article.visibility == ResearchArticle.Visibility.PREMIUM and not user_has_entitlement(request.user):
            raise SubscriptionRequiredError(
                message="Premium subscription required for this research article.",
                code="PREMIUM_SUBSCRIPTION_REQUIRED",
            )
        return success_response(data=ResearchArticleSerializer(article).data)


class AdminResearchArticleCreateView(APIView):
    permission_classes = [IsAdminOrResearchAnalyst]

    @extend_schema(tags=["Admin - Research"], summary="Create research article", request=ResearchArticleSerializer)
    def post(self, request):
        serializer = ResearchArticleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        article_status = serializer.validated_data.get(
            "status", ResearchArticle.Status.DRAFT
        )
        article = ResearchArticle.objects.create(
            author=request.user,
            published_at=datetime.now(timezone.utc)
            if article_status == ResearchArticle.Status.PUBLISHED
            else None,
            **serializer.validated_data,
        )
        return success_response(
            data=ResearchArticleSerializer(article).data,
            status_code=status.HTTP_201_CREATED,
        )
