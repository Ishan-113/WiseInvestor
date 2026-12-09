import '../../core/network/api_exception.dart';

/// Converts service-layer errors into short, user-safe authentication messages.
///
/// Backend messages are preserved when they are already presentable; raw
/// exception details, stack traces and request identifiers are never shown.
class AuthErrorMessage {
  const AuthErrorMessage._();

  static const String _generic =
      'We could not complete that request. Please try again.';
  static const int defaultCooldownSeconds = 60;

  static String from(Object? error) {
    if (error is ApiException) return _fromApiException(error);
    if (error is FormatException) {
      return 'The server returned an unexpected response. Please try again.';
    }
    return _generic;
  }

  static bool isCooldown(Object? error) {
    if (error is! ApiException) return false;
    final code = error.code.toUpperCase();
    return error.statusCode == 429 ||
        code == 'RATE_LIMIT_EXCEEDED' ||
        code == 'THROTTLED' ||
        code == 'OTP_COOLDOWN' ||
        code == 'OTP_MAX_ATTEMPTS';
  }

  static int retryAfterSeconds(Object? error) {
    if (error is ApiException) {
      final details = error.details;
      if (details is Map) {
        final value = details['retry_after_seconds'];
        if (value is int && value > 0) return value;
        if (value is num && value > 0) return value.round();
      }
    }
    return defaultCooldownSeconds;
  }

  static String _fromApiException(ApiException error) {
    final code = error.code.toUpperCase();
    switch (code) {
      case 'NETWORK_ERROR':
      case 'TIMEOUT_ERROR':
        return 'Unable to reach WiseInvestor right now. Check your connection and try again.';
      case 'MALFORMED_RESPONSE':
      case 'REQUEST_FAILED':
      case 'API_ERROR':
        return 'The server returned an unexpected response. Please try again.';
      case 'INVALID_CREDENTIALS':
      case 'AUTHENTICATION_FAILED':
        return 'The email or password is incorrect.';
      case 'INVALID_CURRENT_PASSWORD':
        return 'The current password is incorrect.';
      case 'NOT_AUTHENTICATED':
        return 'Please sign in to continue.';
      case 'TOKEN_NOT_VALID':
      case 'INVALID_TOKEN':
        return 'Your session has expired. Please sign in again.';
      case 'INVALID_OTP':
        return 'That code is invalid or has expired. Please request a new one.';
      case 'INVALID_GOOGLE_TOKEN':
      case 'INVALID_GOOGLE_AUDIENCE':
      case 'INVALID_GOOGLE_ISSUER':
      case 'INVALID_GOOGLE_CLAIMS':
        return 'Google sign-in could not be verified. Please try again.';
      case 'GOOGLE_EMAIL_UNVERIFIED':
        return 'Your Google account email is not verified.';
      case 'GOOGLE_OAUTH_NOT_CONFIGURED':
        return 'Google sign-in is currently unavailable.';
      case 'EMAIL_NOT_VERIFIED':
        return 'Please verify your email address before signing in.';
      case 'ACCOUNT_DISABLED':
        return 'This account has been disabled. Please contact support.';
      case 'EMAIL_ALREADY_REGISTERED':
        return 'An account with this email already exists. Please sign in.';
      case 'ACCOUNT_PENDING_VERIFICATION':
        return 'An account with this email is awaiting verification. Check your inbox or request a new code.';
      case 'MOBILE_ALREADY_REGISTERED':
        return 'An account with this mobile number already exists.';
      case 'ALREADY_VERIFIED':
        return 'This account is already verified. Please sign in.';
      case 'OTP_EXPIRED':
        return 'That code has expired. Please request a new one.';
      case 'OTP_COOLDOWN':
      case 'OTP_MAX_ATTEMPTS':
      case 'RATE_LIMIT_EXCEEDED':
      case 'THROTTLED':
        return 'Too many attempts. Please wait a moment before trying again.';
      case 'ORGANIZATION_ACCESS_DENIED':
        return 'Your account does not belong to the selected organization.';
      case 'ORGANIZATION_NOT_FOUND':
        return 'The selected organization could not be found.';
      case 'ORGANIZATION_INACTIVE':
        return 'The selected organization is currently inactive.';
      case 'ORGANIZATION_CONTEXT_REQUIRED':
        return 'Please select an organization before continuing.';
      case 'ORGANIZATION_MISMATCH':
      case 'INVALID_ORGANIZATION_SLUG':
      case 'INVALID_ORGANIZATION_ID':
        return 'The selected organization is invalid. Please select it again.';
      case 'OTP_STORE_UNAVAILABLE':
      case 'INTERNAL_SERVER_ERROR':
        return 'The service is temporarily unavailable. Please try again shortly.';
    }

    final status = error.statusCode;
    if (status != null && status >= 500) {
      return 'The service is temporarily unavailable. Please try again shortly.';
    }
    if (status == 429) {
      return 'Too many attempts. Please wait a moment before trying again.';
    }

    final message = error.message.trim();
    return message.isEmpty ? _generic : message;
  }
}
