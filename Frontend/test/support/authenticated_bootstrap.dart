import 'package:http/http.dart' as http;
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/services/app_bootstrap.dart';
import 'package:wise_investor/core/storage/secure_storage_service.dart';

/// Authenticated session used by app tests that inspect protected screens.
///
/// It deliberately overrides [AuthService.restoreSession] so widget tests do
/// not depend on platform storage or real HTTP while still exercising the
/// authenticated routing branch.
class AuthenticatedTestAuthService extends AuthService {
  AuthenticatedTestAuthService({required this.roles})
    : super(
        secureStorage: SecureStorageService(
          initialValues: <String, String>{
            'wise_investor_access_token': 'test-access-token',
            'wise_investor_refresh_token': 'test-refresh-token',
          },
        ),
      ) {
    updateSession(
      AuthSession(
        status: AuthStatus.authenticated,
        accessToken: 'test-access-token',
        refreshToken: 'test-refresh-token',
        role: roles.isEmpty ? null : roles.first,
        roles: roles,
        user: <String, dynamic>{
          'id': 1,
          'email': 'test@example.com',
          'is_verified': true,
          'is_active': true,
          'roles': roles,
        },
      ),
    );
  }

  final List<String> roles;

  @override
  Future<void> restoreSession() async {}
}

class _NoNetworkClient extends http.BaseClient {
  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) {
    throw StateError(
      'Unexpected HTTP request in a widget test: ${request.url}',
    );
  }
}

AppBootstrap bootstrapWithAuthService(
  AppFlavor flavor,
  AuthService authService,
) {
  return AppBootstrap.initialize(
    flavor: flavor,
    authServiceOverride: authService,
    httpClientOverride: _NoNetworkClient(),
  );
}

AppBootstrap authenticatedBootstrap(
  AppFlavor flavor, {
  List<String> roles = const <String>['USER'],
}) {
  return bootstrapWithAuthService(
    flavor,
    AuthenticatedTestAuthService(roles: roles),
  );
}
