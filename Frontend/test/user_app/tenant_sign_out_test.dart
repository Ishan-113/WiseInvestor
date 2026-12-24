import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/navigation/user_router.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/organizations/organization_api_service.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';

import '../support/fake_auth_service.dart';

void main() {
  for (final source in ['menu', 'security', 'signup']) {
    testWidgets('tenant sign-out from $source returns to its public landing', (
      tester,
    ) async {
      SharedPreferences.setMockInitialValues({});
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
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
                'signup_plan_required': source == 'signup',
              },
            ],
          },
        ),
      );
      final config = AppConfig.fromEnvironment(flavor: AppFlavor.user);
      final client = ApiClient(
        config: config,
        authService: auth,
        client: MockClient((request) async {
          expect(request.url.queryParameters['slug'], 'alpha');
          expect(request.headers['Authorization'], isNull);
          return http.Response(
            jsonEncode({
              'success': true,
              'data': [
                {'id': 1, 'slug': 'alpha', 'name': 'Alpha Research'},
              ],
            }),
            200,
          );
        }),
      );
      final context = OrganizationContextController(
        apiService: OrganizationApiService(apiClient: client),
      );
      addTearDown(context.dispose);
      final router = UserRouter(
        config: config,
        authService: auth,
        organizationContext: context,
      );
      final key = GlobalKey<NavigatorState>();
      await tester.pumpWidget(
        MaterialApp(
          navigatorKey: key,
          onGenerateRoute: router.onGenerateRoute,
          initialRoute: '/p/alpha/login',
          onGenerateInitialRoutes: (name) => [
            router.onGenerateRoute(RouteSettings(name: name)),
          ],
        ),
      );
      await tester.pumpAndSettle();
      if (source == 'signup') {
        expect(find.text('Choose your subscription'), findsOneWidget);
        await tester.tap(find.text('Sign out'));
      } else {
        await tester.tap(find.byTooltip('Account menu'));
        await tester.pumpAndSettle();
        if (source == 'menu') {
          await tester.tap(find.text('Sign Out'));
        } else {
          await tester.tap(find.text('Account Settings'));
          await tester.pumpAndSettle();
          await tester.ensureVisible(find.text('Sign Out of Account'));
          await tester.tap(find.text('Sign Out of Account'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Cancel'));
          await tester.pumpAndSettle();
          expect(auth.isAuthenticated, isTrue);
          await tester.ensureVisible(find.text('Sign Out of Account'));
          await tester.tap(find.text('Sign Out of Account'));
          await tester.pumpAndSettle();
          await tester.tap(find.text('Confirm Sign Out'));
        }
      }
      await tester.pumpAndSettle();
      expect(auth.didCall('logout'), isTrue);
      expect(auth.isAuthenticated, isFalse);
      expect(find.text('Portfolio preview'), findsOneWidget);
      expect(find.textContaining('Alpha Research'), findsWidgets);
      expect(find.text('Sign in to your account'), findsNothing);
      expect(key.currentState!.canPop(), isFalse);
      await tester.tap(find.text('Sign in').first);
      await tester.pumpAndSettle();
      expect(find.text('Sign in to your account'), findsOneWidget);
      expect(auth.isAuthenticated, isFalse);
    });
  }
}
