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
import 'package:wise_investor/shared/components/components.dart';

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
    'paid checkout can skip to dashboard and resume the questionnaire after broker verification',
    (tester) async {
      final profile = FakeAuthService.authenticatedSession().copyWith(
        needsOnboarding: true,
        user: {
          'id': 100,
          'organizations': [
            {
              'organization_id': 7,
              'organization_name': 'RMB',
              'organization_slug': 'rmb',
              'organization_code': 'RMB',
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
            expect(request.url.queryParameters['slug'], 'rmb');
            return http.Response(
              jsonEncode({
                'success': true,
                'data': [
                  {'id': 7, 'name': 'RMB', 'slug': 'rmb', 'code': 'RMB'},
                ],
              }),
              200,
            );
          }
          if (request.url.path.endsWith(
            '/subscriptions/signup-plan/checkout/',
          )) {
            return http.Response(
              jsonEncode({
                'success': true,
                'data': {'mode': 'DEMO'},
              }),
              200,
            );
          }
          if (request.url.path.endsWith(
            '/subscriptions/signup-plan/demo-payment/',
          )) {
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
                  'demo': true,
                  'status': 'DEMO_COMPLETED',
                },
              }),
              200,
            );
          }
          if (request.url.path.endsWith(
            '/subscriptions/signup-plan/skip-broker/',
          )) {
            expect(request.method, 'POST');
            expect(jsonDecode(request.body), {'organization_slug': 'rmb'});
            return http.Response(
              jsonEncode({
                'success': true,
                'data': {
                  'tier': 'GOLD',
                  'strategy_onboarding_required': true,
                  'strategy_broker_required': true,
                  'broker_onboarding_skipped': true,
                },
              }),
              200,
            );
          }
          if (request.url.path.endsWith('/brokers/accounts/') &&
              brokerConnected) {
            return http.Response(
              jsonEncode({
                'success': true,
                'data': [
                  {
                    'id': '91',
                    'organization_id': 7,
                    'broker_code': 'ZERODHA',
                    'status': 'CONNECTED',
                  },
                ],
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
          initialRoute: '/p/rmb/login',
          onGenerateInitialRoutes: (name) => [
            router.onGenerateRoute(RouteSettings(name: name)),
          ],
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Choose your subscription'), findsOneWidget);
      expect(
        find.textContaining('Local demo mode does not collect money'),
        findsOneWidget,
      );
      expect(find.byType(BrokerOnboardingScreen), findsNothing);
      expect(find.byType(UserHomeScreen), findsNothing);

      expect(find.text('Choose Free'), findsOneWidget);
      expect(find.text('No static IP included'), findsOneWidget);
      expect(find.text('Make payment'), findsNWidgets(3));
      final gold = find.descendant(
        of: find.byKey(const ValueKey('subscription-Gold')),
        matching: find.text('Make payment'),
      );
      await tester.ensureVisible(gold);
      await tester.tap(gold);
      await tester.pumpAndSettle();
      expect(calls, isEmpty);
      expect(find.text('Payment'), findsOneWidget);
      expect(find.text('RMB'), findsWidgets);
      expect(find.text('WiseInvestor'), findsNothing);
      await tester.tap(find.text('Demo payment'));
      await tester.pumpAndSettle();
      expect(find.text('Demo payment gateway'), findsOneWidget);
      expect(calls, isEmpty);
      expect(find.text('UPI'), findsOneWidget);
      expect(find.text('Card'), findsOneWidget);
      expect(find.text('Net banking'), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
      await tester.tap(find.text('UPI'));
      await tester.pumpAndSettle();
      expect(calls, isEmpty);
      await tester.tap(find.text('Continue to payment details'));
      await tester.pumpAndSettle();
      expect(find.text('UPI payment details'), findsOneWidget);
      expect(find.text('UPI ID'), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
      expect(calls, isEmpty);
      await tester.tap(find.text('Use sample details'));
      await tester.pumpAndSettle();
      expect(calls, isEmpty);
      await tester.ensureVisible(find.text('Complete demo payment'));
      await tester.tap(find.text('Complete demo payment'));
      await tester.pumpAndSettle();
      expect(calls.single, {
        'tier': 'GOLD',
        'organization_slug': 'rmb',
        'confirmed': true,
      });
      expect(find.text('Could not save plan.'), findsOneWidget);
      expect(find.byType(BrokerOnboardingScreen), findsNothing);
      expect(find.byType(UserHomeScreen), findsNothing);

      shouldFail = false;
      await tester.tap(find.text('Complete demo payment'));
      await tester.pumpAndSettle();
      expect(calls, hasLength(2));
      expect(find.text('Choose your subscription'), findsNothing);
      expect(find.byType(BrokerOnboardingScreen), findsOneWidget);
      expect(find.text('Find your strategy'), findsNothing);
      expect(find.text("I'll do this later"), findsOneWidget);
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
      final skip = find.descendant(
        of: find.byType(AppEmptyState),
        matching: find.text("I'll do this later"),
      );
      await tester.ensureVisible(skip);
      await tester.tap(skip);
      await tester.pumpAndSettle();
      expect(find.byType(UserHomeScreen), findsOneWidget);
      expect(find.text('Find your strategy'), findsNothing);
      brokerConnected = true;
      await tester.tap(find.byTooltip('Refresh dashboard data'));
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
      expect(find.text('RMB'), findsWidgets);
      final memberships = auth.session.user!['organizations'] as List;
      expect(memberships.single['signup_plan_tier'], 'GOLD');
      expect(memberships.single['signup_plan_required'], false);
      expect(memberships.single['strategy_onboarding_required'], false);
      expect(memberships.single['strategy_broker_required'], false);
    },
  );

  testWidgets(
    'Free signup can reach dashboard without a verified broker or questionnaire',
    (tester) async {
      final profile = FakeAuthService.authenticatedSession().copyWith(
        needsOnboarding: true,
        user: {
          'id': 101,
          'organizations': [
            {
              'organization_id': 7,
              'organization_name': 'RMB',
              'organization_slug': 'rmb',
              'organization_code': 'RMB',
              'is_default': true,
              'signup_plan_required': true,
              'signup_plan_tier': null,
            },
          ],
        },
      );
      final auth = FakeAuthService(initialSession: profile);
      final api = ApiClient(
        config: _config,
        authService: auth,
        client: MockClient((request) async {
          Object data = [];
          if (request.url.path.endsWith('/organizations/')) {
            data = [
              {'id': 7, 'name': 'RMB', 'slug': 'rmb', 'code': 'RMB'},
            ];
          } else if (request.url.path.endsWith('/subscriptions/signup-plan/')) {
            expect(jsonDecode(request.body)['tier'], 'FREE');
            data = {
              'tier': 'FREE',
              'strategy_onboarding_required': false,
              'strategy_broker_required': false,
            };
          } else if (request.url.path.contains('strategy-preferences') ||
              request.url.path.contains('demo-payment')) {
            fail(
              'Free onboarding must not require strategy access or payment.',
            );
          }
          return http.Response(
            jsonEncode({'success': true, 'data': data}),
            200,
          );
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
          initialRoute: '/p/rmb/login',
          onGenerateInitialRoutes: (name) => [
            router.onGenerateRoute(RouteSettings(name: name)),
          ],
        ),
      );
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Choose Free'));
      await tester.tap(find.text('Choose Free'));
      await tester.pumpAndSettle();
      final skip = find.text("I'll do this later");
      if (skip.evaluate().isNotEmpty) {
        await tester.ensureVisible(skip.first);
        await tester.tap(skip.first);
        await tester.pumpAndSettle();
      }
      expect(find.byType(UserHomeScreen), findsOneWidget);
      expect(find.text('Find your strategy'), findsNothing);
      expect(find.text('Check connection and continue'), findsNothing);
      final member = (auth.session.user!['organizations'] as List).single;
      expect(member['signup_plan_tier'], 'FREE');
      expect(member['strategy_onboarding_required'], false);
      expect(member['strategy_broker_required'], false);
    },
  );

  for (final state in ['broker', 'skipped', 'questionnaire', 'completed']) {
    testWidgets(
      'paid session resumes at $state from backend membership flags',
      (tester) async {
        final auth = FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession().copyWith(
            needsOnboarding: false,
            user: {
              'id': 102,
              'organizations': [
                {
                  'organization_id': 7,
                  'organization_name': 'RMB',
                  'organization_slug': 'rmb',
                  'organization_code': 'RMB',
                  'is_default': true,
                  'signup_plan_required': false,
                  'signup_plan_tier': 'PLATINUM',
                  'strategy_onboarding_required': state != 'completed',
                  'strategy_broker_required':
                      state == 'broker' || state == 'skipped',
                  'broker_onboarding_skipped': state == 'skipped',
                  'strategy_onboarding_completed': state == 'completed',
                },
              ],
            },
          ),
        );
        var questionnaireReads = 0;
        var connectedLater = false;
        final api = ApiClient(
          config: _config,
          authService: auth,
          client: MockClient((request) async {
            Object data = [];
            if (request.url.path.endsWith('/organizations/')) {
              data = [
                {'id': 7, 'name': 'RMB', 'slug': 'rmb', 'code': 'RMB'},
              ];
            } else if (request.url.path.endsWith('/brokers/accounts/') &&
                connectedLater) {
              data = [
                {
                  'id': '91',
                  'organization_id': 7,
                  'broker_code': 'ZERODHA',
                  'status': 'CONNECTED',
                  'supports_orders': false,
                },
              ];
            } else if (request.url.path.endsWith(
              '/recommendations/strategy-preferences/',
            )) {
              questionnaireReads++;
              expect(request.headers['X-Organization-ID'], '7');
              data = {
                'questions': [
                  {
                    'id': 'risk',
                    'title': 'Risk experience?',
                    'options': [
                      {'id': 'avoid', 'label': 'Avoid losses'},
                    ],
                  },
                ],
                'questionnaire_version': 3,
                'completed': false,
                'broker_required': false,
              };
            } else if (request.url.path.contains(
              '/subscriptions/signup-plan/',
            )) {
              fail(
                'Already paid membership must not be charged or asked to pay again.',
              );
            }
            return http.Response(
              jsonEncode({'success': true, 'data': data}),
              200,
            );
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
            initialRoute: '/p/rmb/login',
            onGenerateInitialRoutes: (name) => [
              router.onGenerateRoute(RouteSettings(name: name)),
            ],
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Choose your subscription'), findsNothing);
        expect(
          find.byType(BrokerOnboardingScreen),
          state == 'broker' ? findsOneWidget : findsNothing,
        );
        expect(
          find.text('Find your strategy'),
          state == 'questionnaire' ? findsOneWidget : findsNothing,
        );
        expect(
          find.byType(UserHomeScreen),
          state == 'completed' || state == 'skipped'
              ? findsOneWidget
              : findsNothing,
        );
        expect(questionnaireReads, state == 'questionnaire' ? 1 : 0);
        if (state == 'broker')
          expect(find.text("I'll do this later"), findsOneWidget);
        if (state == 'skipped') {
          connectedLater = true;
          final refresh = find.byTooltip('Refresh dashboard data');
          await tester.tap(refresh);
          await tester.pumpAndSettle();
          expect(find.text('Find your strategy'), findsOneWidget);
          expect(find.text('Choose your subscription'), findsNothing);
        }
      },
    );
  }
}
