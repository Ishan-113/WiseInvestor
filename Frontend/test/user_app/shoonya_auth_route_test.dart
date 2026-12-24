import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart' as http_testing;
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/api_broker_repository.dart';
import 'package:wise_investor/apps/user/account/widgets/broker_connections_section.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

void main() {
  testWidgets(
    'Shoonya missing assigned authentication route blocks hosted sign-in',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      var writes = 0;
      final api = ApiClient(
        config: const AppConfig(
          environment: AppEnvironment.development,
          flavor: AppFlavor.user,
          apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        ),
        authService: FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession(),
        ),
        client: http_testing.MockClient((request) async {
          if (request.method != 'GET') writes++;
          final Object body = request.url.path.endsWith('/brokers/')
              ? [
                  {
                    'broker_code': 'SHOONYA',
                    'broker_name': 'Shoonya',
                    'adapter_ready': true,
                    'is_active': true,
                    'is_configured': true,
                    'connection_mode': 'CREDENTIALS',
                    'supports_orders': false,
                    'authentication_route_ready': false,
                    'setup_fields': [
                      {
                        'key': 'account_alias',
                        'label': 'Account alias',
                        'required': false,
                      },
                      {
                        'key': 'broker_client_id',
                        'label': 'Shoonya user ID',
                        'required': true,
                      },
                      {
                        'key': 'api_key',
                        'label': 'Shoonya API client ID',
                        'required': true,
                      },
                      {
                        'key': 'api_secret',
                        'label': 'Shoonya API secret',
                        'field_type': 'password',
                        'required': true,
                      },
                      {
                        'key': 'request_token',
                        'label': 'One-time authorization code',
                        'field_type': 'password',
                        'required': true,
                      },
                    ],
                  },
                ]
              : <Object>[];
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
      expect(repo.availableBrokers.single.authenticationRouteReady, isFalse);
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: Scaffold(
            body: SingleChildScrollView(
              child: BrokerConnectionsSection(
                brokerRepository: repo,
                localWebOrigin: Uri.parse('http://127.0.0.1:5173'),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Connect'));
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Assigned authentication route is not ready'),
        findsOneWidget,
      );
      final button = find.text('Open Shoonya sign-in');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(
        find.textContaining('enroll your assigned authentication route'),
        findsOneWidget,
      );
      expect(writes, 0);
    },
  );
}
