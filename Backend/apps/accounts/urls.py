"""URL routing for `/api/v1/auth/`."""
from django.urls import path

from apps.accounts.views import (
    ChangePasswordView,
    CustomTokenRefreshView,
    GoogleAuthView,
    LoginOTPRequestView,
    LoginOTPStatusView,
    LoginOTPVerifyView,
    LoginView,
    LogoutView,
    MeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegisterView,
    ResendOTPView,
    RoleListView,
    UserRoleAssignView,
    UserRoleRevokeView,
    VerifyOTPView,
)

app_name = "accounts"

urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path("verify-otp/", VerifyOTPView.as_view(), name="verify-otp"),
    path("resend-otp/", ResendOTPView.as_view(), name="resend-otp"),
    path("login/", LoginView.as_view(), name="login"),
    path("login-otp/status/", LoginOTPStatusView.as_view(), name="login-otp-status"),
    path("login-otp/request/", LoginOTPRequestView.as_view(), name="login-otp-request"),
    path("login-otp/verify/", LoginOTPVerifyView.as_view(), name="login-otp-verify"),
    path("google/", GoogleAuthView.as_view(), name="google-auth"),
    path("token/refresh/", CustomTokenRefreshView.as_view(), name="token-refresh"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path(
        "password-reset/request/",
        PasswordResetRequestView.as_view(),
        name="password-reset-request",
    ),
    path(
        "password-reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password-reset-confirm",
    ),
    path("me/", MeView.as_view(), name="me"),
    path("change-password/", ChangePasswordView.as_view(), name="change-password"),
    path("roles/", RoleListView.as_view(), name="roles-list"),
    path("roles/assign/", UserRoleAssignView.as_view(), name="roles-assign"),
    path("roles/revoke/", UserRoleRevokeView.as_view(), name="roles-revoke"),
]
