import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/navigation/user_router.dart';
import 'package:wise_investor/apps/user/screens/broker_onboarding_screen.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

const _config = AppConfig(
  environment: AppEnvironment.development,
  flavor: AppFlavor.user,
  apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
);

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  testWidgets(
    'pending sign-in resumes plan selection before broker onboarding',
    (tester) async {
      final profile = FakeAuthService.authenticatedSession().copyWith(
        needsOnboarding: true,
        user: {
          'id': 100,
          'organizations': [
            {
              'organization_id': 7,
              'organization_name': 'Ainextech',
              'organization_slug': 'ainextech',
              'organization_code': 'AIN',
              'is_default': true,
              'signup_plan_required': true,
              'signup_plan_tier': null,
            },
          ],
        },
      );
      final auth = FakeAuthService(initialSession: profile);
      final calls = <Map<String, dynamic>>[];
      var shouldFail = true;
      var brokerConnected = false;
      final api = ApiClient(
        config: _config,
        authService: auth,
        client: MockClient((request) async {
          if (request.url.path.endsWith('/organizations/')) {
            expect(request.url.queryParameters['slug'], 'ainextech');
            return http.Response(
              jsonEncode({
                'success': true,
                'data': [
                  {
                    'id': 7,
                    'name': 'Ainextech',
                    'slug': 'ainextech',
                    'code': 'AIN',
                  },
                ],
              }),
              200,
            );
          }
          if (request.url.path.endsWith('/subscriptions/signup-plan/')) {
            expect(request.method, 'POST');
            expect(request.headers['Authorization'], startsWith('Bearer '));
            calls.add(jsonDecode(request.body) as Map<String, dynamic>);
            if (shouldFail) {
              return http.Response(
                jsonEncode({
                  'success': false,
                  'error': {
                    'code': 'TEST_FAILURE',
                    'message': 'Could not save plan.',
                  },
                }),
                400,
              );
            }
            return http.Response(
              jsonEncode({
                'success': true,
                'data': {
                  'tier': 'GOLD',
                  'strategy_onboarding_required': true,
                  'strategy_broker_required': true,
                },
              }),
              200,
            );
          }
          if (request.url.path.endsWith(
            '/recommendations/strategy-preferences/',
          )) {
            expect(request.headers['X-Organization-ID'], '7');
            final data = <String, dynamic>{
              'questions': [
                {
                  'id': 'risk',
                  'title': 'Risk experience?',
                  'options': [
                    {'id': 'avoid', 'label': 'Avoid losses'},
                  ],
                },
              ],
              'questionnaire_version': 1,
              'completed': false,
              'broker_required': !brokerConnected,
            };
            if (request.method == 'POST') {
              final body = jsonDecode(request.body);
              if (body['action'] == 'preview') {
                data['match'] = {
                  'code': null,
                  'name': 'No available match',
                  'reasons': ['Risk screen'],
                };
              } else {
                expect(body['match_code'], isNull);
                data['completed'] = true;
              }
            }
            return http.Response(
              jsonEncode({'success': true, 'data': data}),
              200,
            );
          }
          return http.Response(jsonEncode({'success': true, 'data': []}), 200);
        }),
      );
      final router = UserRouter(
        config: _config,
        authService: auth,
        apiClient: api,
      );
      await tester.pumpWidget(
        MaterialApp(
          onGenerateRoute: router.onGenerateRoute,
          initialRoute: '/p/ainextech/login',
          onGenerateInitialRoutes: (name) => [
            router.onGenerateRoute(RouteSettings(name: name)),
          ],
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Choose your subscription'), findsOneWidget);
      expect(
        find.textContaining('No payment will be collected'),
        findsOneWidget,
      );
      expect(find.byType(BrokerOnboardingScreen), findsNothing);
      expect(find.byType(UserHomeScreen), findsNothing);

      expect(find.text('Choose Free'), findsOneWidget);
      expect(find.text('No static IP included'), findsOneWidget);
      final gold = find.text('Choose Gold');
      await tester.ensureVisible(gold);
      await tester.tap(gold);
      await tester.pumpAndSettle();
      expect(calls.single, {'tier': 'GOLD', 'organization_slug': 'ainextech'});
      expect(find.text('Could not save plan.'), findsOneWidget);
      expect(find.byType(BrokerOnboardingScreen), findsNothing);
      expect(find.byType(UserHomeScreen), findsNothing);

      shouldFail = false;
      await tester.ensureVisible(gold);
      await tester.tap(gold);
      await tester.pumpAndSettle();
      expect(calls, hasLength(2));
      expect(find.text('Choose your subscription'), findsNothing);
      expect(find.byType(BrokerOnboardingScreen), findsOneWidget);
      expect(find.text('Find your strategy'), findsNothing);
      expect(find.text("I'll do this later"), findsNothing);
      final verify = find.text('Check connection and continue');
      await tester.ensureVisible(verify);
      await tester.tap(verify);
      await tester.pumpAndSettle();
      expect(
        find.text(
          'Connect and authorize a supported broker before continuing.',
        ),
        findsOneWidget,
      );
      brokerConnected = true;
      await tester.ensureVisible(verify);
      await tester.tap(verify);
      await tester.pumpAndSettle();
      expect(find.text('Find your strategy'), findsOneWidget);
      expect(find.byType(BrokerOnboardingScreen), findsNothing);
      await tester.ensureVisible(find.text('Avoid losses'));
      await tester.tap(find.text('Avoid losses'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Find my match'));
      await tester.tap(find.text('Find my match'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Continue without a strategy'));
      await tester.tap(find.text('Continue without a strategy'));
      await tester.pumpAndSettle();
      expect(find.byType(BrokerOnboardingScreen), findsNothing);
      expect(find.byType(UserHomeScreen), findsOneWidget);
      final memberships = auth.session.user!['organizations'] as List;
      expect(memberships.single['signup_plan_tier'], 'GOLD');
      expect(memberships.single['signup_plan_required'], false);
      expect(memberships.single['strategy_onboarding_required'], false);
    },
  );
}
