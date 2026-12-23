import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/navigation/user_router.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

void main() {
  testWidgets('an existing tenant session cannot open another tenant login', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({
      'selected_organization_slug': 'alpha',
    });
    final session = FakeAuthService.authenticatedSession();
    final auth = FakeAuthService(
      initialSession: session.copyWith(
        user: {
          ...session.user!,
          'organizations': [
            {
              'organization_id': 1,
              'organization_slug': 'alpha',
              'organization_name': 'Alpha Research',
              'is_active': true,
              'is_default': true,
            },
          ],
        },
      ),
    );
    final config = AppConfig.fromEnvironment(flavor: AppFlavor.user);
    final requests = <String>[];
    final client = ApiClient(
      config: config,
      authService: auth,
      client: MockClient((request) async {
        requests.add(request.url.path);
        return http.Response(
          jsonEncode({
            'success': true,
            'data': [
              {'id': 2, 'slug': 'beta', 'name': 'Beta Research'},
            ],
          }),
          200,
          headers: {'content-type': 'application/json'},
        );
      }),
    );
    final router = UserRouter(
      config: config,
      authService: auth,
      apiClient: client,
    );
    await tester.pumpWidget(
      MaterialApp(
        onGenerateRoute: router.onGenerateRoute,
        initialRoute: '/p/beta/login',
        onGenerateInitialRoutes: (name) => [
          router.onGenerateRoute(RouteSettings(name: name)),
        ],
      ),
    );
    await tester.pumpAndSettle();
    expect(
      find.text('Sign out before accessing Beta Research.'),
      findsOneWidget,
    );
    expect(router.organizationContext.selectedSlug, 'alpha');
    expect(auth.isAuthenticated, isTrue);
    expect(auth.didCall('login'), isFalse);
    expect(requests, everyElement('/api/v1/organizations/'));
  });
}
