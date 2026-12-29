import '../network/api_client.dart';
import '../config/app_environment.dart';

/// Service layer connecting Flutter frontend to Django backend authentication endpoints.
///
/// Uses relative endpoint paths combined with [ApiClient].
class AuthApiService {
  const AuthApiService({required this.apiClient});

  final ApiClient apiClient;

  // Local development sends OTP mail synchronously. Keep other request
  // deadlines unchanged, and never retry a timed-out submission automatically.
  Duration? get _localOtpTimeout =>
      apiClient.config.environment == AppEnvironment.development &&
          apiClient.config.requestTimeout < const Duration(seconds: 60)
      ? const Duration(seconds: 60)
      : null;

  Map<String, String>? _organizationHeaders(String? organizationSlug) {
    final normalized = organizationSlug?.trim();
    if (normalized == null || normalized.isEmpty) return null;
    return <String, String>{'X-Organization-Slug': normalized};
  }

  /// Register a new user account.
  Future<Map<String, dynamic>> register({
    required String firstName,
    String lastName = '',
    required String email,
    required String password,
    String? mobile,
    String? organizationSlug,
  }) async {
    final normalizedOrgSlug = organizationSlug?.trim();
    final body = <String, dynamic>{
      'first_name': firstName,
      'last_name': lastName,
      'email': email,
      'password': password,
      'confirm_password': password,
      if (mobile != null && mobile.isNotEmpty) 'mobile': mobile,
      if (normalizedOrgSlug != null && normalizedOrgSlug.isNotEmpty)
        'organization_slug': normalizedOrgSlug,
    };

    final response = await apiClient.post(
      '/auth/register/',
      body: body,
      headers: _organizationHeaders(normalizedOrgSlug),
      includeAuth: false,
      allowAuthRetry: false,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Verify registration or login OTP.
  Future<Map<String, dynamic>> verifyOtp({
    required String email,
    required String otp,
    String purpose = 'REGISTER_VERIFY',
    String? organizationSlug,
  }) async {
    final normalizedOrgSlug = organizationSlug?.trim();
    final body = <String, dynamic>{
      'email': email,
      'otp': otp,
      'purpose': purpose,
      if (normalizedOrgSlug != null && normalizedOrgSlug.isNotEmpty)
        'organization_slug': normalizedOrgSlug,
    };

    final response = await apiClient.post(
      '/auth/verify-otp/',
      body: body,
      headers: _organizationHeaders(normalizedOrgSlug),
      includeAuth: false,
      allowAuthRetry: false,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Resend OTP with cooldown enforcement.
  Future<Map<String, dynamic>> resendOtp({
    required String email,
    String purpose = 'REGISTER_VERIFY',
    String? organizationSlug,
  }) async {
    final body = <String, dynamic>{'email': email, 'purpose': purpose};

    final response = await apiClient.post(
      '/auth/resend-otp/',
      body: body,
      headers: _organizationHeaders(organizationSlug),
      includeAuth: false,
      allowAuthRetry: false,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Email & password login.
  Future<Map<String, dynamic>> login({
    required String email,
    required String password,
    String? organizationSlug,
  }) async {
    final normalizedOrgSlug = organizationSlug?.trim();
    final body = <String, dynamic>{
      'email': email,
      'password': password,
      if (normalizedOrgSlug != null && normalizedOrgSlug.isNotEmpty)
        'organization_slug': normalizedOrgSlug,
    };

    final response = await apiClient.post(
      '/auth/login/',
      body: body,
      headers: _organizationHeaders(normalizedOrgSlug),
      includeAuth: false,
      allowAuthRetry: false,
      requestTimeout: _localOtpTimeout,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Resend a code for a password-verified challenge.
  Future<Map<String, dynamic>> requestLoginOtp({
    required String email,
    required String challenge,
    String? organizationSlug,
  }) async {
    final normalizedOrgSlug = organizationSlug?.trim();
    final body = <String, dynamic>{
      'email': email,
      'challenge': challenge,
      if (normalizedOrgSlug != null && normalizedOrgSlug.isNotEmpty)
        'organization_slug': normalizedOrgSlug,
    };
    final response = await apiClient.post(
      '/auth/login-otp/request/',
      body: body,
      headers: _organizationHeaders(normalizedOrgSlug),
      includeAuth: false,
      allowAuthRetry: false,
      requestTimeout: _localOtpTimeout,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Poll only the password-verified challenge; no tokens are returned.
  Future<String> loginOtpDeliveryStatus({
    required String email,
    required String challenge,
    String? organizationSlug,
  }) async {
    final normalized = organizationSlug?.trim();
    final response = await apiClient.post(
      '/auth/login-otp/status/',
      body: {
        'email': email,
        'challenge': challenge,
        if (normalized != null && normalized.isNotEmpty)
          'organization_slug': normalized,
      },
      headers: _organizationHeaders(normalized),
      includeAuth: false,
      allowAuthRetry: false,
    );
    final status = response is Map ? response['delivery_status'] : null;
    return const ['queued', 'sent', 'failed', 'requested'].contains(status)
        ? status as String
        : 'unavailable';
  }

  /// Complete a password-verified login challenge.
  Future<Map<String, dynamic>> verifyLoginOtp({
    required String email,
    required String challenge,
    required String otp,
    String? organizationSlug,
  }) async {
    final normalizedOrgSlug = organizationSlug?.trim();
    final body = <String, dynamic>{
      'email': email,
      'challenge': challenge,
      'otp': otp,
      if (normalizedOrgSlug != null && normalizedOrgSlug.isNotEmpty)
        'organization_slug': normalizedOrgSlug,
    };
    final response = await apiClient.post(
      '/auth/login-otp/verify/',
      body: body,
      headers: _organizationHeaders(normalizedOrgSlug),
      includeAuth: false,
      allowAuthRetry: false,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Sign in with Google OAuth2 ID token.
  Future<Map<String, dynamic>> googleAuth({
    required String idToken,
    String? organizationSlug,
  }) async {
    final normalizedOrgSlug = organizationSlug?.trim();
    final body = <String, dynamic>{
      'id_token': idToken,
      if (normalizedOrgSlug != null && normalizedOrgSlug.isNotEmpty)
        'organization_slug': normalizedOrgSlug,
    };
    final response = await apiClient.post(
      '/auth/google/',
      body: body,
      headers: _organizationHeaders(normalizedOrgSlug),
      includeAuth: false,
      allowAuthRetry: false,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Retrieve current authenticated user profile and roles.
  Future<Map<String, dynamic>> fetchMe({bool allowAuthRetry = true}) async {
    final response = await apiClient.get(
      '/auth/me/',
      includeAuth: true,
      allowAuthRetry: allowAuthRetry,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Refresh JWT access token.
  Future<Map<String, dynamic>> refreshToken({
    required String refreshToken,
  }) async {
    final body = <String, dynamic>{'refresh': refreshToken};
    final response = await apiClient.post(
      '/auth/token/refresh/',
      body: body,
      includeAuth: false,
      allowAuthRetry: false,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Logout and blacklist refresh token.
  Future<void> logout({required String refreshToken, String? accessToken}) async {
    final body = <String, dynamic>{'refresh': refreshToken};
    await apiClient.post(
      '/auth/logout/',
      headers: accessToken == null ? null : {'Authorization': 'Bearer $accessToken'},
      body: body,
      includeAuth: true,
      allowAuthRetry: false,
    );
  }

  /// Request password reset OTP.
  Future<Map<String, dynamic>> requestPasswordReset({
    required String email,
    String? organizationSlug,
  }) async {
    final body = <String, dynamic>{'email': email};
    final response = await apiClient.post(
      '/auth/password-reset/request/',
      body: body,
      headers: _organizationHeaders(organizationSlug),
      includeAuth: false,
      allowAuthRetry: false,
    );
    return response is Map<String, dynamic> ? response : <String, dynamic>{};
  }

  /// Confirm password reset with OTP.
  Future<void> confirmPasswordReset({
    required String email,
    String? organizationSlug,
    required String otp,
    required String newPassword,
  }) async {
    final body = <String, dynamic>{
      'email': email,
      'otp': otp,
      'new_password': newPassword,
      'confirm_password': newPassword,
    };
    await apiClient.post(
      '/auth/password-reset/confirm/',
      body: body,
      headers: _organizationHeaders(organizationSlug),
      includeAuth: false,
      allowAuthRetry: false,
    );
  }

  /// Change password for authenticated user.
  Future<void> changePassword({
    String currentPassword = '',
    required String newPassword,
  }) async {
    final body = <String, dynamic>{
      'current_password': currentPassword,
      'new_password': newPassword,
      'confirm_password': newPassword,
    };
    await apiClient.post(
      '/auth/change-password/',
      body: body,
      includeAuth: true,
    );
  }
}
