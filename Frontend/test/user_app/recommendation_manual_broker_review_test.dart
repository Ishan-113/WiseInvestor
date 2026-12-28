import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/api_broker_repository.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/suggestion_decision_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendation_detail_screen.dart';
import 'package:wise_investor/apps/user/trading/data/api_order_repository.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets(
    'Manual review chooses a real account and opens only its official portal',
    (tester) async {
      final fixture = _Fixture();
      addTearDown(fixture.dispose);
      final launchCalls = <MethodCall>[];
      const channel = MethodChannel('plugins.flutter.io/url_launcher');
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(channel, (call) async {
            launchCalls.add(call);
            return true;
          });
      addTearDown(
        () => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
            .setMockMethodCallHandler(channel, null),
      );

      await fixture.open(tester);
      final review = find.text('Review for manual order');
      expect(review, findsOneWidget);
      expect(launchCalls, isEmpty);

      final choose = find.byType(DropdownButtonFormField<String?>);
      await tester.ensureVisible(choose);
      await tester.tap(choose);
      await tester.pumpAndSettle();
      await tester.tap(find.textContaining('Groww').last);
      await tester.pumpAndSettle();

      final orderReadsBefore = fixture.orderReads;
      await tester.ensureVisible(review);
      await tester.tap(review);
      await tester.pumpAndSettle();
      expect(find.text('Manual order review'), findsOneWidget);
      expect(find.textContaining('BUY FIXTURE-EQ'), findsWidgets);
      expect(find.text('Published entry range (reference)'), findsOneWidget);
      expect(launchCalls, isEmpty);
      expect(fixture.postRequests, isEmpty);

      final open = find.text('Open official broker portal');
      await tester.ensureVisible(open);
      await tester.tap(open);
      await tester.pumpAndSettle();

      expect(launchCalls, hasLength(1));
      expect(launchCalls.single.arguments['url'], 'https://groww.in/login');
      expect(fixture.postRequests, isEmpty);
      expect(
        fixture.orderReads,
        greaterThan(orderReadsBefore),
      ); // only GET status refresh
      expect(fixture.orders.strategyExecutions, isEmpty);
      expect(fixture.decision.decisionFor(50), isNull);
    },
  );

  testWidgets('A newly paused account cannot open its portal after review', (
    tester,
  ) async {
    final fixture = _Fixture(flags: {});
    addTearDown(fixture.dispose);
    final launches = <MethodCall>[];
    const channel = MethodChannel('plugins.flutter.io/url_launcher');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (call) async {
          launches.add(call);
          return true;
        });
    addTearDown(
      () => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(channel, null),
    );
    await fixture.open(tester);
    final choose = find.byType(DropdownButtonFormField<String?>);
    await tester.ensureVisible(choose);
    await tester.tap(choose);
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('Groww').last);
    await tester.pumpAndSettle();
    final review = find.text('Review for manual order');
    await tester.ensureVisible(review);
    await tester.tap(review);
    await tester.pumpAndSettle();
    expect(find.text('Manual order review'), findsOneWidget);
    fixture.flags['pausedAccount'] = true;
    final open = find.text('Open official broker portal');
    await tester.ensureVisible(open);
    await tester.tap(open);
    await tester.pumpAndSettle();
    expect(launches, isEmpty);
    expect(fixture.postRequests, isEmpty);
    expect(find.text('Review for manual order'), findsNothing);
    expect(find.text('Manual review notice'), findsOneWidget);
  });

  testWidgets(
    'Manual fallback is not exposed when recommendation or account is restricted',
    (tester) async {
      for (final flags in [
        {'pausedAccount': true},
        {'status': 'PAUSED'},
        {'locked': true},
        {'v55': true},
        {'expired': true},
        {'futureEntry': true},
        {'otherTenant': true},
      ]) {
        final fixture = _Fixture(flags: flags);
        await fixture.open(tester);
        expect(
          find.text('Review for manual order'),
          findsNothing,
          reason: '$flags',
        );
        expect(fixture.postRequests, isEmpty);
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pumpAndSettle();
        fixture.dispose();
      }
    },
  );
}

