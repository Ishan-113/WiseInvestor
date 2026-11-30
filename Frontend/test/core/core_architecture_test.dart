import 'package:flutter_test/flutter_test.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/models/paginated_response.dart';
import 'package:wise_investor/core/services/app_bootstrap.dart';

void main() {
  group('AppBootstrap and Core services', () {
    test('initializes independent configurations for user and admin', () {
      final userBootstrap = AppBootstrap.initialize(flavor: AppFlavor.user);
      final adminBootstrap = AppBootstrap.initialize(flavor: AppFlavor.admin);

      expect(userBootstrap.config.flavor, AppFlavor.user);
      expect(userBootstrap.config.appTitle, 'WiseInvestor');
      expect(adminBootstrap.config.flavor, AppFlavor.admin);
      expect(adminBootstrap.config.appTitle, 'WiseInvestor Admin');
      expect(userBootstrap.authService.isAuthenticated, isFalse);
      expect(adminBootstrap.authService.isAuthenticated, isFalse);
    });

    test('ApiClient resolves Django REST URIs and auth headers', () {
      final bootstrap = AppBootstrap.initialize(
        flavor: AppFlavor.user,
        configOverride: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1/',
        ),
      );

      final uri = bootstrap.apiClient.buildUri(
        'portfolios/',
        queryParameters: {'page': '2'},
      );
      expect(
        uri.toString(),
        'http://127.0.0.1:8000/api/v1/portfolios/?page=2',
      );

      expect(
        bootstrap.apiClient.buildHeaders().containsKey('Authorization'),
        isFalse,
      );

      bootstrap.authService.updateSession(
        const AuthSession(
          status: AuthStatus.authenticated,
          accessToken: 'test-jwt-token',
          role: 'investor',
        ),
      );

      final authHeaders = bootstrap.apiClient.buildHeaders();
      expect(authHeaders['Authorization'], 'Bearer test-jwt-token');
      expect(authHeaders['Accept'], 'application/json');

      bootstrap.authService.clearSession();
      expect(bootstrap.authService.isAuthenticated, isFalse);
      expect(
        bootstrap.apiClient.buildHeaders().containsKey('Authorization'),
        isFalse,
      );
    });

    test('PaginatedResponse parses DRF-style paginated JSON', () {
      final parsed = PaginatedResponse<String>.fromJson(
        <String, dynamic>{
          'count': 2,
          'next': 'http://127.0.0.1:8000/api/v1/items/?page=2',
          'previous': null,
          'results': <Map<String, dynamic>>[
            <String, dynamic>{'name': 'alpha'},
            <String, dynamic>{'name': 'beta'},
          ],
        },
        (item) => item['name'] as String,
      );

      expect(parsed.count, 2);
      expect(parsed.next, isNotNull);
      expect(parsed.previous, isNull);
      expect(parsed.results, <String>['alpha', 'beta']);
    });
  });
}
