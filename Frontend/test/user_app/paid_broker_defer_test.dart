import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/account/screens/account_workspace.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/dashboard_header.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';

import 'package:wise_investor/apps/user/recommendations/screens/strategy_preferences.dart';
import 'package:wise_investor/apps/user/shared/broker_onboarding_gate.dart';
import 'package:wise_investor/apps/user/shared/signup_plan_gate.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';

import '../support/fake_auth_service.dart';

const _config = AppConfig(
  environment: AppEnvironment.development,
  flavor: AppFlavor.user,
  apiBaseUrl: 'http://127.0.0.1:19999/api/v1',
);
Map<String, dynamic> _pending(bool brokerRequired) => {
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
  'broker_required': brokerRequired,
};

class _FixtureConnectionRepository extends MockBrokerRepository {
  List<ConnectedBrokerAccount> _fixtureAccounts = [];
  @override
  List<ConnectedBrokerAccount> get accounts => _fixtureAccounts;
  @override
  List<ConnectedBrokerAccount> get usableAccounts => _fixtureAccounts;
  void setVerifiedLookingAccount(String? id) {
    _fixtureAccounts = id == null
        ? []
        : [
            ConnectedBrokerAccount(
              id: id,
              brokerCode: 'FIXTURE',
              brokerName: 'Synthetic broker',
              brokerClientId: 'fixture-client',
              accountAlias: 'Synthetic',
              status: BrokerAccountStatus.connected,
              lastAuthenticatedAt: DateTime.utc(2026, 1, 1),
              lastSyncAt: DateTime.utc(2026, 1, 1),
              organizationId: 7,
              supportsOrders: false,
            ),
          ];
    notifyListeners();
  }
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  testWidgets(
    'paid deferral restores dashboard only for same account and tenant',
    (tester) async {
      var reads = 0, serial = 0;
      Future<FakeAuthService> mount(int account, int organization) async {
        final slug = 'fixture-$organization';
        final org = OrganizationSummary(
          id: organization,
          name: 'Fixture $organization',
          slug: slug,
        );
        final scope = OrganizationContextController(
          initialOrganizations: [org],
          initialSelectedOrganization: org,
        );
        final auth = FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession().copyWith(
            needsOnboarding: true,
            user: {
              'id': account,
              'email': 'same-fixture@example.test',
              'organizations': [
                {
                  'organization_id': organization,
                  'organization_slug': slug,
                  'organization_name': org.name,
                  'is_default': true,
                  'is_active': true,
                  'signup_plan_tier': 'GOLD',
                  'signup_plan_required': false,
                  'strategy_onboarding_required': true,
                  'strategy_broker_required': true,
                },
              ],
            },
          ),
        );
        final broker = MockBrokerRepository();
        final api = ApiClient(
          config: _config,
          authService: auth,
          client: MockClient((request) async {
            if (request.url.path.endsWith(
              '/recommendations/strategy-preferences/',
            )) {
              reads++;
              expect(request.method, 'GET');
            }
            return http.Response(
              jsonEncode({'success': true, 'data': _pending(true)}),
              200,
            );
          }),
        );
        addTearDown(auth.dispose);
        addTearDown(scope.dispose);
        addTearDown(broker.dispose);
        await tester.pumpWidget(
          MaterialApp(
            key: ValueKey(++serial),
            home: BrokerOnboardingGate(
              authService: auth,
              environmentLabel: 'TEST',
              apiClient: api,
              brokerRepository: broker,
              organizationContext: scope,
              builder: (_) => StrategyOnboardingGate(
                authService: auth,
                apiClient: api,
                organizationContext: scope,
                builder: (_) => const Scaffold(body: Text('Fixture dashboard')),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        return auth;
      }

      final first = await mount(100, 7);
      expect(find.text('Fixture dashboard'), findsNothing);
      final skip = find.text("I'll do this later");
      expect(skip, findsOneWidget);
      await tester.ensureVisible(skip);
      await tester.tap(skip);
      await tester.pumpAndSettle();
      expect(find.text('Fixture dashboard'), findsOneWidget);
      expect(reads, 0);
      final membership =
          (first.session.user!['organizations'] as List).single as Map;
      expect(membership['strategy_broker_required'], true);
      expect(membership['strategy_onboarding_required'], true);
      expect(membership['signup_plan_tier'], 'GOLD');
      await mount(100, 7);
      expect(find.text('Fixture dashboard'), findsOneWidget);
      expect(reads, 0);
      await mount(101, 7);
      expect(find.text('Fixture dashboard'), findsNothing);
      expect(skip, findsOneWidget);
      await mount(100, 8);
      expect(find.text('Fixture dashboard'), findsNothing);
      expect(skip, findsOneWidget);
      expect(reads, 0);
    },
  );
  testWidgets(
    'account strategy card waits for server broker verification and resumes',
    (tester) async {
      var required = true;
      var reads = 0, posts = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: StrategyPreferencesPicker(
              immersive: false,
              load: () async {
                reads++;
                return _pending(required);
              },
              save: (_) async {
                posts++;
                return {};
              },
              onSaved: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Strategy setup pending'), findsOneWidget);
      expect(find.text('Start onboarding'), findsNothing);
      expect(reads, 1);
      expect(posts, 0);
      required = false;
      await tester.tap(find.text('Check broker status'));
      await tester.pumpAndSettle();
      expect(find.text('Start onboarding'), findsOneWidget);
      expect(reads, 2);
      expect(posts, 0);
      await tester.tap(find.text('Start onboarding'));
      await tester.pumpAndSettle();
      expect(find.text('Risk experience?'), findsOneWidget);
      expect(reads, 3);
      expect(posts, 0);
    },
  );
  testWidgets(
    'immersive UI refuses questionnaire while server says broker required',
    (tester) async {
      var posts = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: StrategyPreferencesPicker(
              load: () async => _pending(true),
              save: (_) async {
                posts++;
                return {};
              },
              onSaved: () {},
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Strategy setup pending'), findsOneWidget);
      expect(find.text('Risk experience?'), findsNothing);
      expect(posts, 0);
    },
  );

  testWidgets(
    'deferred first-time paid setup automatically resumes only after fresh server eligibility and completes',
    (tester) async {
      var brokerRequired = true;
      var completed = false;
      var serial = 0;
      final actions = <String>[];
      late _FixtureConnectionRepository broker;
      late FakeAuthService auth;
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));

      Future<void> mount() async {
        const org = OrganizationSummary(
          id: 7,
          name: 'Fixture',
          slug: 'fixture',
        );
        final scope = OrganizationContextController(
          initialOrganizations: [org],
          initialSelectedOrganization: org,
        );
        auth = FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession().copyWith(
            needsOnboarding: true,
            user: {
              'id': 120,
              'email': 'fixture@example.test',
              'organizations': [
                {
                  'organization_id': 7,
                  'organization_slug': 'fixture',
                  'organization_name': 'Fixture',
                  'is_default': true,
                  'is_active': true,
                  'signup_plan_tier': 'GOLD',
                  'signup_plan_required': false,
                  'strategy_onboarding_required': true,
                  'strategy_broker_required': true,
                },
              ],
            },
          ),
        );
        broker = _FixtureConnectionRepository();
        final currentAuth = auth;
        final currentBroker = broker;
        addTearDown(scope.dispose);
        addTearDown(currentAuth.dispose);
        addTearDown(currentBroker.dispose);
        final api = ApiClient(
          config: _config,
          authService: currentAuth,
          client: MockClient((request) async {
            Object data = [];
            if (request.url.path.endsWith(
              '/recommendations/strategy-preferences/',
            )) {
              expect(request.headers['X-Organization-ID'], '7');
              final state = _pending(brokerRequired)..['completed'] = completed;
              if (request.method == 'POST') {
                expect(brokerRequired, false);
                final body = jsonDecode(request.body) as Map;
                actions.add(body['action'] as String);
                if (body['action'] == 'preview') {
                  state['match'] = {
                    'code': null,
                    'name': 'No available match',
                    'reasons': ['Risk screen'],
                    'matches': [],
                  };
                } else {
                  expect(body['selected_codes'], isEmpty);
                  completed = true;
                  state['completed'] = true;
                }
              }
              data = state;
            }
            return http.Response(
              jsonEncode({'success': true, 'data': data}),
              200,
            );
          }),
        );
        await tester.pumpWidget(
          MaterialApp(
            key: ValueKey(++serial),
            home: BrokerOnboardingGate(
              authService: currentAuth,
              environmentLabel: 'TEST',
              apiClient: api,
              brokerRepository: currentBroker,
              organizationContext: scope,
              builder: (_) => StrategyOnboardingGate(
                authService: currentAuth,
                apiClient: api,
                organizationContext: scope,
                builder: (_) => Scaffold(
                  body: SingleChildScrollView(
                    child: AccountWorkspace(
                      profile: const UserDisplayProfile(
                        displayName: 'Fixture',
                        email: 'fixture@example.test',
                      ),
                      environmentLabel: 'TEST',
                      brokerRepository: currentBroker,
                      authService: currentAuth,
                      apiClient: api,
                      organizationContext: scope,
                      selectedSignupTier: 'GOLD',
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
      }

      Map getMembership() =>
          (auth.session.user!['organizations'] as List).single as Map;
      await mount();
      await tester.ensureVisible(find.text("I'll do this later"));
      await tester.tap(find.text("I'll do this later"));
      await tester.pumpAndSettle();
      expect(find.text('Account & Settings'), findsOneWidget);
      expect(find.text('Strategy setup pending'), findsOneWidget);
      expect(getMembership()['strategy_broker_required'], true);
      expect(actions, isEmpty);

      // A local connected-looking account alone must not open the questionnaire.
      broker.setVerifiedLookingAccount('fixture-unverified');
      await tester.pumpAndSettle();
      expect(find.text('Strategy setup pending'), findsOneWidget);
      expect(find.text('Risk experience?'), findsNothing);
      expect(getMembership()['strategy_broker_required'], true);
      expect(actions, isEmpty);

      // Change the fixture server eligibility and notify the connected-account
      // repository, as a successful verification refresh would.
      brokerRequired = false;
      broker.setVerifiedLookingAccount('fixture-verified');
      await tester.pumpAndSettle();
      expect(find.text('Risk experience?'), findsOneWidget);
      expect(getMembership()['strategy_broker_required'], false);
      expect(getMembership()['strategy_onboarding_required'], true);
      await tester.ensureVisible(find.text('Avoid losses'));
      await tester.tap(find.text('Avoid losses'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Find my match'));
      await tester.tap(find.text('Find my match'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Continue without a strategy'));
      await tester.tap(find.text('Continue without a strategy'));
      await tester.pumpAndSettle();
      expect(actions, ['preview', 'confirm']);
      expect(getMembership()['strategy_onboarding_required'], false);
      expect(getMembership()['strategy_onboarding_completed'], true);
      expect(find.text('Account & Settings'), findsOneWidget);

      // Recreate the account session with intentionally stale pending flags;
      // persisted deferral plus the completed server state reconcile the flags.
      await mount();
      expect(find.text('Account & Settings'), findsOneWidget);
      expect(find.text('Risk experience?'), findsNothing);
      expect(getMembership()['strategy_onboarding_required'], false);
      expect(getMembership()['strategy_onboarding_completed'], true);
      expect(actions, ['preview', 'confirm']);
    },
  );
}
