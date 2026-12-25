import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/suggestion_decision_repository.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';

import '../support/fake_auth_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => SharedPreferences.setMockInitialValues({}));

  const orgA = OrganizationSummary(id: 1, name: 'Tenant A', slug: 'tenant-a');
  const orgB = OrganizationSummary(id: 2, name: 'Tenant B', slug: 'tenant-b');
  AuthSession session(int id, OrganizationSummary org) => AuthSession(
    status: AuthStatus.authenticated,
    accessToken: 'mock-access-$id',
    refreshToken: 'mock-refresh-$id',
    role: 'USER',
    roles: const ['USER'],
    user: {
      'id': id,
      'email': 'same@example.com',
      'organizations': [
        {
          'organization_id': org.id,
          'organization_slug': org.slug,
          'is_default': true,
        },
      ],
    },
  );

  testWidgets(
    'same-email tenant sign-in cannot read another investor decision history',
    (tester) async {
      final rec = const MockRecommendationRepository()
          .getInitialRecommendations()
          .first;
      final repoA = LocalSuggestionDecisionRepository();
      final repoB = LocalSuggestionDecisionRepository();
      final authA = FakeAuthService(initialSession: session(1, orgA));
      final authB = FakeAuthService(initialSession: session(2, orgB));
      final contextA = OrganizationContextController(
        initialSelectedOrganization: orgA,
      );
      final contextB = OrganizationContextController(
        initialSelectedOrganization: orgB,
      );
      addTearDown(repoA.dispose);
      addTearDown(repoB.dispose);
      addTearDown(authA.dispose);
      addTearDown(authB.dispose);
      addTearDown(contextA.dispose);
      addTearDown(contextB.dispose);
      Future<void> open(
        FakeAuthService auth,
        OrganizationContextController organization,
        LocalSuggestionDecisionRepository decisions,
      ) async {
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'TEST',
              authService: auth,
              organizationContext: organization,
              repository: const MockUserDashboardRepository(),
              decisionRepository: decisions,
            ),
          ),
        );
        await tester.pumpAndSettle();
      }

      await open(authA, contextA, repoA);
      await repoA.declineSuggestion(rec);
      await tester.pumpAndSettle();
      expect(repoA.decisionFor(rec.id), isNotNull);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpAndSettle();
      await open(authB, contextB, repoB);
      expect(repoB.allDecisions, isEmpty);
      await repoB.acceptSuggestion(rec, brokerAccountId: 'mock-broker-b');
      expect(
        repoB.decisionFor(rec.id)?.selectedBrokerAccountId,
        'mock-broker-b',
      );
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpAndSettle();
      await open(authA, contextA, repoA);
      expect(repoA.decisionFor(rec.id)?.decision.label, 'Declined');
      expect(repoA.decisionFor(rec.id)?.selectedBrokerAccountId, isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  test(
    'in-flight saves remain in their original scope and no data is lost',
    () async {
      final repo = LocalSuggestionDecisionRepository();
      addTearDown(repo.dispose);
      final recs = const MockRecommendationRepository()
          .getInitialRecommendations();
      await repo.loadForUser('v2:1:7');
      final savingA = repo.acceptSuggestion(recs[0], brokerAccountId: 'mock-a');
      final loadingB = repo.loadForUser('v2:2:7');
      await Future.wait([savingA, loadingB]);
      expect(repo.allDecisions, isEmpty);
      await repo.declineSuggestion(recs[0]);
      final loadingA = repo.loadForUser('v2:1:7');
      final secondDecision = repo.declineSuggestion(recs[1]);
      await Future.wait([loadingA, secondDecision]);
      expect(repo.decisionFor(recs[0].id)?.selectedBrokerAccountId, 'mock-a');
      expect(repo.decisionFor(recs[1].id)?.decision.label, 'Declined');
      await repo.loadForUser('v2:2:7');
      expect(repo.allDecisions, hasLength(1));
      expect(repo.decisionFor(recs[0].id)?.decision.label, 'Declined');
      expect(repo.decisionFor(recs[1].id), isNull);
      await repo.loadForUser('v2:1:7');
      expect(repo.allDecisions, hasLength(2));
      await repo.loadForUser('');
      expect(repo.allDecisions, isEmpty);
      await repo.declineSuggestion(recs[0]);
      await repo.loadForUser('');
      expect(repo.allDecisions, isEmpty);
    },
  );

  test(
    'rapid scope replacement drops a mutation queued under the old tenant',
    () async {
      final repo = LocalSuggestionDecisionRepository();
      addTearDown(repo.dispose);
      final rec = const MockRecommendationRepository()
          .getInitialRecommendations()
          .first;
      final openingA = repo.loadForUser('v2:1:7');
      final queued = repo.acceptSuggestion(rec, brokerAccountId: 'mock-a');
      final openingB = repo.loadForUser('v2:2:7');
      await Future.wait([openingA, queued, openingB]);
      expect(repo.allDecisions, isEmpty);
      await repo.loadForUser('v2:1:7');
      expect(repo.allDecisions, isEmpty);
    },
  );

  testWidgets(
    'selected stale tenant cannot restore decisions without an active membership claim',
    (tester) async {
      final rec = const MockRecommendationRepository()
          .getInitialRecommendations()
          .first;
      final repo = LocalSuggestionDecisionRepository();
      final auth = FakeAuthService(initialSession: session(1, orgA));
      final context = OrganizationContextController(
        initialSelectedOrganization: orgA,
      );
      addTearDown(repo.dispose);
      addTearDown(auth.dispose);
      addTearDown(context.dispose);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'TEST',
            authService: auth,
            organizationContext: context,
            repository: const MockUserDashboardRepository(),
            decisionRepository: repo,
          ),
        ),
      );
      await tester.pumpAndSettle();
      await repo.declineSuggestion(rec);
      expect(repo.allDecisions, hasLength(1));
      final revokedClaims = <Map<String, dynamic>>[
        {'id': 1, 'email': 'same@example.com', 'organizations': []},
        {'id': 1, 'email': 'same@example.com'},
        {
          'id': 1,
          'email': 'same@example.com',
          'organizations': [
            {
              'organization_id': 1,
              'organization_slug': 'tenant-a',
              'is_active': false,
            },
          ],
        },
      ];
      for (final user in revokedClaims) {
        auth.updateSession(session(1, orgA).copyWith(user: user));
        await tester.pumpAndSettle();
        expect(context.selectedOrganization, orgA);
        expect(repo.allDecisions, isEmpty);
        auth.updateSession(session(1, orgA));
        await tester.pumpAndSettle();
        expect(repo.allDecisions, hasLength(1));
      }
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  test(
    'generated decision operations match independently scoped history',
    () async {
      final repo = LocalSuggestionDecisionRepository();
      addTearDown(repo.dispose);
      final recs = const MockRecommendationRepository()
          .getInitialRecommendations();
      final expected = <String, Map<int, (String, String?)>>{};
      // Fixed arithmetic sequence over 3 tenants, 3 accounts and 3 mutations.
      // Revisit every scope and score the entire cached state after each operation.
      for (var i = 0; i < 81; i++) {
        final tenant = (i ~/ 3) % 3 + 1;
        final user = i % 3 + 1;
        final key = 'v2:$tenant:$user';
        final rec = recs[(i ~/ 9) % 3 % recs.length];
        final action = (i ~/ 27) % 3;
        final history = expected.putIfAbsent(key, () => {});
        await repo.loadForUser(key);
        expect(
          {
            for (final item in repo.allDecisions)
              item.recommendationId: (
                item.decision.label,
                item.selectedBrokerAccountId,
              ),
          },
          history,
          reason: 'before step $i',
        );
        if (action == 0) {
          await repo.acceptSuggestion(
            rec,
            brokerAccountId: 'mock-$tenant-$user',
          );
          history[rec.id] = ('Accepted', 'mock-$tenant-$user');
        } else if (action == 1) {
          await repo.declineSuggestion(rec);
          history[rec.id] = ('Declined', null);
        } else {
          await repo.setSelectedBrokerAccount(rec.id, 'changed-$tenant-$user');
          final prior = history[rec.id];
          if (prior != null)
            history[rec.id] = (prior.$1, 'changed-$tenant-$user');
        }
        expect(
          {
            for (final item in repo.allDecisions)
              item.recommendationId: (
                item.decision.label,
                item.selectedBrokerAccountId,
              ),
          },
          history,
          reason: 'after step $i',
        );
      }
      for (final entry in expected.entries) {
        await repo.loadForUser(entry.key);
        expect({
          for (final item in repo.allDecisions)
            item.recommendationId: (
              item.decision.label,
              item.selectedBrokerAccountId,
            ),
        }, entry.value);
        await repo.loadForUser('');
        expect(repo.allDecisions, isEmpty);
      }
    },
  );

  testWidgets(
    'generated selected-tenant claim matrix exposes only an unambiguous authorized decision scope',
    (tester) async {
      final rec = const MockRecommendationRepository()
          .getInitialRecommendations()
          .first;
      final repo = LocalSuggestionDecisionRepository();
      final auth = FakeAuthService(initialSession: session(1, orgA));
      final context = OrganizationContextController(
        initialOrganizations: [orgA, orgB],
        initialSelectedOrganization: orgA,
      );
      addTearDown(repo.dispose);
      addTearDown(auth.dispose);
      addTearDown(context.dispose);
      for (final tenant in [orgA, orgB]) {
        for (final user in [1, 2]) {
          await repo.loadForUser('v2:${tenant.id}:$user');
          await repo.acceptSuggestion(
            rec,
            brokerAccountId: 'mock-${tenant.id}-$user',
          );
        }
      }
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'TEST',
            authService: auth,
            organizationContext: context,
            repository: const MockUserDashboardRepository(),
            decisionRepository: repo,
          ),
        ),
      );
      await tester.pumpAndSettle();
      Map<String, dynamic> membership(
        OrganizationSummary org, {
        bool defaultOrg = false,
        bool active = true,
      }) => {
        'organization_id': org.id,
        'organization_slug': org.slug,
        'is_default': defaultOrg,
        'is_active': active,
      };
      final a = membership(orgA);
      final b = membership(orgB);
      final aDefault = membership(orgA, defaultOrg: true);
      final bDefault = membership(orgB, defaultOrg: true);
      final inactiveA = membership(orgA, active: false);
      // Each expected marker is specified as an independent scope oracle; no
      // production scope helper is used to calculate the result.
      final cases =
          <(int?, OrganizationSummary?, List<Map<String, dynamic>>, String?)>[
            (1, orgA, [a], 'mock-1-1'),
            (2, orgA, [a], 'mock-1-2'),
            (1, orgB, [a], null),
            (1, orgA, [inactiveA], null),
            (1, null, [a], 'mock-1-1'),
            (1, null, [aDefault, b], 'mock-1-1'),
            (1, null, [a, b], null),
            (1, null, [aDefault, bDefault], null),
            (1, orgB, [aDefault, bDefault], 'mock-2-1'),
            (1, null, [inactiveA, b], 'mock-2-1'),
            (2, orgB, [a, b], 'mock-2-2'),
            (null, orgA, [a], null),
            (1, orgA, [], null),
          ];
      for (var index = 0; index < cases.length; index++) {
        final (id, selected, claims, marker) = cases[index];
        auth.updateSession(
          session(id ?? 1, orgA).copyWith(
            user: {
              if (id != null) 'id': id,
              'email': 'same@example.com',
              'organizations': claims,
            },
          ),
        );
        await context.selectOrganization(selected);
        await tester.pumpAndSettle();
        final actual = repo.allDecisions
            .map((d) => d.selectedBrokerAccountId)
            .toList();
        expect(
          actual,
          marker == null ? isEmpty : [marker],
          reason: 'scope case $index',
        );
      }
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );
}
