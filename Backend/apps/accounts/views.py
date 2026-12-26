"""DRF API views for WiseInvestor authentication, OTP, Google OAuth2, and RBAC."""
import json

from django.http import JsonResponse
from django.views import View
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts import services
from apps.accounts.session_tokens import AbsoluteSessionRefreshSerializer
from apps.accounts.constants import OTPPurpose
from apps.accounts.models import Role, ThemePreference, User
from apps.accounts.serializers import (
    AuthSuccessPayloadSerializer,
    ChangePasswordSerializer,
    GoogleAuthSerializer,
    LoginOTPRequestSerializer,
    LoginOTPVerifySerializer,
    LoginSerializer,
    LogoutSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterSerializer,
    ResendOTPSerializer,
    RoleSerializer,
    TokenPairSerializer,
    UserRoleActionSerializer,
    UserSerializer,
    VerifyOTPSerializer,
)
from common import api_schema as schema
from common.exceptions import NotFoundError
from common.permissions import IsAdminRole, IsPlatformSuperAdmin, IsVerifiedUser
from common.utilities import mask_email, success_response


class RegisterView(APIView):
    """Register a new user account and dispatch a 6-digit Gmail OTP."""

    permission_classes = [AllowAny]
    throttle_scope = "auth_register"

    @extend_schema(
        tags=["Auth"],
        summary="Register user & send Gmail OTP",
        request=RegisterSerializer,
        responses={201: OpenApiResponse(description="User created and OTP sent.")},
    )
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user, expiry_seconds = services.register_user(
            first_name=data["first_name"],
            last_name=data.get("last_name", ""),
            email=data["email"],
            password=data["password"],
            mobile=data.get("mobile") or None,
            request=request,
            organization_slug=data.get("organization_slug") or None,
            organization_id=data.get("organization_id"),
        )
        return success_response(
            data={
                "user": UserSerializer(user).data,
                "otp_expires_in_seconds": expiry_seconds,
            },
            message=f"Verification OTP sent to {mask_email(user.email)}.",
            status_code=status.HTTP_201_CREATED,
        )


class VerifyOTPView(APIView):
    """Verify OTP, activate/verify the user account, and return JWT tokens."""

    permission_classes = [AllowAny]
    throttle_scope = "otp_verify"

    @extend_schema(
        tags=["Auth"],
        summary="Verify registration/login OTP",
        request=VerifyOTPSerializer,
        responses={200: AuthSuccessPayloadSerializer},
    )
    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user, tokens = services.verify_registration_or_login_otp(
            email=data["email"],
            otp=data["otp"],
            purpose=data.get("purpose", OTPPurpose.REGISTER_VERIFY),
            request=request,
            organization_slug=data.get("organization_slug") or None,
            organization_id=data.get("organization_id"),
        )
        return success_response(
            data={
                "user": UserSerializer(user).data,
                "tokens": tokens,
            },
            message="OTP verified successfully.",
        )


class ResendOTPView(APIView):
    """Resend an OTP via Gmail SMTP respecting the 60-second cooldown."""

    permission_classes = [AllowAny]
    throttle_scope = "otp_request"

    @extend_schema(
        tags=["Auth"],
        summary="Resend OTP with cooldown enforcement",
        request=ResendOTPSerializer,
        responses={200: OpenApiResponse(description="OTP resent if eligible.")},
    )
    def post(self, request):
        serializer = ResendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        expiry_seconds = services.resend_otp(
            request=request, email=data["email"],
            purpose=data.get("purpose", OTPPurpose.REGISTER_VERIFY),
        )
        return success_response(
            data={"otp_expires_in_seconds": expiry_seconds},
            message="If the account is eligible, a new OTP has been sent to your email.",
        )


