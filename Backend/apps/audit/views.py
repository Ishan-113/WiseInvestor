"""Admin API views for audit logs."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.views import APIView

from apps.audit.models import AdminAuditLog
from common import api_schema as schema
from common.pagination import StandardCursorPagination
from common.permissions import IsAdminRole


class AdminAuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.EmailField(source="actor.email", read_only=True, default=None)
    organization_id = serializers.IntegerField(read_only=True, default=None)
    organization_code = serializers.CharField(
        source="organization.code", read_only=True, default=None
    )

    class Meta:
        model = AdminAuditLog
        fields = [
            "id",
            "organization_id",
            "organization_code",
            "actor_email",
            "action",
            "entity_type",
            "entity_id",
            "before_data",
            "after_data",
            "ip_address",
            "created_at",
        ]


class AdminAuditLogListView(APIView):
    permission_classes = [IsAdminRole]

    @extend_schema(
        tags=["Admin - Audit"], summary="List admin audit logs",
        responses={200: schema.page(AdminAuditLogSerializer, cursor=True)},
    )
    def get(self, request):
        qs = AdminAuditLog.objects.select_related("actor", "organization").all()
        org = getattr(request, "organization", None)
        if org is not None:
            qs = qs.filter(organization=org)
        paginator = StandardCursorPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            AdminAuditLogSerializer(page, many=True).data
        )
