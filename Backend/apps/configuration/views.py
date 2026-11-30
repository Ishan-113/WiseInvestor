"""Views and URLs for risk disclosures and admin system settings."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.views import APIView

from apps.configuration.models import (
    RiskDisclosure,
    SystemSetting,
    UserDisclosureAcceptance,
)
from common.exceptions import NotFoundError
from common.permissions import IsAdminRole, IsVerifiedUser
from common.utilities import get_client_ip, success_response


class RiskDisclosureSerializer(serializers.ModelSerializer):
    class Meta:
        model = RiskDisclosure
        fields = [
            "id",
            "version",
            "title",
            "content",
            "document_reference",
            "effective_from",
            "is_active",
        ]


class SystemSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = SystemSetting
        fields = ["id", "setting_key", "setting_value", "updated_at"]


class ActiveDisclosureListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Configuration"], summary="List active risk disclosures")
    def get(self, request):
        disclosures = RiskDisclosure.objects.filter(is_active=True)
        accepted_ids = set(
            UserDisclosureAcceptance.objects.filter(user=request.user).values_list(
                "disclosure_id", flat=True
            )
        )
        data = [
            {
                **RiskDisclosureSerializer(d).data,
                "accepted": d.id in accepted_ids,
            }
            for d in disclosures
        ]
        return success_response(data=data)


class AcceptDisclosureView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Configuration"], summary="Accept a risk disclosure")
    def post(self, request, disclosure_id: int):
        disclosure = RiskDisclosure.objects.filter(
            id=disclosure_id, is_active=True
        ).first()
        if disclosure is None:
            raise NotFoundError("Risk disclosure not found.", code="DISCLOSURE_NOT_FOUND")
        acceptance, _ = UserDisclosureAcceptance.objects.get_or_create(
            user=request.user,
            disclosure=disclosure,
            defaults={
                "acceptance_context": {
                    "ip_address": get_client_ip(request),
                    "user_agent": request.META.get("HTTP_USER_AGENT", ""),
                }
            },
        )
        return success_response(
            data={"disclosure_id": disclosure.id, "accepted_at": acceptance.accepted_at},
            message="Risk disclosure accepted.",
        )


class AdminSystemSettingsView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(tags=["Admin - Configuration"], summary="List system settings")
    def get(self, request):
        settings_qs = SystemSetting.objects.all()
        return success_response(data=SystemSettingSerializer(settings_qs, many=True).data)

    @extend_schema(tags=["Admin - Configuration"], summary="Upsert system setting", request=SystemSettingSerializer)
    def put(self, request):
        serializer = SystemSettingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        setting, _ = SystemSetting.objects.update_or_create(
            setting_key=serializer.validated_data["setting_key"],
            defaults={
                "setting_value": serializer.validated_data["setting_value"],
                "updated_by": request.user,
            },
        )
        return success_response(data=SystemSettingSerializer(setting).data)
