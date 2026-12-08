from rest_framework import serializers

from apps.configuration.models import RiskDisclosure
from apps.information.models import InformationFAQ, InformationPage, PublicAnnouncement


class InformationPageSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = InformationPage
        fields = [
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


class InformationFAQSerializer(serializers.ModelSerializer):
    class Meta:
        model = InformationFAQ
        fields = ["id", "question", "answer", "category", "display_order", "published_at"]


class PublicAnnouncementSerializer(serializers.ModelSerializer):
    class Meta:
        model = PublicAnnouncement
        fields = [
            "id",
            "title",
            "summary",
            "content_blocks",
            "published_at",
            "expires_at",
            "display_order",
        ]


class PublicRiskDisclosureSerializer(serializers.ModelSerializer):
    class Meta:
        model = RiskDisclosure
        fields = ["version", "title", "content", "document_reference", "effective_from"]