class _Fixture {
  _Fixture({this.flags = const {}}) {
    auth = FakeAuthService(
      initialSession: AuthSession(
        status: AuthStatus.authenticated,
        role: 'USER',
        roles: const ['USER'],
        accessToken: 'fixture-only',
        refreshToken: 'fixture-only',
        user: const {'id': 1, 'email': 'fixture@example.invalid'},
      ),
    );
    api = ApiClient(
      config: const AppConfig(
        environment: AppEnvironment.development,
        flavor: AppFlavor.user,
        apiBaseUrl: 'https://example.invalid/api/v1',
      ),
      authService: auth,
      client: MockClient(_respond),
    );
    recommendations = ApiRecommendationRepository(
      apiClient: api,
      organizationIdProvider: () => 1,
    );
    brokers = ApiBrokerConnectionRepository(
      apiClient: api,
      organizationId: 1,
      clock: () => now,
    );
    orders = ApiOrderRepository(
      apiClient: api,
      organizationId: 1,
      clock: () => now,
    );
  }

  final Map<String, Object> flags;
  final now = DateTime.utc(2026, 12, 28, 5);
  final postRequests = <Uri>[];
  int orderReads = 0;
  late final FakeAuthService auth;
  late final ApiClient api;
  late final ApiRecommendationRepository recommendations;
  late final ApiBrokerConnectionRepository brokers;
  late final ApiOrderRepository orders;
  final decision = LocalSuggestionDecisionRepository(persistToStorage: false);

  Map<String, dynamic> get recommendation => {
    'id': 50,
    'recommendation_code': flags['v55'] == true ? 'V55-SIGNAL-50' : 'REC-50',
    'title': 'Fixture review',
    'status': flags['status'] ?? 'PUBLISHED',
    'published_at': '2026-12-28T04:00:00Z',
    'entry_start': flags['futureEntry'] == true
        ? '2026-12-28T06:00:00Z'
        : '2026-12-28T04:00:00Z',
    'entry_end': flags['expired'] == true
        ? '2026-12-28T04:59:59Z'
        : '2026-12-28T06:00:00Z',
    'category': 'EQUITY',
    'underlying_symbol': 'FIXTURE-EQ',
    'is_locked': flags['locked'] == true,
    'legs': [
      {
        'leg_number': 1,
        'trading_symbol': 'FIXTURE-EQ',
        'exchange_code': 'NSE',
        'transaction_type': 'BUY',
        'product_type': 'CNC',
        'quantity_type': 'UNITS',
        'recommended_quantity': 2,
        'entry_price_min': '100',
        'entry_price_max': '102',
        'leg_status': 'ACTIVE',
      },
    ],
  };

  Map<String, dynamic> account(int id, String code, String name) => {
    'id': id,
    'broker_code': code,
    'broker': {'broker_code': code, 'broker_name': name},
    'broker_client_id': 'FIXTURE$id',
    'account_alias': 'Fixture account $id',
    'status': 'CONNECTED',
    'is_connected': true,
    'organization_id': flags['otherTenant'] == true ? 2 : 1,
    'token_expiry': '2026-12-28T12:00:00Z',
    'capabilities': {'orders': false},
    'manual_order_review_allowed': flags['pausedAccount'] != true,
  };

  Future<http.Response> _respond(http.Request request) async {
    final path = request.url.path;
    if (request.method != 'GET') postRequests.add(request.url);
    Object data = <Object>[];
    if (path.endsWith('/recommendations/50/')) {
      data = recommendation;
    } else if (path.endsWith('/brokers/accounts/')) {
      data = [
        account(11, 'ANGELONE', 'Angel One'),
        account(12, 'GROWW', 'Groww'),
      ];
    } else if (path.endsWith('/executions/') ||
        path.endsWith('/orders/') ||
        path.endsWith('/portfolio/pnl/')) {
      orderReads++;
    }
    return http.Response(
      jsonEncode(data),
      200,
      headers: const {'content-type': 'application/json'},
    );
  }

  Future<void> open(WidgetTester tester) async {
    final rec = await recommendations.fetchById(50);
    await brokers.refresh();
    await orders.refresh();
    await tester.pumpWidget(
      MaterialApp(
        theme: UserTheme.light,
        home: RecommendationDetailScreen(
          recommendation: rec!,
          recommendationRepository: recommendations,
          brokerRepository: brokers,
          orderRepository: orders,
          decisionRepository: decision,
          clock: () => now,
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  void dispose() {
    recommendations.dispose();
    brokers.dispose();
    orders.dispose();
    decision.dispose();
    auth.dispose();
  }
}
