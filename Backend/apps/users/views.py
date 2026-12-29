"""Views for user profile self-service and multi-org admin user management."""
from rest_framework import serializers
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.serializers import UserSerializer
from apps.audit.services import log_admin_action
from apps.organizations.models import OrganizationMembership
from apps.users.models import UserProfile
from apps.users.serializers import UserProfileSerializer
from common import api_schema as schema
from common.exceptions import NotFoundError
from common.pagination import StandardPageNumberPagination
from common.permissions import (
    IsAdminRole,
    IsAdminOrSupport,
    IsVerifiedUser,
    is_platform_super_admin,
)
from common.utilities import get_client_ip, success_response


class MyProfileView(APIView):
    """Retrieve or update the authenticated user's profile and risk preferences."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(tags=["Users"], summary="Get my profile", responses={200: UserProfileSerializer})
    def get(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        return success_response(data=UserProfileSerializer(profile).data)

    @extend_schema(
        tags=["Users"],
        summary="Update my profile",
        request=UserProfileSerializer,
        responses={200: UserProfileSerializer},
    )
    def put(self, request):
        return self._update(request, partial=False)

    @extend_schema(
        tags=["Users"],
        summary="Partially update my profile",
        request=UserProfileSerializer,
        responses={200: UserProfileSerializer},
    )
    def patch(self, request):
        return self._update(request, partial=True)

    def _update(self, request, *, partial: bool):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        serializer = UserProfileSerializer(profile, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return success_response(
            data=serializer.data, message="Profile updated successfully."
        )


class AdminUserListView(APIView):
    """List users scoped to the active organization (or all users for Platform Super Admin)."""

    permission_classes = [IsAdminOrSupport]

    @extend_schema(tags=["Admin - Users"], summary="List users", responses={200: UserSerializer(many=True)})
    def get(self, request):
        qs = User.objects.all().order_by("-created_at")
        org = getattr(request, "organization", None)
        if org is not None:
            qs = qs.filter(organization_memberships__organization=org).distinct()
            role_filter = request.query_params.get("role")
            if role_filter:
                qs = qs.filter(
                    organization_memberships__organization=org,
                    organization_memberships__role__role_name__iexact=role_filter.strip(),
                ).distinct()

        email_q = request.query_params.get("search")
        if email_q:
            qs = qs.filter(email__icontains=email_q.strip())

        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(UserSerializer(page, many=True).data)


class AdminUserToggleActiveView(APIView):
    """
    Enable or disable a user account (Platform Super Admin)
    or an organization membership (Org Admin).
    """

    permission_classes = [IsAdminRole]

    @extend_schema(
        tags=["Admin - Users"], summary="Toggle user or org membership active status",
        request=inline_serializer(name="ActivationChange", fields={
            "is_active": serializers.BooleanField(required=False),
        }),
        responses={200: schema.success("UserActive", UserSerializer())},
    )
    def post(self, request, user_id: int):
        org = getattr(request, "organization", None)
        super_admin = is_platform_super_admin(request.user)

        user = User.objects.filter(id=user_id).first()
        if user is None:
            raise NotFoundError("User not found.", code="USER_NOT_FOUND")

        if org is not None:
            membership = OrganizationMembership.objects.filter(
                organization=org, user=user
            ).first()
            if membership is None:
                raise NotFoundError(
                    "User does not belong to this organization.",
                    code="USER_NOT_IN_ORGANIZATION",
                )
            if not super_admin or request.data.get("scope") == "membership":
                is_active = bool(request.data.get("is_active", not membership.is_active))
                membership.is_active = is_active
                membership.save(update_fields=["is_active", "updated_at"])
                log_admin_action(
                    actor=request.user,
                    organization=org,
                    action="ORG_MEMBER_TOGGLE_ACTIVE",
                    entity_type="OrganizationMembership",
                    entity_id=str(membership.id),
                    after_data={"user_id": user.id, "is_active": is_active},
                    ip_address=get_client_ip(request),
                )
                return success_response(
                    data={
                        **UserSerializer(user).data,
                        "membership_active": membership.is_active,
                        "organization_id": org.id,
                    },
                    message=f"Organization membership active status set to {is_active}.",
                )

        is_active = bool(request.data.get("is_active", not user.is_active))
        user.is_active = is_active
        user.save(update_fields=["is_active", "updated_at"])
        log_admin_action(
            actor=request.user,
            organization=org,
            action="USER_TOGGLE_ACTIVE",
            entity_type="User",
            entity_id=str(user.id),
            after_data={"user_id": user.id, "is_active": is_active},
            ip_address=get_client_ip(request),
        )
        return success_response(
            data=UserSerializer(user).data,
            message=f"User active status set to {is_active}.",
        )
