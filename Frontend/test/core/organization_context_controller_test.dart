import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart' as http_testing;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/organizations/organization_api_service.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';

http.Response _jsonResponse(Object body, {int statusCode = 200}) {
  return http.Response(
    jsonEncode(body),
    statusCode,
    headers: const <String, String>{'content-type': 'application/json'},
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  test(
    'OrganizationApiService fetches active organizations without auth headers',
    () async {
      final requests = <http.Request>[];
      final authService = AuthService()
        ..updateSession(
          const AuthSession(
            status: AuthStatus.authenticated,
            accessToken: 'secret-token',
            refreshToken: 'refresh-token',
          ),
        );
      final apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: authService,
        client: http_testing.MockClient((request) async {
          requests.add(request);
          return _jsonResponse(<String, dynamic>{
            'success': true,
            'data': <Map<String, dynamic>>[
              <String, dynamic>{
                'id': 1,
                'name': 'Alpha Capital',
                'slug': 'alpha-capital',
                'code': 'ALPHA',
                'description': 'Alpha advisory',
              },
              <String, dynamic>{
                'id': 2,
                'name': 'Beta Wealth',
                'slug': 'beta-wealth',
                'code': 'BETA',
                'description': 'Beta advisory',
              },
            ],
          });
        }),
      );

      final service = OrganizationApiService(apiClient: apiClient);
      final orgs = await service.fetchOrganizations(search: 'Alpha');

      expect(orgs, hasLength(2));
      expect(orgs.first.name, 'Alpha Capital');
      expect(orgs.first.slug, 'alpha-capital');
      expect(requests.single.url.path, '/api/v1/organizations/');
      expect(requests.single.url.queryParameters['search'], 'Alpha');
      expect(requests.single.headers.containsKey('authorization'), isFalse);
    },
  );

  test(
    'OrganizationContextController restores saved selection and clears stale slug',
    () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        OrganizationContextController.preferenceKey: 'beta-wealth',
      });

      final apiClient = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: AuthService(),
        client: http_testing.MockClient((_) async {
          return _jsonResponse(<String, dynamic>{
            'success': true,
            'data': <Map<String, dynamic>>[
              <String, dynamic>{
                'id': 1,
                'name': 'Alpha Capital',
                'slug': 'alpha-capital',
                'code': 'ALPHA',
              },
              <String, dynamic>{
                'id': 2,
                'name': 'Beta Wealth',
                'slug': 'beta-wealth',
                'code': 'BETA',
              },
            ],
          });
        }),
      );

      final controller = OrganizationContextController(
        apiService: OrganizationApiService(apiClient: apiClient),
      );
      addTearDown(controller.dispose);

      await controller.loadOrganizations();
      expect(controller.selectedOrganization?.slug, 'beta-wealth');

      // Now simulate an inactive/removed persisted organization.
      SharedPreferences.setMockInitialValues(<String, Object>{
        OrganizationContextController.preferenceKey: 'removed-org',
      });
      final controller2 = OrganizationContextController(
        apiService: OrganizationApiService(apiClient: apiClient),
      );
      addTearDown(controller2.dispose);

      await controller2.loadOrganizations();
      expect(controller2.selectedOrganization, isNull);
    },
  );

  test(
    'OrganizationContextController syncs default organization from authenticated session',
    () {
      final controller = OrganizationContextController();
      addTearDown(controller.dispose);

      controller.syncFromAuthenticatedSession(
        const AuthSession(
          status: AuthStatus.authenticated,
          accessToken: 'a',
          refreshToken: 'r',
          user: <String, dynamic>{
            'id': 7,
            'email': 'investor@example.com',
            'organizations': <Map<String, dynamic>>[
              <String, dynamic>{
                'organization_id': 10,
                'organization_name': 'Alpha Capital',
                'organization_slug': 'alpha-capital',
                'organization_code': 'ALPHA',
                'role_name': 'USER',
                'is_default': false,
              },
              <String, dynamic>{
                'organization_id': 20,
                'organization_name': 'Beta Wealth',
                'organization_slug': 'beta-wealth',
                'organization_code': 'BETA',
                'role_name': 'USER',
                'is_default': true,
              },
            ],
          },
        ),
      );

      expect(
        controller.selectedOrganization,
        const OrganizationSummary(
          id: 20,
          name: 'Beta Wealth',
          slug: 'beta-wealth',
          code: 'BETA',
        ),
      );
    },
  );
}
