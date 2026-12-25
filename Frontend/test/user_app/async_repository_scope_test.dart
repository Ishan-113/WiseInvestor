import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart' as http_testing;
import 'package:wise_investor/apps/user/notifications/data/notification_repository.dart';
import 'package:wise_investor/apps/user/notifications/models/notification_models.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

http.Response rows(List<Map<String, dynamic>> data) => http.Response(
  jsonEncode(data),
  200,
  headers: const {'content-type': 'application/json'},
);

Map<String, dynamic> notice(int id) => {
  'id': id,
  'title': 'Tenant $id notification',
  'notification_type': 'RECOMMENDATION',
  'created_at': '2026-12-25T10:00:00Z',
};
Map<String, dynamic> recommendation(int id) => {
  'id': id,
  'title': 'Tenant $id recommendation',
  'recommendation_code': 'REC-$id',
  'underlying_symbol': 'MOCK',
  'status': 'PUBLISHED',
};

AuthSession session(int id) => AuthSession(
  status: AuthStatus.authenticated,
  accessToken: 'mock-access-$id',
  refreshToken: 'mock-refresh-$id',
  role: 'USER',
  roles: const ['USER'],
  user: {'id': id, 'email': 'same@example.com'},
);

ApiClient client(
  FakeAuthService auth,
  Future<http.Response> Function(http.Request) handler,
) => ApiClient(
  config: const AppConfig(
    environment: AppEnvironment.development,
    flavor: AppFlavor.user,
    apiBaseUrl: 'https://example.invalid/api/v1',
  ),
  authService: auth,
  client: http_testing.MockClient(handler),
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('notification refresh completing after dispose is ignored', () async {
    final auth = FakeAuthService(initialSession: session(1));
    final started = Completer<void>();
    final response = Completer<http.Response>();
    final repo = ApiNotificationRepository(
      apiClient: client(auth, (_) {
        started.complete();
        return response.future;
      }),
    );
    addTearDown(auth.dispose);
    final pending = repo.refresh();
    await started.future;
    repo.dispose();
    response.complete(rows([notice(1)]));
    await pending;
    expect(repo.notifications, isEmpty);
  });
  test('recommendation refresh completing after dispose is ignored', () async {
    final auth = FakeAuthService(initialSession: session(1));
    final started = Completer<void>();
    final response = Completer<http.Response>();
    final repo = ApiRecommendationRepository(
      apiClient: client(auth, (_) {
        started.complete();
        return response.future;
      }),
    );
    addTearDown(auth.dispose);
    final pending = repo.fetchRecommendations();
    await started.future;
    repo.dispose();
    response.complete(rows([recommendation(1)]));
    expect(await pending, isEmpty);
  });
  test('late notification response cannot overwrite new user data', () async {
    final auth = FakeAuthService(initialSession: session(1));
    final started = Completer<void>();
    final response = Completer<http.Response>();
    var count = 0;
    final repo = ApiNotificationRepository(
      apiClient: client(auth, (_) {
        if (++count == 1) {
          started.complete();
          return response.future;
        }
        return Future.value(rows([notice(2)]));
      }),
    );
    addTearDown(auth.dispose);
    addTearDown(repo.dispose);
    final old = repo.refresh();
    await started.future;
    auth.updateSession(session(2));
    await repo.refresh();
    expect(repo.notifications.single.id, 2);
    response.complete(rows([notice(1)]));
    await old;
    expect(repo.notifications.single.id, 2);
  });
  test(
    'recommendations request sends selected tenant and drops late old scope',
    () async {
      final auth = FakeAuthService(initialSession: session(1));
      final started = Completer<void>();
      final response = Completer<http.Response>();
      var org = 1;
      var count = 0;
      final headers = <String?>[];
      final repo = ApiRecommendationRepository(
        apiClient: client(auth, (req) {
          headers.add(req.headers['X-Organization-ID']);
          if (++count == 1) {
            started.complete();
            return response.future;
          }
          return Future.value(rows([recommendation(2)]));
        }),
        organizationIdProvider: () => org,
      );
      addTearDown(auth.dispose);
      addTearDown(repo.dispose);
      final old = repo.fetchRecommendations();
      await started.future;
      org = 2;
      await repo.fetchRecommendations();
      expect(repo.getInitialRecommendations().single.id, 2);
      response.complete(rows([recommendation(1)]));
      await old;
      expect(repo.getInitialRecommendations().single.id, 2);
      expect(headers, ['1', '2']);
    },
  );
  test(
    'notification bulk read stops when authentication changes mid-loop',
    () async {
      final auth = FakeAuthService(initialSession: session(1));
      final started = Completer<void>();
      final response = Completer<http.Response>();
      final writes = <String>[];
      final repo = ApiNotificationRepository(
        apiClient: client(auth, (req) {
          if (req.method == 'GET')
            return Future.value(rows([notice(1), notice(2)]));
          writes.add(req.url.path);
          if (writes.length == 1) {
            started.complete();
            return response.future;
          }
          return Future.value(rows([]));
        }),
      );
      addTearDown(auth.dispose);
      addTearDown(repo.dispose);
      await repo.refresh();
      final pending = repo.markAllVisibleAsRead(NotificationCategory.all);
      await started.future;
      auth.updateSession(session(2));
      response.complete(rows([]));
      await pending;
      expect(writes, hasLength(1));
    },
  );

  testWidgets(
    'dashboard replaces visible recommendation cards when organization changes',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      const orgA = OrganizationSummary(
        id: 1,
        name: 'Tenant A',
        slug: 'tenant-a',
      );
      const orgB = OrganizationSummary(
        id: 2,
        name: 'Tenant B',
        slug: 'tenant-b',
      );
      final auth = FakeAuthService(
        initialSession: session(1).copyWith(
          user: {
            'id': 1,
            'email': 'same@example.com',
            'organizations': [
              {
                'organization_id': 1,
                'organization_slug': 'tenant-a',
                'is_default': true,
              },
              {'organization_id': 2, 'organization_slug': 'tenant-b'},
            ],
          },
        ),
      );
      final org = OrganizationContextController(
        initialOrganizations: [orgA, orgB],
        initialSelectedOrganization: orgA,
      );
      final repo = ApiRecommendationRepository(
        apiClient: client(auth, (req) async {
          final id = int.parse(req.headers['X-Organization-ID']!);
          return rows([recommendation(id)]);
        }),
        organizationIdProvider: () => org.selectedOrganization?.id,
      );
      addTearDown(auth.dispose);
      addTearDown(org.dispose);
      addTearDown(repo.dispose);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'TEST',
            authService: auth,
            organizationContext: org,
            repository: const MockUserDashboardRepository(),
            recommendationRepository: repo,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Tenant 1 recommendation'), findsOneWidget);
      await org.selectOrganization(orgB);
      await tester.pumpAndSettle();
      expect(find.text('Tenant 1 recommendation'), findsNothing);
      expect(find.text('Tenant 2 recommendation'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'dashboard reloads visible cards when authenticated investor changes with a stable repository',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      final auth = FakeAuthService(initialSession: session(1));
      final repo = ApiRecommendationRepository(
        apiClient: client(auth, (req) async {
          final id = req.headers['Authorization']!.endsWith('mock-access-1')
              ? 1
              : 2;
          return rows([recommendation(id)]);
        }),
      );
      addTearDown(auth.dispose);
      addTearDown(repo.dispose);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'TEST',
            authService: auth,
            repository: const MockUserDashboardRepository(),
            recommendationRepository: repo,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Tenant 1 recommendation'), findsOneWidget);
      auth.updateSession(session(2));
      await tester.pumpAndSettle();
      expect(find.text('Tenant 1 recommendation'), findsNothing);
      expect(find.text('Tenant 2 recommendation'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'dashboard replaces cached cards when secondary or membership role changes',
    (tester) async {
      SharedPreferences.setMockInitialValues({});
      const tenant = OrganizationSummary(
        id: 1,
        name: 'Tenant A',
        slug: 'tenant-a',
      );
      AuthSession scoped(List<String> roles, String memberRole) => session(1)
          .copyWith(
            roles: roles,
            user: {
              'id': 1,
              'email': 'same@example.com',
              'organizations': [
                {
                  'organization_id': 1,
                  'organization_slug': 'tenant-a',
                  'role_name': memberRole,
                  'is_default': true,
                },
              ],
            },
          );
      final auth = FakeAuthService(
        initialSession: scoped(['USER', 'RESEARCH_ANALYST'], 'ORG_ADMIN'),
      );
      final org = OrganizationContextController(
        initialSelectedOrganization: tenant,
      );
      var responseId = 1;
      final repo = ApiRecommendationRepository(
        apiClient: client(
          auth,
          (_) async => rows([recommendation(responseId)]),
        ),
        organizationIdProvider: () => 1,
      );
      addTearDown(auth.dispose);
      addTearDown(org.dispose);
      addTearDown(repo.dispose);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: UserHomeScreen(
            environmentLabel: 'TEST',
            authService: auth,
            organizationContext: org,
            repository: const MockUserDashboardRepository(),
            recommendationRepository: repo,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Tenant 1 recommendation'), findsOneWidget);
      responseId = 2;
      auth.updateSession(scoped(['USER'], 'ORG_ADMIN'));
      await tester.pumpAndSettle();
      expect(find.text('Tenant 1 recommendation'), findsNothing);
      expect(find.text('Tenant 2 recommendation'), findsOneWidget);
      responseId = 3;
      auth.updateSession(scoped(['USER'], 'ORG_MEMBER'));
      await tester.pumpAndSettle();
      expect(find.text('Tenant 2 recommendation'), findsNothing);
      expect(find.text('Tenant 3 recommendation'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  group('generated response ordering and scope matrix', () {
    // This oracle uses only requested scope and the newest response, never
    // repository internals. Every tuple is enumerated deterministically.
    for (final kind in ['recommendations', 'notifications']) {
      final transitions = [
        'same',
        'account',
        'role',
        if (kind == 'recommendations') 'tenant',
      ];
      for (final change in transitions) {
        for (final oldFirst in [true, false]) {
          for (final oldFails in [true, false]) {
            test(
              '$kind/$change/oldFirst=$oldFirst/oldFails=$oldFails',
              () async {
                final auth = FakeAuthService(initialSession: session(1));
                var org = 1;
                final firstStarted = Completer<void>();
                final secondStarted = Completer<void>();
                final first = Completer<http.Response>();
                final second = Completer<http.Response>();
                final requests = <http.Request>[];
                final api = client(auth, (req) {
                  requests.add(req);
                  if (requests.length == 1) {
                    firstStarted.complete();
                    return first.future;
                  }
                  secondStarted.complete();
                  return second.future;
                });
                final suggestions = kind == 'recommendations'
                    ? ApiRecommendationRepository(
                        apiClient: api,
                        organizationIdProvider: () => org,
                      )
                    : null;
                final notices = kind == 'notifications'
                    ? ApiNotificationRepository(apiClient: api)
                    : null;
                addTearDown(auth.dispose);
                if (suggestions != null) addTearDown(suggestions.dispose);
                if (notices != null) addTearDown(notices.dispose);
                Future<void> refresh() async {
                  if (suggestions != null) {
                    await suggestions.fetchRecommendations();
                  } else {
                    await notices!.refresh();
                  }
                }

                List<int> visible() =>
                    suggestions
                        ?.getInitialRecommendations()
                        .map((x) => x.id)
                        .toList() ??
                    notices!.notifications.map((x) => x.id).toList();
                final old = refresh();
                await firstStarted.future;
                if (change == 'account') auth.updateSession(session(2));
                if (change == 'role')
                  auth.updateSession(
                    session(1)
                        .copyWith(roles: const ['USER', 'RESEARCH_ANALYST']),
                  );
                if (change == 'tenant') org = 2;
                final latest = refresh();
                await secondStarted.future;
                expect(visible(), isEmpty);
                final oldResponse = oldFails
                    ? http.Response(
                        '{"success":false}',
                        503,
                        headers: const {'content-type': 'application/json'},
                      )
                    : rows([
                        kind == 'recommendations'
                            ? recommendation(101)
                            : notice(101),
                      ]);
                final newResponse = rows([
                  kind == 'recommendations' ? recommendation(202) : notice(202),
                ]);
                if (oldFirst) {
                  first.complete(oldResponse);
                  await old;
                  expect(visible(), isEmpty);
                  second.complete(newResponse);
                  await latest;
                } else {
                  second.complete(newResponse);
                  await latest;
                  expect(visible(), [202]);
                  first.complete(oldResponse);
                  await old;
                }
                expect(visible(), [202]);
                expect(
                  suggestions?.errorMessage ?? notices?.errorMessage,
                  isNull,
                );
                expect(suggestions?.isLoading ?? notices?.isLoading, isFalse);
                expect(requests, hasLength(2));
                if (suggestions != null)
                  expect(requests.map((r) => r.headers['X-Organization-ID']), [
                    '1',
                    change == 'tenant' ? '2' : '1',
                  ]);
                expect(
                  requests.last.headers['Authorization']!.endsWith(
                    change == 'account' ? 'mock-access-2' : 'mock-access-1',
                  ),
                  isTrue,
                );
              },
            );
          }
        }
      }
    }
  });

  test('late list response cannot reverse an acknowledged read', () async {
    final auth = FakeAuthService(initialSession: session(1));
    final started = Completer<void>();
    final lateList = Completer<http.Response>();
    var loads = 0;
    final repo = ApiNotificationRepository(
      apiClient: client(auth, (req) {
        if (req.method == 'POST')
          return Future.value(
            http.Response(
              jsonEncode({
                'success': true,
                'data': {...notice(1), 'read_at': '2026-12-25T10:01:00Z'},
              }),
              200,
              headers: const {'content-type': 'application/json'},
            ),
          );
        if (++loads == 1) return Future.value(rows([notice(1)]));
        started.complete();
        return lateList.future;
      }),
    );
    addTearDown(auth.dispose);
    addTearDown(repo.dispose);
    await repo.refresh();
    expect(repo.unreadCount, 1);
    final refresh = repo.refresh();
    await started.future;
    expect(await repo.markAsRead(1), isTrue);
    expect(repo.unreadCount, 0);
    lateList.complete(rows([notice(1), notice(2)]));
    await refresh;
    expect(repo.unreadCount, 1);
    expect(repo.notifications.firstWhere((n) => n.id == 1).isUnread, isFalse);
    expect(repo.notifications.firstWhere((n) => n.id == 2).isUnread, isTrue);
  });

  test('read state is never transferred to another account for the same notification identifier', () async {
    final auth = FakeAuthService(initialSession: session(1));
    final repo = ApiNotificationRepository(
      apiClient: client(auth, (req) async {
        if (req.headers['Authorization']!.endsWith('mock-access-1')) {
          return rows([
            {...notice(1), 'read_at': '2026-12-25T10:01:00Z'},
          ]);
        }
        return rows([notice(1)]);
      }),
    );
    addTearDown(auth.dispose);
    addTearDown(repo.dispose);
    await repo.refresh();
    expect(repo.unreadCount, 0);
    auth.updateSession(session(2));
    expect(repo.notifications, isEmpty);
    await repo.refresh();
    expect(repo.unreadCount, 1);
  });
}