class LoginView(APIView):
    """Check the password and send the second-step sign-in code."""

    permission_classes = [AllowAny]
    throttle_scope = "auth_login"

    @extend_schema(
        tags=["Auth"],
        summary="Check email and password, then send OTP",
        request=LoginSerializer,
        responses={200: OpenApiResponse(description="Password checked; OTP challenge issued.")},
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        challenge = services.login_with_password(
            email=data["email"],
            password=data["password"],
            request=request,
            organization_slug=data.get("organization_slug") or None,
            organization_id=data.get("organization_id"),
        )
        return success_response(
            data=challenge,
            message="Password accepted. The sign-in code has been requested.",
        )


class LoginOTPRequestView(APIView):
    """Resend the second-step sign-in code."""

    permission_classes = [AllowAny]
    throttle_scope = "otp_request"

    @extend_schema(
        tags=["Auth"],
        summary="Resend sign-in OTP",
        request=LoginOTPRequestSerializer,
        responses={200: OpenApiResponse(description="Login OTP sent if eligible.")},
    )
    def post(self, request):
        serializer = LoginOTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        challenge = services.request_login_otp(
            challenge=data["challenge"],
            email=data["email"],
            request=request,
            organization_slug=data.get("organization_slug") or None,
            organization_id=data.get("organization_id"),
        )
        return success_response(
            data=challenge,
            message="A fresh sign-in code has been requested.",
        )


class LoginOTPStatusView(APIView):
    """Read mail delivery status for a password-verified sign-in challenge."""
    permission_classes = [AllowAny]
    throttle_scope = "otp_delivery_status"

    @extend_schema(
        request=LoginOTPRequestSerializer,
        responses={200: schema.success("LoginDelivery",
            delivery_status=serializers.CharField())},
    )
    def post(self, request):
        serializer = LoginOTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        state = services.login_otp_delivery_status(
            challenge=data["challenge"], email=data["email"], request=request,
            organization_slug=data.get("organization_slug") or None,
            organization_id=data.get("organization_id"),
        )
        response = success_response(data={"delivery_status": state})
        response["Cache-Control"] = "no-store"
        return response


class LoginOTPVerifyView(APIView):
    """Verify both the challenge and the code before returning tokens."""

    permission_classes = [AllowAny]
    throttle_scope = "otp_verify"

    @extend_schema(
        tags=["Auth"],
        summary="Verify sign-in code",
        request=LoginOTPVerifySerializer,
        responses={200: AuthSuccessPayloadSerializer},
    )
    def post(self, request):
        serializer = LoginOTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user, tokens = services.verify_login_otp(
            challenge=data["challenge"],
            email=data["email"],
            otp=data["otp"],
            request=request,
            organization_slug=data.get("organization_slug") or None,
            organization_id=data.get("organization_id"),
        )
        return success_response(
            data={
                "user": UserSerializer(user).data,
                "tokens": tokens,
            },
            message="Login successful.",
        )


class GoogleAuthView(APIView):
    """Authenticate or register via a Google OAuth2 ID token."""

    permission_classes = [AllowAny]
    throttle_scope = "auth_google"

    @extend_schema(
        tags=["Auth"],
        summary="Sign in with Google / Gmail ID token",
        request=GoogleAuthSerializer,
        responses={200: AuthSuccessPayloadSerializer},
    )
    def post(self, request):
        serializer = GoogleAuthSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user, tokens, created = services.authenticate_with_google(
            raw_id_token=data["id_token"],
            request=request,
            organization_slug=data.get("organization_slug") or None,
            organization_id=data.get("organization_id"),
        )
        return success_response(
            data={
                "user": UserSerializer(user).data,
                "tokens": tokens,
                "is_new_user": created,
            },
            message="Google authentication successful.",
        )


class CustomTokenRefreshView(TokenRefreshView):
    """Rotate refresh token, blacklist the previous one, and return a new JWT pair."""

    permission_classes = [AllowAny]
    serializer_class = AbsoluteSessionRefreshSerializer

    @extend_schema(
        tags=["Auth"],
        summary="Refresh JWT access token",
        request=AbsoluteSessionRefreshSerializer,
        responses={200: TokenPairSerializer},
    )
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        return success_response(
            data=response.data,
            message="Token refreshed successfully.",
            status_code=response.status_code,
        )


class LogoutView(APIView):
    """Blacklist the supplied refresh token to sign out."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Auth"],
        summary="Logout and blacklist refresh token",
        request=LogoutSerializer,
        responses={200: OpenApiResponse(description="Logged out successfully.")},
    )
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.logout_user(
            refresh_token_str=serializer.validated_data["refresh"]
        )
        return success_response(message="Logged out successfully.")


class PasswordResetRequestView(APIView):
    """Send a password reset OTP via Gmail SMTP."""

    permission_classes = [AllowAny]
    throttle_scope = "otp_request"

    @extend_schema(
        tags=["Auth"],
        summary="Request password reset OTP",
        request=PasswordResetRequestSerializer,
        responses={200: OpenApiResponse(description="Password reset OTP sent if eligible.")},
    )
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expiry_seconds = services.request_password_reset(
            email=serializer.validated_data["email"], request=request
        )
        return success_response(
            data={"otp_expires_in_seconds": expiry_seconds},
            message="If an active account exists, a password reset OTP has been sent.",
        )


class PasswordResetConfirmView(APIView):
    """Verify password reset OTP, set new password, and revoke active sessions."""

    permission_classes = [AllowAny]
    throttle_scope = "otp_verify"

    @extend_schema(
        tags=["Auth"],
        summary="Confirm password reset with OTP",
        request=PasswordResetConfirmSerializer,
        responses={200: OpenApiResponse(description="Password updated successfully.")},
    )
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        services.confirm_password_reset(
            request=request, email=data["email"],
            otp=data["otp"],
            new_password=data["new_password"],
        )
        return success_response(
            message="Password reset successfully. Please sign in with your new password."
        )


class MeView(APIView):
    """Return the currently authenticated user's account summary and RBAC roles."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Auth"],
        summary="Get current authenticated user",
        responses={200: UserSerializer},
    )
    def get(self, request):
        return success_response(data=UserSerializer(request.user).data)


