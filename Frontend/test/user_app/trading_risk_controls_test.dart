import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/widgets/trading_risk_controls.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

void main() {
  testWidgets('Personal pause is confirmed and cannot turn off admin pause', (
    tester,
  ) async {
    final auth = FakeAuthService(
      initialSession: FakeAuthService.authenticatedSession(),
    );
    var paused = false;
    var changes = 0;
    final api = ApiClient(
      config: const AppConfig(
        environment: AppEnvironment.development,
        flavor: AppFlavor.user,
        apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
      ),
      authService: auth,
      client: MockClient((req) async {
        expect(req.url.path, '/api/v1/organizations/risk-controls/');
        expect(req.headers['X-Organization-ID'], '11');
        if (req.method == 'POST') {
          final body = jsonDecode(req.body) as Map;
          changes++;
          expect(body['reason'], 'Fixture');
          expect(body['confirmation'], paused ? 'RESUME' : 'PAUSE');
          paused = body['action'] == 'pause';
        }
        return http.Response(
          jsonEncode({
            'success': true,
            'data': {
              'self_paused': paused,
              'admin_paused': true,
              'platform_paused': false,
              'organization_paused': false,
              'v55_paused': false,
            },
          }),
          200,
        );
      }),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: TradingRiskControls(
            apiClient: api,
            organizationId: 11,
            showControls: true,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('New entries paused: Administrator'), findsOneWidget);
    await tester.tap(find.text('Pause my entries'));
    await tester.pumpAndSettle();
    expect(changes, 0);
    await tester.enterText(find.byType(TextField), 'Fixture');
    await tester.tap(find.text('Confirm pause'));
    await tester.pumpAndSettle();
    expect(changes, 1);
    expect(
      find.text('New entries paused: Administrator, Personal'),
      findsOneWidget,
    );
    await tester.tap(find.text('Resume my entries'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'Fixture');
    await tester.tap(find.text('Confirm resume'));
    await tester.pumpAndSettle();
    expect(changes, 2);
    expect(find.text('New entries paused: Administrator'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
