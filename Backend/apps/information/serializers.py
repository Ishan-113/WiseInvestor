from rest_framework import serializers

from apps.configuration.models import RiskDisclosure
from apps.information.models import InformationFAQ, InformationPage, PublicAnnouncement


class _OrganizationMetadataMixin(serializers.Serializer):
    organization_id = serializers.IntegerField(
        source="organization.id", read_only=True, default=None
    )
    organization_slug = serializers.CharField(
        source="organization.slug", read_only=True, default=None
    )
    organization_name = serializers.CharField(
        source="organization.name", read_only=True, default=None
    )


class InformationPageSummarySerializer(
    _OrganizationMetadataMixin, serializers.ModelSerializer
):
    class Meta:
        model = InformationPage
        fields = [
            "organization_id",
            "organization_slug",
            "organization_name",
            "slug",
            "version",
            "title",
            "summary",
            "effective_from",
            "published_at",
            "updated_at",
            "display_order",
        ]


class InformationPageSerializer(InformationPageSummarySerializer):
    class Meta(InformationPageSummarySerializer.Meta):
        fields = InformationPageSummarySerializer.Meta.fields + ["content_blocks"]


class InformationFAQSerializer(
    _OrganizationMetadataMixin, serializers.ModelSerializer
):
    class Meta:
        model = InformationFAQ
        fields = [
            "id",
            "organization_id",
            "organization_slug",
            "organization_name",
            "question",
            "answer",
            "category",
            "display_order",
            "published_at",
        ]


class PublicAnnouncementSerializer(
    _OrganizationMetadataMixin, serializers.ModelSerializer
):
    class Meta:
        model = PublicAnnouncement
        fields = [
            "id",
            "organization_id",
            "organization_slug",
            "organization_name",
            "title",
            "summary",
            "content_blocks",
            "published_at",
            "expires_at",
            "display_order",
        ]


class PublicRiskDisclosureSerializer(
    _OrganizationMetadataMixin, serializers.ModelSerializer
):
    class Meta:
        model = RiskDisclosure
        fields = [
            "organization_id",
            "organization_slug",
            "organization_name",
            "version",
            "title",
            "content",
            "document_reference",
            "effective_from",
        ]
