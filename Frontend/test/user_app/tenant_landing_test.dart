import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../support/auth_ui_test_helpers.dart';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/navigation/user_router.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/shared/authentication/organization_selector_field.dart';

import '../support/fake_auth_service.dart';

void main() {
  setUp(
    () => SharedPreferences.setMockInitialValues({
      'selected_organization_slug': 'beta',
    }),
  );
  testWidgets(
    'customer reviews opens the published tenant page without login',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final auth = FakeAuthService();
      final config = AppConfig.fromEnvironment(flavor: AppFlavor.user);
      var reviewRequests = 0;
      final client = ApiClient(
        config: config,
        authService: auth,
        client: MockClient((request) async {
          if (request.url.path.endsWith(
            '/information/pages/customer-reviews/',
          )) {
            expect(request.url.queryParameters['organization_slug'], 'alpha');
            expect(request.headers['Authorization'], isNull);
            reviewRequests++;
            return http.Response(
              jsonEncode({
                'success': true,
                'data': {
                  'slug': 'customer-reviews',
                  'title': 'Customer Reviews',
                  'summary': 'Published feedback',
                  'version': 1,
                  'content_blocks': [
                    {
                      'type': 'paragraph',
                      'text': 'Alpha customer review fixture',
                    },
                  ],
                },
              }),
              200,
            );
          }
          expect(request.url.queryParameters['slug'], 'alpha');
          return http.Response(
            jsonEncode({
              'success': true,
              'data': [
                {'id': 1, 'name': 'Alpha Research', 'slug': 'alpha'},
              ],
            }),
            200,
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
          initialRoute: '/p/alpha/landing',
          onGenerateInitialRoutes: (name) => [
            router.onGenerateRoute(RouteSettings(name: name)),
          ],
        ),
      );
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Customer reviews'));
      await tester.tap(find.text('Customer reviews'));
      await tester.pumpAndSettle();
      expect(find.text('Alpha customer review fixture'), findsOneWidget);
      expect(reviewRequests, 1);
      expect(auth.isAuthenticated, false);
    },
  );
  for (final route in [
    '/',
    '/p/alpha/landing',
    '/p/alpha/login',
    '/p/alpha/register',
    '/p/missing/landing',
  ]) {
    testWidgets('public entry $route is correctly scoped', (tester) async {
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      final auth = FakeAuthService();
      final config = AppConfig.fromEnvironment(flavor: AppFlavor.user);
      final client = ApiClient(
        config: config,
        authService: auth,
        client: MockClient((request) async {
          final slug = request.url.queryParameters['slug'];
          final data = slug == 'alpha'
              ? [
                  {
                    'id': 1,
                    'name': 'Alpha Research',
                    'slug': 'alpha',
                    'description': 'Alpha public description',
                  },
                ]
              : [];
          return http.Response(
            jsonEncode({'success': true, 'data': data}),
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
            router.onGenerateRoute(RouteSettings(name: name)),
          ],
        ),
      );
      await tester.pumpAndSettle();
      if (route == '/') {
        expect(find.text('Make an enquiry'), findsOneWidget);
        expect(find.text('Portfolio preview'), findsNothing);
      } else if (route.contains('missing')) {
        expect(find.text('Organization unavailable'), findsOneWidget);
      } else {
        expect(find.textContaining('Alpha Research'), findsWidgets);
        expect(find.byType(OrganizationSelectorField), findsNothing);
        expect(find.byType(OrganizationContextBadge), findsNothing);
        if (route.endsWith('/landing')) {
          expect(find.text('Alpha public description'), findsWidgets);
          expect(find.textContaining('WiseInvestor'), findsNothing);
          await tester.tap(find.text('Sign in').first);
          await tester.pumpAndSettle();
          expect(find.text('Sign in to your account'), findsOneWidget);
          expect(find.byType(OrganizationSelectorField), findsNothing);
          expect(find.byType(OrganizationContextBadge), findsNothing);
          await enterField(tester, 0, 'sample@example.com');
          await enterField(tester, 1, 'Passw0rd!23');
          await tapAuth(tester, find.text('Sign in').last);
          await tester.pumpAndSettle();
          expect(auth.call('login')?.values['organizationSlug'], 'alpha');
          expect(find.text('Verify your sign-in'), findsOneWidget);
        }
      }
    });
  }
}
