"""Views for user profile self-service and admin user management."""
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.serializers import UserSerializer
from apps.users.models import UserProfile
from apps.users.serializers import UserProfileSerializer
from common.exceptions import NotFoundError
from common.pagination import StandardPageNumberPagination
from common.permissions import IsAdminRole, IsAdminOrSupport, IsVerifiedUser
from common.utilities import success_response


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
    """List platform users (ADMIN / SUPPORT)."""

    permission_classes = [IsAdminOrSupport]

    @extend_schema(tags=["Admin - Users"], summary="List users", responses={200: UserSerializer(many=True)})
    def get(self, request):
        qs = User.objects.all().order_by("-created_at")
        email_q = request.query_params.get("search")
        if email_q:
            qs = qs.filter(email__icontains=email_q.strip())
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(UserSerializer(page, many=True).data)


class AdminUserToggleActiveView(APIView):
    """Enable or disable a user account (ADMIN only)."""

    permission_classes = [IsAdminRole]

    @extend_schema(tags=["Admin - Users"], summary="Toggle user active status")
    def post(self, request, user_id: int):
        user = User.objects.filter(id=user_id).first()
        if user is None:
            raise NotFoundError("User not found.", code="USER_NOT_FOUND")
        is_active = bool(request.data.get("is_active", not user.is_active))
        user.is_active = is_active
        user.save(update_fields=["is_active", "updated_at"])
        return success_response(
            data=UserSerializer(user).data,
            message=f"User active status set to {is_active}.",
        )
