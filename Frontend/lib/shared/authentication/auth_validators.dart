/// Client-side validation mirroring the backend authentication serializers.
///
/// The backend remains authoritative for password strength rules that cannot
/// be reproduced safely on the client (common-password and similarity checks).
class AuthValidators {
  const AuthValidators._();

  static const int emailMaxLength = 255;
  static const int nameMaxLength = 100;
  static const int passwordMinLength = 8;
  static const int passwordMaxLength = 128;
  static const int mobileMaxLength = 20;
  static const int otpLength = 6;

  static final RegExp emailPattern = RegExp(r'^[^\s@]+@[^\s@]+\.[^\s@]+$');
  static final RegExp mobilePattern = RegExp(r'^\+?[1-9]\d{6,14}$');
  static final RegExp digitsOnly = RegExp(r'^\d+$');

  static String? email(String? value) {
    final text = value?.trim() ?? '';
    if (text.isEmpty) return 'Email is required.';
    if (text.length > emailMaxLength) return 'Email is too long.';
    if (!emailPattern.hasMatch(text)) return 'Enter a valid email address.';
    return null;
  }

  static String? firstName(String? value) => _name(value, 'First name');

  static String? lastName(String? value) => _optionalName(value, 'Last name');

  static String? loginPassword(String? value, {String label = 'Password'}) {
    final text = value ?? '';
    if (text.isEmpty) return '$label is required.';
    return null;
  }

  static String? password(String? value, {String label = 'Password'}) {
    final text = value ?? '';
    if (text.isEmpty) return '$label is required.';
    if (text.length < passwordMinLength) {
      return '$label must be at least $passwordMinLength characters.';
    }
    if (text.length > passwordMaxLength) {
      return '$label must be no more than $passwordMaxLength characters.';
    }
    if (digitsOnly.hasMatch(text)) {
      return '$label cannot contain only numbers.';
    }
    return null;
  }

  static String? confirmPassword(String? value, String password) {
    final text = value ?? '';
    if (text.isEmpty) return 'Please confirm your password.';
    if (text != password) return 'Passwords do not match.';
    return null;
  }

  static String? mobile(String? value) {
    final text = value?.trim() ?? '';
    if (text.isEmpty) return null;
    if (text.length > mobileMaxLength) return 'Mobile number is too long.';
    if (!mobilePattern.hasMatch(text)) {
      return 'Use 7-15 digits with an optional leading +.';
    }
    return null;
  }

  static String? otp(String? value) {
    final text = value?.trim() ?? '';
    if (text.isEmpty) return 'Enter the 6-digit code.';
    if (text.length != otpLength || !digitsOnly.hasMatch(text)) {
      return 'The code must be exactly $otpLength digits.';
    }
    return null;
  }

  static String sanitizeOtp(String value) {
    final digits = value.replaceAll(RegExp(r'\D'), '');
    return digits.length > otpLength ? digits.substring(0, otpLength) : digits;
  }

  static String? _name(String? value, String label) {
    final text = value?.trim() ?? '';
    if (text.isEmpty) return '$label is required.';
    if (text.length > nameMaxLength) {
      return '$label must be no more than $nameMaxLength characters.';
    }
    return null;
  }

  static String? _optionalName(String? value, String label) {
    final text = value?.trim() ?? '';
    if (text.isEmpty) return null;
    if (text.length > nameMaxLength) {
      return '$label must be no more than $nameMaxLength characters.';
    }
    return null;
  }
}