class ChangePasswordView(APIView):
    """Change password for the authenticated user."""

    permission_classes = [IsVerifiedUser]

    @extend_schema(
        tags=["Auth"],
        summary="Change authenticated user's password",
        request=ChangePasswordSerializer,
        responses={200: OpenApiResponse(description="Password changed successfully.")},
    )
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        services.change_password(
            user=request.user,
            current_password=data.get("current_password", ""),
            new_password=data["new_password"],
        )
        return success_response(
            message="Password changed successfully. Please sign in again."
        )


class RoleListView(APIView):
    """List all platform RBAC roles (ADMIN only)."""

    permission_classes = [IsAdminRole]

    @extend_schema(
        tags=["Auth - RBAC"],
        summary="List RBAC roles (Admin only)",
        responses={200: RoleSerializer(many=True)},
    )
    def get(self, request):
        roles = Role.objects.all()
        return success_response(data=RoleSerializer(roles, many=True).data)


class UserRoleAssignView(APIView):
    """Assign a global RBAC role to a user (Platform Super Admin only)."""

    permission_classes = [IsPlatformSuperAdmin]

    @extend_schema(
        tags=["Auth - RBAC"],
        summary="Assign RBAC role to user (Admin only)",
        request=UserRoleActionSerializer,
        responses={200: UserSerializer},
    )
    def post(self, request):
        serializer = UserRoleActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        target_user = User.objects.filter(id=data["user_id"]).first()
        if target_user is None:
            raise NotFoundError("Target user not found.", code="USER_NOT_FOUND")

        services.assign_role(
            target_user, data["role_name"], assigned_by=request.user
        )
        return success_response(
            data=UserSerializer(target_user).data,
            message=f"Role {data['role_name']} assigned successfully.",
        )


class UserRoleRevokeView(APIView):
    """Revoke a global RBAC role from a user (Platform Super Admin only)."""

    permission_classes = [IsPlatformSuperAdmin]

    @extend_schema(
        tags=["Auth - RBAC"],
        summary="Revoke RBAC role from user (Admin only)",
        request=UserRoleActionSerializer,
        responses={200: UserSerializer},
    )
    def post(self, request):
        serializer = UserRoleActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        target_user = User.objects.filter(id=data["user_id"]).first()
        if target_user is None:
            raise NotFoundError("Target user not found.", code="USER_NOT_FOUND")

        services.revoke_role(target_user, data["role_name"])
        return success_response(
            data=UserSerializer(target_user).data,
            message=f"Role {data['role_name']} revoked successfully.",
        )


class UserThemePreferenceView(View):
    """Persist the authenticated user's global UI theme preference ('dark' or 'light')."""

    def post(self, request):
        if not request.user or not request.user.is_authenticated:
            return JsonResponse({"detail": "Authentication required."}, status=401)
        theme = None
        if request.content_type and "application/json" in request.content_type:
            try:
                payload = json.loads(request.body.decode("utf-8") or "{}")
                theme = payload.get("theme")
            except (ValueError, UnicodeDecodeError):
                return JsonResponse({"detail": "Invalid JSON payload."}, status=400)
        else:
            theme = request.POST.get("theme")

        if theme not in (ThemePreference.DARK, ThemePreference.LIGHT):
            return JsonResponse(
                {"detail": "Invalid theme. Must be 'dark' or 'light'."}, status=400
            )

        if request.user.theme_preference != theme:
            request.user.theme_preference = theme
            request.user.save(update_fields=["theme_preference", "updated_at"])

        return JsonResponse({"theme": request.user.theme_preference})
