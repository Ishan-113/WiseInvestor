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
  for (final route in [
    '/p/ainextech/register',
    '/p/ainextech/register/verify',
  ]) {
    testWidgets(
      'signed-in tenant can open $route without discarding the old session',
      (tester) async {
        SharedPreferences.setMockInitialValues({});
        await tester.binding.setSurfaceSize(const Size(1280, 900));
        addTearDown(() => tester.binding.setSurfaceSize(null));
        final previous = FakeAuthService.authenticatedSession(
          email: 'previous@example.test',
        );
        final auth = FakeAuthService(
          initialSession: previous.copyWith(
            user: {
              ...previous.user!,
              'organizations': [
                {
                  'organization_id': 1,
                  'organization_slug': 'ainextech',
                  'organization_name': 'AiNextech',
                  'is_active': true,
                  'is_default': true,
                },
              ],
            },
          ),
        );
        addTearDown(auth.dispose);
        final config = AppConfig.fromEnvironment(flavor: AppFlavor.user);
        final client = ApiClient(
          config: config,
          authService: auth,
          client: MockClient((request) async {
            return http.Response(
              jsonEncode({
                'success': true,
                'data': [
                  {'id': 1, 'slug': 'ainextech', 'name': 'AiNextech'},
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
            initialRoute: route,
            onGenerateInitialRoutes: (name) => [
              router.onGenerateRoute(
                RouteSettings(name: name, arguments: 'new@example.test'),
              ),
            ],
          ),
        );
        await tester.pumpAndSettle();
        expect(
          find.text(
            route.endsWith('/verify')
                ? 'Confirm your email'
                : 'Register for AiNextech',
          ),
          findsOneWidget,
        );
        expect(auth.isAuthenticated, isTrue);
        expect(auth.session.user!['email'], 'previous@example.test');
        expect(auth.didCall('logout'), isFalse);
      },
    );
  }
}
