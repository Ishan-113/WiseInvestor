import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/api_broker_repository.dart';
import 'package:wise_investor/apps/user/account/widgets/broker_connections_section.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

void main() {
  testWidgets('opted-in personal Upstox uses a private state-bound setup', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(1280, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final requests = <http.Request>[];
    const state = 'fixture-state-001';
    final api = ApiClient(
      config: const AppConfig(
        environment: AppEnvironment.development,
        flavor: AppFlavor.user,
        apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
      ),
      authService: FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(),
      ),
      client: MockClient((request) async {
        requests.add(request);
        final path = request.url.path;
        Object body = <Object>[];
        if (path.endsWith('/brokers/')) {
          body = [
            {
              'broker_code': 'UPSTOX',
              'broker_name': 'Upstox Developer API',
              'adapter_ready': true,
              'is_active': true,
              'is_configured': true,
              'connection_mode': 'CREDENTIALS',
              'supports_orders': false,
              'personal_upstox_available': true,
              'setup_redirect_url':
                  'http://127.0.0.1:5173/upstox-personal-callback.html',
            },
          ];
        } else if (path.endsWith('/personal/start/')) {
          body = {
            'attempt_id': state,
            'state': state,
            'login_url':
                'https://api.upstox.com/v2/login/authorization/dialog?state=$state',
          };
        } else if (path.endsWith('/personal/finish/')) {
          body = {
            'id': 99,
            'broker_code': 'UPSTOX',
            'broker_name': 'Upstox',
            'broker_client_id': 'FIXTURE-OWNER',
            'account_alias': 'Personal Upstox',
            'status': 'CONNECTED',
            'is_connected': true,
            'personal_upstox': true,
            'supports_orders': false,
          };
        }
        return http.Response(
          jsonEncode(body),
          200,
          headers: {'content-type': 'application/json'},
        );
      }),
    );
    final repo = ApiBrokerConnectionRepository(apiClient: api);
    addTearDown(repo.dispose);
    await repo.refresh();
    await tester.pumpWidget(
      MaterialApp(
        theme: UserTheme.light,
        home: Scaffold(
          body: SingleChildScrollView(
            child: BrokerConnectionsSection(brokerRepository: repo),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Connect Upstox'));
    await tester.pumpAndSettle();
    expect(find.text('Personal Upstox setup'), findsOneWidget);
    expect(
      find.textContaining('upstox-personal-callback.html'),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey('upstox-personal-secret')),
      findsOneWidget,
    );
    await tester.enterText(
      find.byKey(const ValueKey('upstox-personal-client')),
      'FIXTURE-OWNER',
    );
    await tester.enterText(
      find.byKey(const ValueKey('upstox-personal-key')),
      'fixture-app-key',
    );
    await tester.enterText(
      find.byKey(const ValueKey('upstox-personal-secret')),
      'fixture-secret',
    );
    await tester.ensureVisible(find.text('Generate sign-in link'));
    await tester.tap(find.text('Generate sign-in link'));
    await tester.pumpAndSettle();
    expect(find.text('Open Upstox sign-in'), findsOneWidget);
    final start = requests.singleWhere(
      (r) => r.url.path.endsWith('/personal/start/'),
    );
    expect(jsonDecode(start.body)['api_secret'], 'fixture-secret');
    await tester.ensureVisible(
      find.byKey(const ValueKey('upstox-personal-code')),
    );
    await tester.enterText(
      find.byKey(const ValueKey('upstox-personal-code')),
      'fixture-code',
    );
    await tester.enterText(
      find.byKey(const ValueKey('upstox-personal-state')),
      'wrong-state',
    );
    await tester.tap(find.text('Connect portfolio'));
    await tester.pumpAndSettle();
    expect(find.textContaining('does not match'), findsOneWidget);
    expect(
      requests.where((r) => r.url.path.endsWith('/personal/finish/')),
      isEmpty,
    );
    await tester.enterText(
      find.byKey(const ValueKey('upstox-personal-state')),
      state,
    );
    await tester.tap(find.text('Connect portfolio'));
    await tester.pumpAndSettle();
    final call = requests.singleWhere(
      (r) => r.url.path.endsWith('/personal/finish/'),
    );
    expect(jsonDecode(call.body)['state'], state);
    expect(repo.accounts.single.personalUpstox, isTrue);
    expect(repo.accounts.single.supportsOrders, isFalse);
    expect(repo.usableAccounts, isEmpty);
  });
}
