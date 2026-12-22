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
import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

const _pageKey = ValueKey<String>('broker-setup-page');

Finder _step(int number) => find.descendant(
  of: find.byKey(_pageKey),
  matching: find.byKey(ValueKey<String>('broker-step-$number')),
);

Finder _writableField() => find.byWidgetPredicate(
  (widget) => widget is EditableText && !widget.readOnly,
);

Finder _inside(int step, Finder content) =>
    find.descendant(of: _step(step), matching: content);

Future<void> _openSetup(
  WidgetTester tester, {
  required String code,
  required String name,
  List<Map<String, Object>> fields = const [],
}) async {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = const Size(390, 844);
  addTearDown(tester.view.resetDevicePixelRatio);
  addTearDown(tester.view.resetPhysicalSize);

  final requests = <http.Request>[];
  final api = ApiClient(
    config: const AppConfig(
      environment: AppEnvironment.development,
      flavor: AppFlavor.user,
      apiBaseUrl: 'https://wiseinvestor.example/api/v1',
    ),
    authService: FakeAuthService(
      initialSession: FakeAuthService.authenticatedSession(),
    ),
    client: MockClient((request) async {
      requests.add(request);
      final payload = switch (request.url.path) {
        '/api/v1/brokers/' => [
          {
            'broker_code': code,
            'broker_name': name,
            'is_active': true,
            'adapter_ready': true,
            'is_configured': true,
            'connection_mode': 'CREDENTIALS',
            'setup_fields': fields,
          },
        ],
        '/api/v1/brokers/accounts/' => [],
        '/api/v1/brokers/limits/' => {'max_accounts': 3, 'can_connect': true},
        _ => throw StateError('Unexpected setup request: ${request.url.path}'),
      };
      return http.Response(
        jsonEncode(payload),
        200,
        headers: {'content-type': 'application/json'},
      );
    }),
  );
  final repository = ApiBrokerConnectionRepository(apiClient: api);
  addTearDown(repository.dispose);
  await repository.refresh();

  await tester.pumpWidget(
    MaterialApp(
      theme: UserTheme.light,
      home: Scaffold(
        body: SingleChildScrollView(
          child: BrokerConnectionsSection(
            brokerRepository: repository,
            localWebOrigin: Uri.parse('http://127.0.0.1:5173/'),
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  final connect = find.text('Connect').last;
  await tester.ensureVisible(connect);
  await tester.tap(connect);
  await tester.pumpAndSettle();

  expect(find.byKey(_pageKey), findsOneWidget);
  expect(find.text('Connect $name'), findsOneWidget);
  expect(requests.map((request) => request.method), everyElement('GET'));
  expect(tester.takeException(), isNull);
}

void main() {
  testWidgets('Angel One shows credentials and verification in step cards', (
    tester,
  ) async {
    await _openSetup(
      tester,
      code: 'ANGELONE',
      name: 'Angel One',
      fields: [
        {'key': 'broker_client_id', 'label': 'Angel One client ID'},
        {'key': 'api_key', 'label': 'SmartAPI app key', 'is_sensitive': true},
        {'key': 'broker_pin', 'label': 'Angel One PIN', 'is_sensitive': true},
        {'key': 'otp_code', 'label': 'OTP', 'is_sensitive': true},
      ],
    );

    expect(_step(1), findsOneWidget);
    expect(_inside(1, _writableField()), findsNothing);
    expect(_inside(2, find.text('Angel One client ID')), findsOneWidget);
    expect(_inside(2, find.text('SmartAPI app key')), findsOneWidget);
    final verify = _inside(3, find.text('Verify & Connect'));
    expect(verify, findsOneWidget);
    await tester.ensureVisible(verify);
    await tester.pumpAndSettle();
    expect(verify.hitTestable(), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Groww guides approval before the final connect step', (
    tester,
  ) async {
    await _openSetup(tester, code: 'GROWW', name: 'Groww');

    expect(_inside(1, find.text('Open Groww API page')), findsOneWidget);
    expect(
      _inside(1, find.textContaining(RegExp(r'approv', caseSensitive: false))),
      findsWidgets,
    );
    expect(_inside(1, _writableField()), findsNothing);
    expect(
      _inside(
        3,
        find.byWidgetPredicate(
          (widget) =>
              widget is AppButton &&
              (widget.text == 'Verify & Connect' ||
                  widget.text == 'Save Groww details & connect'),
        ),
      ),
      findsOneWidget,
    );
  });
}
