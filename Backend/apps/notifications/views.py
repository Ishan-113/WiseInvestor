"""DRF serializers, views, and URLs for notifications."""
from datetime import datetime, timezone

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.views import APIView

from apps.notifications.models import Notification, NotificationPreference
from common import api_schema as schema
from common.exceptions import NotFoundError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsVerifiedUser
from common.utilities import success_response


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "notification_type",
            "title",
            "body",
            "payload",
            "read_at",
            "created_at",
        ]


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ["id", "channel", "event_type", "enabled", "updated_at"]


class NotificationListView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Notifications"], summary="List user notifications",
        responses={200: schema.page(NotificationSerializer)},
    )
    def get(self, request):
        qs = Notification.objects.filter(user=request.user)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(
            NotificationSerializer(page, many=True).data
        )


class NotificationMarkReadView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Notifications"], summary="Mark notification as read",
        request=None,
        responses={200: schema.success("NotificationRead", NotificationSerializer())},
    )
    def post(self, request, notification_id: int):
        notif = Notification.objects.filter(
            id=notification_id, user=request.user
        ).first()
        if notif is None:
            raise NotFoundError("Notification not found.", code="NOTIFICATION_NOT_FOUND")
        if notif.read_at is None:
            notif.read_at = datetime.now(timezone.utc)
            notif.save(update_fields=["read_at"])
        return success_response(data=NotificationSerializer(notif).data)


class NotificationPreferenceListUpdateView(APIView):
    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Notifications"], summary="List notification preferences",
        responses={200: schema.success("NotificationPreferenceList", NotificationPreferenceSerializer(many=True))},
    )
    def get(self, request):
        prefs = NotificationPreference.objects.filter(user=request.user)
        return success_response(
            data=NotificationPreferenceSerializer(prefs, many=True).data
        )

    @extend_schema(
        tags=["Notifications"], summary="Upsert notification preference", request=NotificationPreferenceSerializer,
        responses={200: schema.success("NotificationPreferenceSaved", NotificationPreferenceSerializer())},
    )
    def put(self, request):
        serializer = NotificationPreferenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        pref, _ = NotificationPreference.objects.update_or_create(
            user=request.user,
            channel=data["channel"],
            event_type=data["event_type"],
            defaults={"enabled": data["enabled"]},
        )
        return success_response(data=NotificationPreferenceSerializer(pref).data)
