import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/network/api_exception.dart';
import 'package:wise_investor/core/storage/secure_storage_service.dart';

enum FakeRestoreOutcome { unauthenticated, restoring, authenticated }

class FakeAuthCall {
  const FakeAuthCall(this.name, this.values);

  final String name;
  final Map<String, Object?> values;

  @override
  String toString() => '$name $values';
}

/// Deterministic [AuthService] double for Phase 5D UI tests.
///
/// It records every call, can emit backend-shaped failures, and moves the
/// session through real [AuthSession] objects so routing tests exercise the
/// same listener path as production.
class FakeAuthService extends AuthService {
  FakeAuthService({
    this.initialSession = const AuthSession.unauthenticated(),
    this.restoreOutcome = FakeRestoreOutcome.unauthenticated,
    this.authenticatedRoles = const <String>['USER'],
    Map<String, Object> failures = const <String, Object>{},
  }) : _failures = Map<String, Object>.from(failures),
       super(
         secureStorage: SecureStorageService(initialValues: <String, String>{}),
       ) {
    updateSession(initialSession);
  }

  final AuthSession initialSession;
  final FakeRestoreOutcome restoreOutcome;
  final List<String> authenticatedRoles;
  final Map<String, Object> _failures;
  final List<FakeAuthCall> calls = <FakeAuthCall>[];

  static AuthSession authenticatedSession({
    List<String> roles = const <String>['USER'],
    String email = 'test@example.com',
    bool needsOnboarding = false,
  }) {
    return AuthSession(
      status: AuthStatus.authenticated,
      accessToken: 'access-token',
      refreshToken: 'refresh-token',
      role: roles.isEmpty ? null : roles.first,
      roles: roles,
      user: <String, dynamic>{
        'id': 7,
        'first_name': 'Test',
        'last_name': 'User',
        'email': email,
        'is_verified': true,
        'is_active': true,
        'roles': roles,
      },
      needsOnboarding: needsOnboarding,
    );
  }

  AuthSession get _sessionAfterAuth =>
      authenticatedSession(roles: authenticatedRoles);

  Future<AuthSession> _sessionForEmail(String email) async {
    final session = authenticatedSession(
      roles: authenticatedRoles,
      email: email.isEmpty ? 'test@example.com' : email,
    );
    if (authenticatedRoles.contains('ADMIN') &&
        !authenticatedRoles.contains('USER')) {
      return session.copyWith(needsOnboarding: false);
    }
    final needsOnboarding = await AuthService.shouldShowBrokerOnboarding(
      session.user,
    );
    return session.copyWith(needsOnboarding: needsOnboarding);
  }

  bool didCall(String name) => calls.any((call) => call.name == name);

  FakeAuthCall? call(String name) {
    for (final item in calls.reversed) {
      if (item.name == name) return item;
    }
    return null;
  }

  void failNext(String name, Object error) => _failures[name] = error;

  void _record(String name, Map<String, Object?> values) {
    calls.add(FakeAuthCall(name, values));
  }

  Object? _failure(String name) => _failures[name];

  Future<void> _maybeFail(String name) async {
    final error = _failure(name);
    if (error != null) throw error;
  }

  @override
  Future<void> restoreSession() async {
    _record('restoreSession', <String, Object?>{});
    await _maybeFail('restoreSession');
    switch (restoreOutcome) {
      case FakeRestoreOutcome.unauthenticated:
        updateSession(const AuthSession.unauthenticated());
      case FakeRestoreOutcome.restoring:
        updateSession(
          const AuthSession.restoring(
            accessToken: 'stored-access',
            refreshToken: 'stored-refresh',
          ),
        );
      case FakeRestoreOutcome.authenticated:
        updateSession(_sessionAfterAuth);
    }
  }

  @override
  Future<String> login({
    required String email,
    required String password,
    String? organizationSlug,
  }) async {
    _record('login', <String, Object?>{
      'email': email,
      'password': password,
      'organizationSlug': organizationSlug,
    });
    await _maybeFail('login');
    return 'test-login-challenge';
  }

  @override
  Future<Map<String, dynamic>> register({
    required String firstName,
    String lastName = '',
    required String email,
    required String password,
    String? mobile,
    String? organizationSlug,
  }) async {
    _record('register', <String, Object?>{
      'firstName': firstName,
      'lastName': lastName,
      'email': email,
      'password': password,
      'mobile': mobile,
      'organizationSlug': organizationSlug,
    });
    await _maybeFail('register');
    return <String, dynamic>{
      'user': <String, dynamic>{'email': email},
      'otp_expires_in_seconds': 300,
    };
  }

  @override
  Future<void> verifyOtp({
    required String email,
    required String otp,
    String purpose = 'REGISTER_VERIFY',
    String? organizationSlug,
  }) async {
    _record('verifyOtp', <String, Object?>{
      'email': email,
      'otp': otp,
      'purpose': purpose,
      'organizationSlug': organizationSlug,
    });
    await _maybeFail('verifyOtp');
    updateSession(await _sessionForEmail(email));
  }

  @override
  Future<void> requestLoginOtp({
    required String email,
    required String challenge,
    String? organizationSlug,
  }) async {
    _record('requestLoginOtp', <String, Object?>{
      'email': email,
      'challenge': challenge,
      'organizationSlug': organizationSlug,
    });
    await _maybeFail('requestLoginOtp');
  }

  @override
  Future<void> verifyLoginOtp({
    required String email,
    required String challenge,
    required String otp,
    String? organizationSlug,
  }) async {
    _record('verifyLoginOtp', <String, Object?>{
      'email': email,
      'challenge': challenge,
      'otp': otp,
      'organizationSlug': organizationSlug,
    });
    await _maybeFail('verifyLoginOtp');
    updateSession(await _sessionForEmail(email));
  }

  @override
  Future<Map<String, dynamic>> resendOtp({
    required String email,
    String purpose = 'REGISTER_VERIFY',
    String? organizationSlug,
  }) async {
    _record('resendOtp', <String, Object?>{'email': email, 'purpose': purpose});
    await _maybeFail('resendOtp');
    return <String, dynamic>{'otp_expires_in_seconds': 300};
  }

  @override
  Future<Map<String, dynamic>> requestPasswordReset({
    required String email,
    String? organizationSlug,
  }) async {
    _record('requestPasswordReset', <String, Object?>{'email': email});
    await _maybeFail('requestPasswordReset');
    return <String, dynamic>{'otp_expires_in_seconds': 300};
  }

  @override
  Future<void> confirmPasswordReset({
    required String email,
    String? organizationSlug,
    required String otp,
    required String newPassword,
  }) async {
    _record('confirmPasswordReset', <String, Object?>{
      'email': email,
      'otp': otp,
      'newPassword': newPassword,
    });
    await _maybeFail('confirmPasswordReset');
  }

  @override
  Future<void> logout() async {
    _record('logout', <String, Object?>{});
    await _maybeFail('logout');
    updateSession(const AuthSession.unauthenticated());
  }

  @override
  Future<void> clearSession() async {
    _record('clearSession', <String, Object?>{});
    updateSession(const AuthSession.unauthenticated());
  }
}

ApiException authFailure(
  String code, {
  String message = 'Backend rejected request.',
}) {
  return ApiException(message: message, code: code, statusCode: 400);
}
