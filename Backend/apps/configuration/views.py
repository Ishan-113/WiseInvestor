"""Views for risk disclosures and admin system settings."""
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.views import APIView

from apps.audit.services import log_admin_action
from apps.configuration.models import (
    RiskDisclosure,
    SystemSetting,
    UserDisclosureAcceptance,
)
from apps.organizations.context import resolve_request_organization
from apps.organizations.models import OrganizationMembership
from common import api_schema as schema
from common.exceptions import NotFoundError
from common.permissions import IsAdminRole, IsVerifiedUser
from common.utilities import get_client_ip, success_response


class RiskDisclosureSerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(read_only=True, default=None)

    class Meta:
        model = RiskDisclosure
        fields = [
            "id",
            "organization_id",
            "version",
            "title",
            "content",
            "document_reference",
            "effective_from",
            "is_active",
        ]


class SystemSettingSerializer(serializers.ModelSerializer):
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )

    class Meta:
        model = SystemSetting
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "setting_key",
            "setting_value",
            "updated_at",
        ]


def _get_scoped_disclosures(request):
    org = resolve_request_organization(request, required=False, auto_single=False)
    if org is not None:
        return RiskDisclosure.objects.filter(
            Q(organization=org) | Q(organization__isnull=True),
            is_active=True,
        )
    org_ids = list(
        OrganizationMembership.objects.filter(
            user=request.user, is_active=True, organization__is_active=True
        ).values_list("organization_id", flat=True)
    )
    if org_ids:
        return RiskDisclosure.objects.filter(
            Q(organization_id__in=org_ids) | Q(organization__isnull=True),
            is_active=True,
        )
    return RiskDisclosure.objects.filter(organization__isnull=True, is_active=True)


class DisclosureWithAcceptance(RiskDisclosureSerializer):
    accepted = serializers.BooleanField()

    class Meta(RiskDisclosureSerializer.Meta):
        fields = [*RiskDisclosureSerializer.Meta.fields, "accepted"]


class ActiveDisclosureListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Configuration"], summary="List active risk disclosures",
        responses={200: schema.success("ActiveDisclosures", DisclosureWithAcceptance(many=True))},
    )
    def get(self, request):
        disclosures = _get_scoped_disclosures(request)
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

    @extend_schema(
        tags=["Configuration"], summary="Accept a risk disclosure",
        request=None,
        responses={200: schema.success("DisclosureAcceptance",
            disclosure_id=serializers.IntegerField(),
            accepted_at=serializers.DateTimeField())},
    )
    def post(self, request, disclosure_id: int):
        disclosure = _get_scoped_disclosures(request).filter(id=disclosure_id).first()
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

    @extend_schema(
        tags=["Admin - Configuration"], summary="List system settings",
        responses={200: schema.success("SystemSettingList", SystemSettingSerializer(many=True))},
    )
    def get(self, request):
        org = getattr(request, "organization", None)
        if org is not None:
            settings_qs = SystemSetting.objects.select_related("organization").filter(
                organization=org
            )
        elif request.query_params.get("include_all") == "true":
            settings_qs = SystemSetting.objects.select_related("organization").all()
        else:
            settings_qs = SystemSetting.objects.select_related("organization").filter(
                organization__isnull=True
            )
        return success_response(
            data=SystemSettingSerializer(settings_qs, many=True).data
        )

    @extend_schema(
        tags=["Admin - Configuration"],
        summary="Upsert system setting",
        request=SystemSettingSerializer,
        responses={200: schema.success("SystemSettingSaved", SystemSettingSerializer())},
    )
    def put(self, request):
        serializer = SystemSettingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        org = getattr(request, "organization", None)
        setting, _ = SystemSetting.objects.update_or_create(
            organization=org,
            setting_key=serializer.validated_data["setting_key"],
            defaults={
                "setting_value": serializer.validated_data["setting_value"],
                "updated_by": request.user,
            },
        )
        log_admin_action(
            actor=request.user,
            organization=org,
            action="SYSTEM_SETTING_UPSERT",
            entity_type="SystemSetting",
            entity_id=str(setting.id),
            after_data={
                "setting_key": setting.setting_key,
                "setting_value": setting.setting_value,
            },
            ip_address=get_client_ip(request),
        )
        return success_response(data=SystemSettingSerializer(setting).data)
