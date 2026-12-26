import 'dart:async';
import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart' as http_testing;
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/account/data/api_broker_repository.dart';
import 'package:wise_investor/apps/user/account/widgets/broker_connections_section.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/api_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/broker_status_card.dart';
import 'package:wise_investor/apps/user/portfolio/data/api_broker_portfolio_repository.dart';
import 'package:wise_investor/apps/user/portfolio/data/broker_portfolio_repository.dart';
import 'package:wise_investor/apps/user/portfolio/models/broker_portfolio_models.dart';
import 'package:wise_investor/apps/user/portfolio/widgets/broker_funds_summary_card.dart';
import 'package:wise_investor/apps/user/portfolio/widgets/broker_portfolio_workspace.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/models/recommendation_models.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendation_detail_screen.dart';
import 'package:wise_investor/apps/user/screens/broker_onboarding_screen.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/shared/broker_auth_launcher.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/api_order_repository.dart';
import 'package:wise_investor/apps/user/trading/screens/orders_and_activity_workspace.dart';
import 'package:wise_investor/apps/user/trading/widgets/broker_account_selector.dart';
import 'package:wise_investor/core/authentication/auth_service.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/organizations/organization_context_controller.dart';
import 'package:wise_investor/core/organizations/organization_model.dart';
import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

class _FakeBrokerAuthLauncher implements BrokerAuthLauncher {
  final StreamController<Uri> _controller = StreamController<Uri>.broadcast();
  final List<String> launchedUrls = <String>[];
  bool shouldLaunchSucceed = true;
  Uri? pendingCallbackUri;

  @override
  Stream<Uri> get callbackUriStream => _controller.stream;

  void emitCallbackUri(Uri uri) => _controller.add(uri);

  @override
  Future<bool> launchAuthUrl(String url) async {
    launchedUrls.add(url);
    return shouldLaunchSucceed;
  }

  @override
  Future<Uri?> consumePendingCallbackUri() async {
    final next = pendingCallbackUri;
    pendingCallbackUri = null;
    return next;
  }

  @override
  void dispose() {
    _controller.close();
  }
}

class _ControlledPortfolioRepository implements BrokerPortfolioRepository {
  _ControlledPortfolioRepository({required this.handler});

  final Future<BrokerAccountPortfolioSnapshot> Function(
    ConnectedBrokerAccount account,
  )
  handler;

  @override
  BrokerAccountPortfolioSnapshot? getSnapshotForAccount(
    ConnectedBrokerAccount account,
  ) => null;

  @override
  Future<BrokerAccountPortfolioSnapshot> fetchPortfolioForAccount(
    ConnectedBrokerAccount account,
  ) => handler(account);
}

ApiClient _mockApiClient(
  Future<http.Response> Function(http.Request request) handler,
) {
  final auth = FakeAuthService(
    initialSession: FakeAuthService.authenticatedSession(),
  );
  return ApiClient(
    config: const AppConfig(
      environment: AppEnvironment.development,
      flavor: AppFlavor.user,
      apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
    ),
    authService: auth,
    client: http_testing.MockClient(handler),
  );
}

http.Response _json(Object body, {int statusCode = 200}) {
  return http.Response(
    jsonEncode(body),
    statusCode,
    headers: const <String, String>{'content-type': 'application/json'},
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('BrokerAuthLauncher.parseCallbackInput', () {
    test(
      'parses deep-link URL, bare token, cancellation, mismatch, and error',
      () {
        final success = BrokerAuthLauncher.parseCallbackInput(
          'wiseinvestor://broker-callback?request_token=req-abc&state=st-1&broker_code=ZERODHA&client_id=ZD100',
          expectedBrokerCode: 'ZERODHA',
          expectedState: 'st-1',
        );
        expect(success.isSuccess, isTrue);
        expect(success.requestToken, 'req-abc');
        expect(success.brokerClientId, 'ZD100');

        final bare = BrokerAuthLauncher.parseCallbackInput(
          'raw_request_token_123',
          expectedBrokerCode: 'ZERODHA',
          expectedState: 'st-1',
        );
        expect(bare.isSuccess, isTrue);
        expect(bare.requestToken, 'raw_request_token_123');

        final cancelled = BrokerAuthLauncher.parseCallbackInput(
          'wiseinvestor://broker-callback?status=cancelled&state=st-1',
          expectedBrokerCode: 'ZERODHA',
          expectedState: 'st-1',
        );
        expect(cancelled.isSuccess, isFalse);
        expect(cancelled.isCancelled, isTrue);

        final actionCancel = BrokerAuthLauncher.parseCallbackInput(
          'wiseinvestor://broker-callback?action=cancel',
          expectedBrokerCode: 'ZERODHA',
          expectedState: 'st-1',
        );
        expect(actionCancel.isCancelled, isTrue);

        final mismatch = BrokerAuthLauncher.parseCallbackInput(
          'wiseinvestor://broker-callback?request_token=req-abc&state=wrong',
          expectedBrokerCode: 'ZERODHA',
          expectedState: 'st-1',
        );
        expect(mismatch.isSuccess, isFalse);
        expect(mismatch.errorMessage, contains('state mismatch'));

        final failed = BrokerAuthLauncher.parseCallbackInput(
          'wiseinvestor://broker-callback?status=error&error_description=Token+expired',
          expectedBrokerCode: 'ZERODHA',
          expectedState: 'st-1',
        );
        expect(failed.isSuccess, isFalse);
        expect(failed.errorMessage, contains('Token expired'));

        final relayHttps = BrokerAuthLauncher.parseCallbackInput(
          'https://api.wiseinvestor.local/api/v1/brokers/callback/relay/?status=success&request_token=req-relay&state=st-1',
          expectedBrokerCode: 'ZERODHA',
          expectedState: 'st-1',
        );
        expect(relayHttps.isSuccess, isTrue);
        expect(relayHttps.requestToken, 'req-relay');
        expect(relayHttps.state, 'st-1');
        expect(relayHttps.brokerCode, 'ZERODHA');

        final wrongBroker = BrokerAuthLauncher.parseCallbackInput(
          'wiseinvestor://broker-callback?request_token=req-abc&state=st-1&broker_code=UPSTOX',
          expectedBrokerCode: 'ZERODHA',
          expectedState: 'st-1',
        );
        expect(wrongBroker.isSuccess, isFalse);
        expect(
          wrongBroker.errorMessage,
          'Callback broker does not match selected provider.',
        );
      },
    );

    test('MethodChannelBrokerAuthLauncher falls back on MissingPluginException and blocks unsafe URL schemes', () async {
      final launchedUris = <Uri>[];
      final launcher = MethodChannelBrokerAuthLauncher(
        channel: const MethodChannel('test/missing_broker_auth_channel'),
        fallbackLauncher: (uri) async {
          launchedUris.add(uri);
          return true;
        },
      );
      addTearDown(launcher.dispose);

      final badScheme = await launcher.launchAuthUrl('javascript:alert(1)');
      expect(badScheme, isFalse);
      expect(launchedUris, isEmpty);

      final ok = await launcher.launchAuthUrl(
        'https://kite.zerodha.com/connect/login?v=3&api_key=k',
      );
      expect(ok, isTrue);
      expect(launchedUris, hasLength(1));
      expect(launchedUris.first.host, 'kite.zerodha.com');
    });
  });

  testWidgets(
    'inactive Upstox opens setup preview without auth or credential collection',
    (tester) async {
      var writes = 0;
      final api = _mockApiClient((request) async {
        if (request.method != 'GET') writes++;
        if (request.url.path.endsWith('/brokers/')) {
          return _json([
            {
              'broker_code': 'UPSTOX',
              'broker_name': 'Upstox',
              'adapter_ready': true,
              'is_active': false,
              'is_configured': false,
              'execution_ip': '192.0.2.20',
              'setup_redirect_url':
                  'https://wi.example/api/v1/brokers/callback/upstox/',
            },
          ]);
        }
        if (request.url.path.endsWith('/brokers/accounts/')) return _json([]);
        return _json(<String, dynamic>{}, statusCode: 404);
      });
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
      expect(find.text('Configuration required'), findsOneWidget);
      final setup = find.text('Upstox Setup');
      await tester.ensureVisible(setup);
      await tester.tap(setup);
      await tester.pumpAndSettle();
      expect(find.text('Set up Upstox'), findsOneWidget);
      expect(find.text('Setup preview'), findsOneWidget);
      expect(
        find.textContaining('paused new Business API onboarding'),
        findsOneWidget,
      );
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.byKey(const ValueKey('broker-setup-page')), findsOneWidget);
      expect(find.text('Copy Upstox IP'), findsOneWidget);
      expect(find.text('Copy Upstox Redirect URL'), findsOneWidget);
      expect(find.text('Open Upstox My Apps'), findsOneWidget);
      expect(find.text('Continue to Upstox sign-in'), findsNothing);
      expect(
        find.byWidgetPredicate(
          (widget) => widget is EditableText && !widget.readOnly,
        ),
        findsNothing,
      );
      expect(writes, 0);
    },
  );

  testWidgets(
    'API-backed Mock connects without browser auth and its disconnected account can be removed',
    (tester) async {
      final launcher = _FakeBrokerAuthLauncher();
      addTearDown(launcher.dispose);
      const account = <String, dynamic>{
        'id': 99,
        'broker_code': 'MOCK',
        'broker_name': 'Mock Broker',
        'broker_client_id': 'MOCK',
        'account_alias': 'Primary Account',
      };
      var connected = false;
      var removals = 0;
      var completions = 0;
      final api = _mockApiClient((request) async {
        final path = request.url.path;
        if (path.endsWith('/brokers/')) {
          return _json([
            {
              'broker_code': 'MOCK',
              'broker_name': 'Mock Broker',
              'adapter_ready': true,
              'is_active': true,
              'is_configured': true,
              'connection_mode': 'OAUTH',
            },
          ]);
        }
        if (path.endsWith('/brokers/accounts/')) return _json([]);
        if (path.endsWith('/brokers/connect/')) {
          expect(jsonDecode(request.body)['broker_code'], 'MOCK');
          return _json({
            'broker_code': 'MOCK',
            'broker_name': 'Mock Broker',
            'state': 'mock-test-state',
            'authorization_url': '/api/v1/brokers/callback/?state=mock-test-state&request_token=mock_token',
          });
        }
        if (path.endsWith('/brokers/callback/')) {
          completions++;
          expect(request.url.queryParameters['state'], 'mock-test-state');
          expect(request.url.queryParameters['request_token'], 'mock_token');
          connected = true;
          return _json({...account, 'status': 'CONNECTED'});
        }
        if (path.endsWith('/brokers/accounts/99/') &&
            request.method == 'DELETE') {
          if (request.url.queryParameters['remove'] == '1') {
            expect(connected, isFalse);
            removals++;
          } else {
            connected = false;
          }
          return _json({...account, 'status': 'DISCONNECTED'});
        }
        return _json(<String, dynamic>{}, statusCode: 404);
      });
      final repo = ApiBrokerConnectionRepository(apiClient: api);
      addTearDown(repo.dispose);
      await repo.refresh();
      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: Scaffold(
            body: SingleChildScrollView(
              child: BrokerConnectionsSection(
                brokerRepository: repo,
                authLauncher: launcher,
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
      expect(find.byKey(const ValueKey('broker-setup-page')), findsOneWidget);
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.text('Step 1 - Name Your Sample Account'), findsOneWidget);
      await tester.ensureVisible(find.text('Connect simulated account'));
      await tester.tap(find.text('Connect simulated account'));
      await tester.pumpAndSettle();
      expect(completions, 1);
      expect(launcher.launchedUrls, isEmpty);
      expect(repo.accounts.single.isSimulated, isTrue);
      final disconnect = find.text('Disconnect').first;
      await tester.ensureVisible(disconnect);
      await tester.tap(disconnect);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Disconnect Account'));
      await tester.pumpAndSettle();
      final accountMenu = find.byTooltip('Account options').first;
      await tester.ensureVisible(accountMenu);
      await tester.tap(accountMenu);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Remove Broker Account'));
      await tester.pumpAndSettle();
      expect(removals, 0);
      expect(
        find.textContaining('does not cancel broker orders or close positions'),
        findsOneWidget,
      );
      await tester.tap(find.text('Remove Account'));
      await tester.pumpAndSettle();
      expect(removals, 1);
      expect(repo.accounts, isEmpty);
    },
  );

  testWidgets('connected Upstox can check registration without trading', (
    tester,
  ) async {
    var checks = 0;
    var writes = 0;
    final api = _mockApiClient((request) async {
      if (request.method != 'GET') writes++;
      if (request.url.path.endsWith('/brokers/')) {
        return _json([
          {
            'broker_code': 'UPSTOX',
            'broker_name': 'Upstox',
            'adapter_ready': true,
            'is_active': true,
            'is_configured': true,
          },
        ]);
      }
      if (request.url.path.endsWith('/brokers/accounts/')) {
        return _json([
          {
            'id': '19',
            'broker_code': 'UPSTOX',
            'broker_name': 'Upstox',
            'account_alias': 'Research account',
            'status': 'CONNECTED',
            'is_connected': true,
            'capabilities': {'orders': false},
          },
        ]);
      }
      if (request.url.path.endsWith('/accounts/19/upstox/registered-ip/')) {
        checks++;
        return _json({'result': 'match'});
      }
      return _json(<String, dynamic>{}, statusCode: 404);
    });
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
    expect(find.text('Reconnect'), findsOneWidget);
    final check = find.text('Check registered IP');
    await tester.ensureVisible(check);
    await tester.tap(check);
    await tester.pumpAndSettle();
    expect(find.text('Upstox registered IP'), findsOneWidget);
    expect(
      find.textContaining('does not verify live order routing'),
      findsOneWidget,
    );
    expect(checks, 1);
    expect(writes, 0);
  });

  for (final (code, name, prerequisite) in [
    ('ANGELONE', 'Angel One', 'Publisher app'),
    ('SHOONYA', 'Shoonya', 'vendor OAuth app'),
  ]) {
    testWidgets('inactive $name Connect opens setup without requesting auth', (
      tester,
    ) async {
      var writes = 0;
      final api = _mockApiClient((request) async {
        if (request.method != 'GET') writes++;
        if (request.url.path.endsWith('/brokers/')) {
          return _json([
            {
              'broker_code': code,
              'broker_name': name,
              'adapter_ready': true,
              'is_active': false,
              'is_configured': false,
            },
          ]);
        }
        if (request.url.path.endsWith('/brokers/accounts/')) return _json([]);
        return _json(<String, dynamic>{}, statusCode: 404);
      });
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
      expect(find.text('Setup Required'), findsOneWidget);
      final connect = find.text('Connect');
      await tester.ensureVisible(connect);
      await tester.tap(connect);
      await tester.pumpAndSettle();
      final page = find.byKey(const ValueKey('broker-setup-page'));
      expect(page, findsOneWidget);
      expect(find.byType(AlertDialog), findsNothing);
      expect(
        find.descendant(of: page, matching: find.text('Connect $name')),
        findsOneWidget,
      );
      expect(find.textContaining(prerequisite), findsOneWidget);
      expect(find.byType(EditableText), findsNothing);
      expect(writes, 0);
    });
  }

  testWidgets(
    'AliceBlue local setup requests individual OAuth credentials without enabling orders',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(1280, 900));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      var writes = 0;
      final api = _mockApiClient((request) async {
        if (request.url.path.endsWith('/brokers/')) {
          return _json([
            {
              'broker_code': 'ALICEBLUE',
              'broker_name': 'AliceBlue ANT',
              'adapter_ready': true,
              'is_active': true,
              'is_configured': true,
              'connection_mode': 'CREDENTIALS',
              'supports_orders': false,
              'setup_fields': [
                {
                  'key': 'account_alias',
                  'label': 'Account alias',
                  'required': false,
                },
                {
                  'key': 'broker_client_id',
                  'label': 'AliceBlue user ID',
                  'required': true,
                },
                {
                  'key': 'api_key',
                  'label': 'AliceBlue app code',
                  'required': true,
                  'is_sensitive': true,
                },
                {
                  'key': 'api_secret',
                  'label': 'AliceBlue API secret',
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
          ]);
        }
        if (request.url.path.endsWith('/brokers/accounts/')) return _json([]);
        if (request.url.path.endsWith('/brokers/credentials/connect/')) {
          writes++;
          final body = jsonDecode(request.body);
          expect(body['broker_code'], 'ALICEBLUE');
          expect(body['broker_client_id'], 'AL123');
          expect(body['api_key'], 'fixture-app');
          expect(body['api_secret'], 'fixture-secret');
          expect(body['request_token'], 'fixture-code');
          return _json({
            'success': false,
            'error': {
              'code': 'ALICEBLUE_AUTH_CODE_REJECTED',
              'message': 'Fresh code required.',
            },
          }, statusCode: 400);
        }
        return _json({}, statusCode: 404);
      });
      final repo = ApiBrokerConnectionRepository(apiClient: api);
      addTearDown(repo.dispose);
      await repo.refresh();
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
        find.textContaining('Create your AliceBlue API app'),
        findsOneWidget,
      );
      expect(find.text('Open AliceBlue sign-in'), findsOneWidget);
      expect(
        find.text('http://127.0.0.1:5173/aliceblue-callback.html'),
        findsOneWidget,
      );
      expect(writes, 0);
      final fields = find.byWidgetPredicate(
        (widget) => widget is EditableText && !widget.readOnly,
      );
      expect(fields, findsNWidgets(5));
      for (final (index, value) in [
        (1, 'AL123'),
        (2, 'fixture-app'),
        (3, 'fixture-secret'),
        (4, 'fixture-code'),
      ]) {
        await tester.ensureVisible(fields.at(index));
        await tester.enterText(fields.at(index), value);
      }
      await tester.ensureVisible(find.text('Verify & Connect'));
      await tester.tap(find.text('Verify & Connect'));
      await tester.pumpAndSettle();
      expect(writes, 1);
      expect(find.text('Verification Failed'), findsOneWidget);
      expect(
        tester.widget<EditableText>(fields.at(4)).controller.text,
        isEmpty,
      );
    },
  );

  group('Optional Broker Onboarding', () {
    testWidgets(
      'scrolls to all broker choices without opening setup and persists skip decision on "I\'ll do this later"',
      (WidgetTester tester) async {
        SharedPreferences.setMockInitialValues(<String, Object>{});
        final auth = FakeAuthService(
          initialSession: FakeAuthService.authenticatedSession(
            email: 'investor@example.com',
            needsOnboarding: true,
          ),
        );
        final apiClient = _mockApiClient((request) async {
          if (request.url.path.endsWith('/brokers/')) {
            return _json(<Map<String, dynamic>>[
              <String, dynamic>{
                'broker_code': 'ZERODHA',
                'broker_name': 'Zerodha Kite Connect',
                'is_active': true,
                'adapter_ready': true,
                'supports_orders': true,
                'supports_quotes': true,
              },
              <String, dynamic>{
                'broker_code': 'DHAN',
                'broker_name': 'DhanHQ API',
                'is_active': true,
                'adapter_ready': true,
              },
            ]);
          }
          if (request.url.path.endsWith('/brokers/accounts/')) {
            return _json(const <dynamic>[]);
          }
          return _json(<String, dynamic>{}, statusCode: 404);
        });
        final brokerRepo = ApiBrokerConnectionRepository(apiClient: apiClient);
        addTearDown(brokerRepo.dispose);

        var finished = false;
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: BrokerOnboardingScreen(
              authService: auth,
              environmentLabel: 'development',
              brokerRepository: brokerRepo,
              onOnboardingFinished: () => finished = true,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Optional Broker Onboarding'), findsOneWidget);
        expect(find.text('Zerodha Kite Connect'), findsOneWidget);
        expect(find.text('Optional'), findsOneWidget);
        final connect = find.text('Connect Broker');
        expect(connect, findsOneWidget);
        await tester.ensureVisible(connect);
        final available = find.text('Available Brokers');
        final before = tester.getTopLeft(available).dy;
        await tester.tap(connect);
        await tester.pumpAndSettle();
        expect(tester.getTopLeft(available).dy, lessThan(before));
        expect(available.hitTestable(), findsOneWidget);
        expect(find.text('DhanHQ API'), findsOneWidget);
        expect(find.text('Zerodha Kite Connect Setup'), findsNothing);
        expect(finished, isFalse);

        await tester.ensureVisible(find.text("I'll do this later").first);
        await tester.tap(find.text("I'll do this later").first);
        await tester.pumpAndSettle();

        expect(finished, isTrue);
        expect(
          await AuthService.shouldShowBrokerOnboarding(auth.session.user),
          isFalse,
        );
      },
    );
  });

  group('Production Broker OAuth, Multi-Account, Reconnect & Disconnect', () {
    testWidgets(
      'completes per-user Zerodha setup, credential validation/obscuring, OAuth callback, cancellation, expired reconnect, multiple accounts, sync, and disconnect',
      (WidgetTester tester) async {
        final accountsPayload = <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 1,
            'broker': <String, dynamic>{
              'id': 1,
              'broker_code': 'ZERODHA',
              'broker_name': 'Zerodha Kite Connect',
              'is_active': true,
              'supports_orders': false,
              'supports_funds': true,
              'supports_holdings': true,
              'supports_positions': true,
            },
            'account_alias': 'Primary Equity',
            'broker_client_id': 'ZD101',
            'status': 'RECONNECT_REQUIRED',
            'is_connected': false,
            'is_token_expired': true,
            'has_credentials': true,
            'masked_api_key': 'kit****101',
            'credential_version': 1,
            'credentials_configured_at': '2026-11-28T09:00:00Z',
            'last_authenticated_at': '2026-11-29T09:00:00Z',
            'last_sync_at': '2026-11-29T09:00:00Z',
            'last_sync_status': 'OK',
            'profile': <String, dynamic>{
              'user_id': 'ZD101',
              'user_name': 'Aarav Mehta',
              'email': 'aarav@example.com',
              'exchanges': <String>['NSE', 'BSE'],
            },
          },
        ];
        var nextConnectId = 2;
        var failCallbackWithDuplicate = false;
        var connectCalls = 0;
        var reconnectCalls = 0;
        final savedCredentialPayloads = <Map<String, dynamic>>[];

        final apiClient = _mockApiClient((request) async {
          final path = request.url.path;
          if (path.endsWith('/brokers/')) {
            return _json(<Map<String, dynamic>>[
              <String, dynamic>{
                'broker_code': 'ZERODHA',
                'broker_name': 'Zerodha Kite Connect',
                'is_active': true,
                'adapter_ready': true,
                'is_configured': true,
                'is_available_for_connection': true,
                'execution_ip': '192.0.2.10',
                'supports_orders': false,
                'supports_quotes': true,
                'supports_funds': true,
                'supports_holdings': true,
                'supports_positions': true,
              },
            ]);
          }
          if (path.endsWith('/brokers/accounts/')) {
            return _json(accountsPayload);
          }
          if (path.endsWith('/brokers/limits/')) {
            return _json(<String, dynamic>{
              'max_accounts': 5,
              'used_accounts': accountsPayload
                  .where((a) => a['status'] != 'DISCONNECTED')
                  .length,
              'remaining_accounts': 3,
              'can_connect': true,
              'source': 'DEFAULT',
            });
          }
          if (path.endsWith('/brokers/zerodha/setup/')) {
            final requestedId = request.url.queryParameters['account_id'];
            Map<String, dynamic>? selected;
            if (requestedId != null) {
              for (final acc in accountsPayload) {
                if ('${acc['id']}' == requestedId) {
                  selected = acc;
                  break;
                }
              }
            }
            return _json(<String, dynamic>{
              'callback_url': 'https://api.wiseinvestor.in/api/v1/brokers/zerodha/callback/',
              'callback_url_configured': true,
              'developer_portal_url': 'https://developers.kite.trade/',
              'docs_url': 'https://kite.trade/docs/connect/v3/',
              'accounts': accountsPayload,
              'selected_account': ?selected,
            });
          }
          if (path.endsWith('/brokers/zerodha/credentials/') &&
              request.method == 'POST') {
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            savedCredentialPayloads.add(body);
            final id = nextConnectId++;
            final created = <String, dynamic>{
              'id': id,
              'broker': <String, dynamic>{
                'id': 1,
                'broker_code': 'ZERODHA',
                'broker_name': 'Zerodha Kite Connect',
                'is_active': true,
              },
              'account_alias': body['account_alias'] ?? 'Options Desk',
              'broker_client_id': 'PENDING-$id',
              'status': 'PENDING',
              'is_connected': false,
              'is_token_expired': false,
              'has_credentials': true,
              'masked_api_key': 'kit****202',
              'credential_version': 1,
              'credentials_configured_at': '2026-12-03T10:10:00Z',
              'last_authenticated_at': '2026-12-03T10:10:00Z',
              'last_sync_at': '2026-12-03T10:10:00Z',
              'last_sync_status': 'NEVER',
            };
            accountsPayload.add(created);
            return _json(<String, dynamic>{
              'account': created,
              'callback_url': 'https://api.wiseinvestor.in/api/v1/brokers/zerodha/callback/',
            }, statusCode: 201);
          }
          if (path.endsWith('/brokers/connect/') && request.method == 'POST') {
            connectCalls++;
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            return _json(<String, dynamic>{
              'broker_code': 'ZERODHA',
              'broker_name': 'Zerodha Kite Connect',
              'state': 'oauth-state-2',
              'account_id': body['account_id'],
              'credential_version': 1,
              'authorization_url': 'https://kite.zerodha.com/connect/login?api_key=user-key-2&v=3&state=oauth-state-2',
            });
          }
          if (path.endsWith('/brokers/accounts/1/reconnect/') &&
              request.method == 'POST') {
            reconnectCalls++;
            return _json(<String, dynamic>{
              'broker_code': 'ZERODHA',
              'broker_name': 'Zerodha Kite Connect',
              'state': 'oauth-state-1',
              'account_id': 1,
              'credential_version': 1,
              'authorization_url': 'https://kite.zerodha.com/connect/login?api_key=user-key-1&v=3&state=oauth-state-1',
            });
          }
          if (path.endsWith('/brokers/callback/')) {
            if (failCallbackWithDuplicate) {
              return _json(<String, dynamic>{
                'success': false,
                'error': <String, dynamic>{
                  'code': 'DUPLICATE_BROKER_ACCOUNT',
                  'message': 'This broker account is already linked.',
                },
              }, statusCode: 400);
            }
            final token = request.url.queryParameters['request_token'];
            if (token == 'reauth-token') {
              accountsPayload[0]['status'] = 'CONNECTED';
              accountsPayload[0]['is_connected'] = true;
              accountsPayload[0]['is_token_expired'] = false;
              return _json(accountsPayload[0]);
            }
            final target = accountsPayload.last;
            target['broker_client_id'] = 'ZD102';
            target['status'] = 'CONNECTED';
            target['is_connected'] = true;
            target['is_token_expired'] = false;
            target['last_authenticated_at'] = '2026-12-03T10:15:00Z';
            target['profile'] = <String, dynamic>{
              'user_id': 'ZD102',
              'user_name': 'Neha Rao',
              'email': 'neha@example.com',
              'exchanges': <String>['NSE', 'NFO'],
            };
            return _json(target);
          }
          if (path.endsWith('/brokers/accounts/2/sync/') &&
              request.method == 'POST') {
            accountsPayload.last['last_sync_status'] = 'OK';
            accountsPayload.last['last_sync_at'] = '2026-12-03T10:20:00Z';
            return _json(<String, dynamic>{
              'account_id': 2,
              'broker_code': 'ZERODHA',
              'broker_name': 'Zerodha Kite Connect',
              'client_id': 'ZD102',
              'available_cash': 125000.0,
              'total_balance': 125000.0,
              'holdings_count': 3,
              'positions_count': 1,
              'synced_at': '2026-12-03T10:20:00Z',
            });
          }
          final deleteMatch = RegExp(r'/brokers/accounts/([^/]+)/$')
              .firstMatch(path);
          if (deleteMatch != null && request.method == 'DELETE') {
            final accountId = deleteMatch.group(1)!;
            for (final acc in accountsPayload) {
              if ('${acc['id']}' == accountId) {
                acc['status'] = 'DISCONNECTED';
                acc['is_connected'] = false;
              }
            }
            return _json(<String, dynamic>{'detail': 'Disconnected'});
          }
          return _json(<String, dynamic>{}, statusCode: 404);
        });

        final brokerRepo = ApiBrokerConnectionRepository(
          apiClient: apiClient,
          clock: () => DateTime(2026, 12, 3, 10, 15),
        );
        final launcher = _FakeBrokerAuthLauncher();
        addTearDown(brokerRepo.dispose);
        addTearDown(launcher.dispose);

        await brokerRepo.refresh();
        var continued = false;

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                child: BrokerConnectionsSection(
                  onDashboard: () => continued = true,
                  brokerRepository: brokerRepo,
                  authLauncher: launcher,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Assigned Execution IP'), findsOneWidget);
        expect(find.text('192.***.***.10'), findsOneWidget);
        expect(find.text('192.0.2.10'), findsNothing);
        expect(find.text('Copy IP'), findsOneWidget);

        // Expired account shows Reconnect Required, masked API key, and Reconnect action
        expect(find.text('Reconnect Required'), findsOneWidget);
        expect(find.textContaining('kit****101'), findsOneWidget);
        expect(find.text('Reconnect'), findsOneWidget);

        // 1. Reconnect expired account via ZerodhaSetupScreen + deep-link callback
        await tester.tap(find.text('Reconnect'));
        await tester.pumpAndSettle();
        expect(find.text('Zerodha Kite Connect Setup'), findsOneWidget);
        expect(find.text('Step 1 — Create Kite Connect App'), findsOneWidget);
        expect(find.text('Step 2 — Configure Callback URL'), findsOneWidget);
        expect(
          find.text(
            'https://api.wiseinvestor.in/api/v1/brokers/zerodha/callback/',
          ),
          findsOneWidget,
        );
        expect(find.text('Saved Kite Connect Credentials'), findsOneWidget);

        // Reconnect Zerodha button is enabled because credentials already exist
        await tester.ensureVisible(find.text('Reconnect Zerodha'));
        await tester.tap(find.text('Reconnect Zerodha'));
        await tester.pumpAndSettle();
        expect(reconnectCalls, 1);
        expect(
          launcher.launchedUrls.last,
          contains('https://kite.zerodha.com/connect/login'),
        );
        // Repeated tap cannot trigger duplicate handshake
        expect(find.text('Authorization in Progress'), findsOneWidget);

        launcher.emitCallbackUri(
          Uri.parse(
            'wiseinvestor://broker-callback?request_token=reauth-token&state=oauth-state-1&broker_code=ZERODHA',
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Aarav Mehta'), findsOneWidget);

        // Return to BrokerConnectionsSection
        await tester.pageBack();
        await tester.pumpAndSettle();
        expect(
          find.textContaining('reconnected via backend authorization'),
          findsOneWidget,
        );

        // 2. Add second Zerodha account -> requires saving credentials first
        await tester.ensureVisible(find.text('Connect Broker'));
        await tester.tap(find.text('Connect Broker'));
        await tester.pumpAndSettle();
        expect(find.text('Zerodha Kite Connect Setup'), findsNothing);
        final addZerodha = find.text('Add Account');
        await tester.ensureVisible(addZerodha);
        await tester.tap(addZerodha);
        await tester.pumpAndSettle();
        expect(find.text('Zerodha Kite Connect Setup'), findsOneWidget);
        expect(find.text('Save Credentials'), findsOneWidget);

        // API Secret is obscured by default and supports show/hide toggle
        final apiKeyFieldFinder = find.ancestor(
          of: find.text('API Key'),
          matching: find.byType(AppTextField),
        );
        final apiSecretFieldFinder = find.ancestor(
          of: find.text('API Secret'),
          matching: find.byType(AppPasswordTextField),
        );
        final secretEditableFinder = find.descendant(
          of: apiSecretFieldFinder,
          matching: find.byType(EditableText),
        );
        expect(
          tester.widget<EditableText>(secretEditableFinder).obscureText,
          isTrue,
        );
        await tester.ensureVisible(find.byTooltip('Show password'));
        await tester.tap(find.byTooltip('Show password'));
        await tester.pumpAndSettle();
        expect(
          tester.widget<EditableText>(secretEditableFinder).obscureText,
          isFalse,
        );
        await tester.tap(find.byTooltip('Hide password'));
        await tester.pumpAndSettle();

        // Validation blocks blank submit
        await Scrollable.ensureVisible(
          tester.element(find.text('Save Credentials')),
          alignment: 0.5,
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text('Save Credentials'));
        await tester.pumpAndSettle();
        expect(find.text('API Key is required.'), findsOneWidget);
        expect(find.text('API Secret is required.'), findsOneWidget);

        // Save valid credentials (API key & secret)
        await Scrollable.ensureVisible(
          tester.element(apiKeyFieldFinder),
          alignment: 0.5,
        );
        await tester.pumpAndSettle();
        await tester.enterText(
          find.descendant(
            of: apiKeyFieldFinder,
            matching: find.byType(TextFormField),
          ),
          'kitekey_user_202',
        );
        await Scrollable.ensureVisible(
          tester.element(apiSecretFieldFinder),
          alignment: 0.5,
        );
        await tester.pumpAndSettle();
        await tester.enterText(
          find.descendant(
            of: apiSecretFieldFinder,
            matching: find.byType(TextFormField),
          ),
          'secret_user_202',
        );
        await Scrollable.ensureVisible(
          tester.element(find.text('Save Credentials')),
          alignment: 0.5,
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text('Save Credentials'));
        await tester.pumpAndSettle();

        expect(savedCredentialPayloads.single['api_key'], 'kitekey_user_202');
        expect(savedCredentialPayloads.single['api_secret'], 'secret_user_202');
        // Secret cleared immediately and never rendered in UI
        expect(
          tester.widget<EditableText>(secretEditableFinder).controller.text,
          isEmpty,
        );
        expect(find.textContaining('secret_user_202'), findsNothing);
        expect(find.textContaining('kit****202'), findsWidgets);

        // Initiate OAuth for second account
        await Scrollable.ensureVisible(
          tester.element(find.text('Connect Zerodha')),
          alignment: 0.5,
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text('Connect Zerodha'));
        await tester.pumpAndSettle();
        expect(connectCalls, 1);

        // Cancellation keeps setup open with honest error
        launcher.emitCallbackUri(
          Uri.parse(
            'wiseinvestor://broker-callback?status=cancelled&state=oauth-state-2',
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Zerodha Setup Notice'), findsOneWidget);
        expect(find.textContaining('cancelled'), findsWidgets);

        // Backend duplicate rejection
        failCallbackWithDuplicate = true;
        launcher.emitCallbackUri(
          Uri.parse(
            'wiseinvestor://broker-callback?request_token=dup-token&state=oauth-state-2',
          ),
        );
        await tester.pumpAndSettle();
        expect(find.textContaining('already linked'), findsWidgets);

        // Valid callback succeeds -> Step 5 Connected Account shows profile & Sync Now
        failCallbackWithDuplicate = false;
        launcher.emitCallbackUri(
          Uri.parse(
            'wiseinvestor://broker-callback?request_token=good-token&state=oauth-state-2&broker_code=ZERODHA',
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Neha Rao'), findsOneWidget);
        expect(find.text('ZD102'), findsOneWidget);

        // Sync portfolio from Step 5
        await tester.ensureVisible(find.text('Sync Now'));
        await tester.tap(find.text('Sync Now'));
        await tester.pumpAndSettle();
        expect(
          find.textContaining('3 holding(s), 1 position(s)'),
          findsOneWidget,
        );

        // Return to BrokerConnectionsSection -> shows both accounts & never leaks secrets
        await tester.ensureVisible(find.text('Continue to Dashboard'));
        await tester.tap(find.text('Continue to Dashboard'));
        await tester.pumpAndSettle();
        expect(continued, isTrue);

        expect(find.text('Connected Broker Accounts (2)'), findsOneWidget);
        expect(find.textContaining('Client ID: ZD101'), findsOneWidget);
        expect(find.textContaining('Client ID: ZD102'), findsOneWidget);
        expect(find.textContaining('Demo Margin'), findsNothing);
        expect(find.text('Simulated Only'), findsNothing);
        expect(find.textContaining('secret_user_202'), findsNothing);

        // 3. Disconnect newly linked account (top of list) with confirmation
        await Scrollable.ensureVisible(
          tester.element(find.text('Disconnect').first),
          alignment: 0.5,
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text('Disconnect').first);
        await tester.pumpAndSettle();
        expect(find.text('Disconnect Broker Account'), findsOneWidget);
        await tester.tap(find.text('Disconnect Account'));
        await tester.pumpAndSettle();

        expect(
          brokerRepo.accounts.firstWhere((a) => a.id == '2').status,
          BrokerAccountStatus.disconnected,
        );
        expect(
          brokerRepo.accounts.firstWhere((a) => a.id == '1').status,
          BrokerAccountStatus.connected,
        );
      },
    );

    test('ApiBrokerConnectionRepository fetches Zerodha setup and saves/replaces per-user credentials with X-Organization-ID', () async {
      final recordedHeaders = <String, String?>{};
      final recordedPaths = <String>[];
      final apiClient = _mockApiClient((request) async {
        recordedPaths.add('${request.method} ${request.url.path}');
        recordedHeaders['${request.method} ${request.url.path}'] =
            request.headers['X-Organization-ID'];
        if (request.url.path.endsWith('/brokers/zerodha/setup/')) {
          return _json(<String, dynamic>{
            'callback_url':
                'https://api.wiseinvestor.in/api/v1/brokers/zerodha/callback/',
            'callback_url_configured': true,
            'developer_portal_url': 'https://developers.kite.trade/',
            'docs_url': 'https://kite.trade/docs/connect/v3/',
            'accounts': const <dynamic>[],
          });
        }
        if (request.url.path.endsWith('/brokers/zerodha/credentials/') &&
            request.method == 'POST') {
          return _json(<String, dynamic>{
            'callback_url':
                'https://api.wiseinvestor.in/api/v1/brokers/zerodha/callback/',
            'account': <String, dynamic>{
              'id': 55,
              'broker': <String, dynamic>{
                'broker_code': 'ZERODHA',
                'broker_name': 'Zerodha Kite Connect',
              },
              'account_alias': 'Main Kite',
              'broker_client_id': 'PENDING-55',
              'status': 'PENDING',
              'has_credentials': true,
              'masked_api_key': 'kit****555',
              'credential_version': 1,
            },
          }, statusCode: 201);
        }
        if (request.url.path.endsWith('/brokers/accounts/55/credentials/') &&
            request.method == 'PUT') {
          return _json(<String, dynamic>{
            'callback_url':
                'https://api.wiseinvestor.in/api/v1/brokers/zerodha/callback/',
            'account': <String, dynamic>{
              'id': 55,
              'broker': <String, dynamic>{
                'broker_code': 'ZERODHA',
                'broker_name': 'Zerodha Kite Connect',
              },
              'account_alias': 'Main Kite',
              'broker_client_id': 'PENDING-55',
              'status': 'PENDING',
              'has_credentials': true,
              'masked_api_key': 'new****999',
              'credential_version': 2,
            },
          });
        }
        if (request.url.path.endsWith('/brokers/limits/')) {
          return _json(<String, dynamic>{
            'max_accounts': 3,
            'used_accounts': 1,
            'remaining_accounts': 2,
            'can_connect': true,
            'source': 'DEFAULT',
          });
        }
        return _json(<String, dynamic>{}, statusCode: 404);
      });

      final repo = ApiBrokerConnectionRepository(
        apiClient: apiClient,
        organizationId: 77,
      );
      addTearDown(repo.dispose);

      final setup = await repo.fetchZerodhaSetup();
      expect(setup.callbackUrlConfigured, isTrue);
      expect(
        setup.callbackUrl,
        'https://api.wiseinvestor.in/api/v1/brokers/zerodha/callback/',
      );
      expect(recordedHeaders['GET /api/v1/brokers/zerodha/setup/'], '77');

      final created = await repo.saveZerodhaCredentials(
        accountAlias: 'Main Kite',
        apiKey: 'kite_key_123555',
        apiSecret: 'kite_secret_123555',
      );
      expect(created.account.id, '55');
      expect(created.account.hasCredentials, isTrue);
      expect(created.account.maskedApiKey, 'kit****555');
      expect(created.account.credentialVersion, 1);
      expect(created.account.isConfiguredPendingLogin, isTrue);
      expect(
        recordedHeaders['POST /api/v1/brokers/zerodha/credentials/'],
        '77',
      );

      final replaced = await repo.saveZerodhaCredentials(
        accountId: '55',
        apiKey: 'new_key_999',
        apiSecret: 'new_secret_999',
      );
      expect(replaced.account.credentialVersion, 2);
      expect(replaced.account.maskedApiKey, 'new****999');
      expect(
        recordedPaths,
        contains('PUT /api/v1/brokers/accounts/55/credentials/'),
      );
    });

    testWidgets(
      'BrokerStatusCard renders disconnected, credentials-saved, connected, and reconnect-required states',
      (WidgetTester tester) async {
        var mode = 'disconnected';
        final apiClient = _mockApiClient((request) async {
          final path = request.url.path;
          if (path.endsWith('/brokers/')) {
            return _json(<Map<String, dynamic>>[
              <String, dynamic>{
                'broker_code': 'ZERODHA',
                'broker_name': 'Zerodha Kite Connect',
                'is_active': true,
                'adapter_ready': true,
                'is_configured': true,
                'is_available_for_connection': true,
                'supports_orders': false,
                'supports_funds': true,
                'supports_holdings': true,
                'supports_positions': true,
              },
            ]);
          }
          if (path.endsWith('/brokers/limits/')) {
            return _json(<String, dynamic>{
              'max_accounts': 2,
              'used_accounts': mode == 'disconnected' ? 0 : 1,
              'remaining_accounts': mode == 'disconnected' ? 2 : 1,
              'can_connect': true,
              'source': 'DEFAULT',
            });
          }
          if (path.endsWith('/brokers/accounts/')) {
            if (mode == 'disconnected') {
              return _json(const <dynamic>[]);
            }
            return _json(<Map<String, dynamic>>[
              <String, dynamic>{
                'id': 88,
                'broker': <String, dynamic>{
                  'broker_code': 'ZERODHA',
                  'broker_name': 'Zerodha Kite Connect',
                  'supports_orders': false,
                },
                'account_alias': 'Portfolio Sync',
                'broker_client_id': mode == 'pending' ? 'PENDING-88' : 'ZD088',
                'status': switch (mode) {
                  'pending' => 'PENDING',
                  'reconnect' => 'RECONNECT_REQUIRED',
                  _ => 'CONNECTED',
                },
                'is_connected': mode == 'connected',
                'is_primary': true,
                'has_credentials': true,
                'masked_api_key': 'kit****088',
                'credential_version': 1,
                'last_sync_status': mode == 'connected' ? 'OK' : 'NEVER',
                'last_sync_at': '2026-12-03T11:00:00Z',
                'capabilities': <String, dynamic>{
                  'orders': false,
                  'funds': true,
                  'holdings': true,
                  'positions': true,
                },
              },
            ]);
          }
          return _json(<String, dynamic>{}, statusCode: 404);
        });

        final repo = ApiBrokerConnectionRepository(apiClient: apiClient);
        addTearDown(repo.dispose);
        await repo.refresh();

        var openedBrokerChoices = false;
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: BrokerStatusCard(
                compactWhenConnected: true,
                brokerRepository: repo,
                onOpenBrokers: () => openedBrokerChoices = true,
                onOpenPortfolio: () {},
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Not Connected'), findsOneWidget);
        expect(find.text('Connect Zerodha'), findsNothing);
        expect(find.text('Connect Broker'), findsOneWidget);
        await tester.tap(find.text('Connect Broker'));
        expect(openedBrokerChoices, isTrue);

        mode = 'pending';
        await repo.refresh();
        await tester.pumpAndSettle();
        expect(find.text('Credentials Saved'), findsOneWidget);
        expect(find.text('Complete Login'), findsOneWidget);

        mode = 'connected';
        await repo.refresh();
        await tester.pumpAndSettle();
        final chip = find.byKey(const ValueKey('broker-status-chip'));
        expect(chip, findsOneWidget);
        expect(
          find.textContaining('Verified account required'),
          findsOneWidget,
        );
        expect(find.text('Sync Portfolio'), findsNothing);
        await tester.tap(chip);
        await tester.pumpAndSettle();
        expect(find.text('Connected'), findsOneWidget);
        expect(find.text('Verified account required'), findsOneWidget);
        expect(find.text('Sync Portfolio'), findsOneWidget);
        expect(find.text('Open Portfolio'), findsOneWidget);
        expect(find.text('Manage Setup'), findsOneWidget);

        mode = 'reconnect';
        await repo.refresh();
        await tester.pumpAndSettle();
        expect(find.text('Reconnect Required'), findsOneWidget);
        expect(find.text('Reconnect Zerodha'), findsOneWidget);
      },
    );
  });

  group('Production Account Selection & Portfolio States', () {
    testWidgets(
      'BrokerAccountSelectorCard handles 0, 1 (no demo margin), and 2+ production accounts',
      (WidgetTester tester) async {
        final single = ConnectedBrokerAccount(
          id: '10',
          brokerCode: 'ZERODHA',
          brokerName: 'Zerodha Kite Connect',
          accountAlias: 'Main',
          brokerClientId: 'ZD777',
          status: BrokerAccountStatus.connected,
          lastAuthenticatedAt: DateTime(2026, 12, 3, 9, 0),
          lastSyncAt: DateTime(2026, 12, 3, 9, 0),
          isSimulated: false,
        );
        final second = ConnectedBrokerAccount(
          id: '11',
          brokerCode: 'ZERODHA',
          brokerName: 'Zerodha Kite Connect',
          accountAlias: 'Options',
          brokerClientId: 'ZD888',
          status: BrokerAccountStatus.connected,
          lastAuthenticatedAt: DateTime(2026, 12, 3, 9, 5),
          lastSyncAt: DateTime(2026, 12, 3, 9, 5),
          isSimulated: false,
        );
        String? selectedMultiId;

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                child: Column(
                  children: [
                    BrokerAccountSelectorCard(
                      selectionState: BrokerAccountSelectionHelper.reconcile(
                        allAccounts: const <ConnectedBrokerAccount>[],
                        currentSelectedId: null,
                        hasExplicitSelection: false,
                      ),
                      onAccountSelected: (_) {},
                      onConnectOrManageBroker: () {},
                    ),
                    BrokerAccountSelectorCard(
                      selectionState: BrokerAccountSelectionHelper.reconcile(
                        allAccounts: <ConnectedBrokerAccount>[single],
                        currentSelectedId: null,
                        hasExplicitSelection: false,
                      ),
                      onAccountSelected: (_) {},
                      onConnectOrManageBroker: () {},
                    ),
                    BrokerAccountSelectorCard(
                      selectionState: BrokerAccountSelectionHelper.reconcile(
                        allAccounts: <ConnectedBrokerAccount>[single, second],
                        currentSelectedId: null,
                        hasExplicitSelection: false,
                      ),
                      onAccountSelected: (id) => selectedMultiId = id,
                      onConnectOrManageBroker: () {},
                    ),
                  ],
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Connect Broker'), findsOneWidget);
        expect(find.text('Preselected'), findsOneWidget);
        expect(find.text('Preselected (Demo)'), findsNothing);
        expect(find.textContaining('Demo Margin'), findsNothing);
        expect(find.textContaining('ZD777'), findsWidgets);
        expect(find.text('2 Accounts'), findsOneWidget);
        expect(find.text('Choose an execution broker account'), findsOneWidget);

        await tester.ensureVisible(
          find.text('Choose an execution broker account'),
        );
        await tester.pumpAndSettle();
        await tester.tap(
          find.text('Choose an execution broker account'),
          warnIfMissed: false,
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text(second.displayLabel).last);
        await tester.pumpAndSettle();
        expect(selectedMultiId, '11');
      },
    );

    testWidgets(
      'BrokerPortfolioWorkspace renders loading, real holdings, unavailable funds "—", error+retry, and empty state without fake ₹0.00',
      (WidgetTester tester) async {
        final account = ConnectedBrokerAccount(
          id: '21',
          brokerCode: 'ZERODHA',
          brokerName: 'Zerodha Kite Connect',
          accountAlias: 'Primary',
          brokerClientId: 'ZD9001',
          status: BrokerAccountStatus.connected,
          lastAuthenticatedAt: DateTime(2026, 12, 3, 9, 0),
          lastSyncAt: DateTime(2026, 12, 3, 9, 0),
          isSimulated: false,
        );
        final brokerRepo = EmptyBrokerConnectionRepository();
        addTearDown(brokerRepo.dispose);

        // 0 accounts -> empty state, no fake holdings
        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                child: BrokerPortfolioWorkspace(
                  brokerRepository: brokerRepo,
                  portfolioRepository: EmptyBrokerPortfolioRepository(),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('No Broker Account Connected'), findsOneWidget);
        expect(find.text('RELIANCE'), findsNothing);

        // Now test loading -> error -> retry -> unavailable funds ('—')
        var completer = Completer<BrokerAccountPortfolioSnapshot>();
        final customBrokerRepo = _StaticProductionBrokerRepo(
          <ConnectedBrokerAccount>[account],
        );
        addTearDown(customBrokerRepo.dispose);
        final portfolioRepo = _ControlledPortfolioRepository(
          handler: (_) => completer.future,
        );

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                child: BrokerPortfolioWorkspace(
                  brokerRepository: customBrokerRepo,
                  portfolioRepository: portfolioRepo,
                ),
              ),
            ),
          ),
        );
        await tester.pump();
        expect(
          find.textContaining('Loading broker holdings, positions, and funds'),
          findsOneWidget,
        );

        completer.completeError(Exception('Backend timeout'));
        await tester.pumpAndSettle();
        expect(find.text('Unable to Load Broker Portfolio'), findsOneWidget);
        expect(find.text('Retry'), findsOneWidget);

        // Retry succeeds with genuine holdings and unavailable funds -> shows '—', NOT '₹0.00'
        completer = Completer<BrokerAccountPortfolioSnapshot>();
        await tester.ensureVisible(find.text('Retry'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Retry'));
        await tester.pump();
        completer.complete(
          BrokerAccountPortfolioSnapshot(
            account: account,
            holdings: <BrokerHoldingItem>[
              const BrokerHoldingItem(
                id: 'H1',
                brokerAccountId: '21',
                brokerCode: 'ZERODHA',
                tradingSymbol: 'RELIANCE',
                instrumentName: 'Reliance Industries Ltd.',
                exchangeCode: 'NSE',
                quantity: 5,
                averagePrice: 2800.00,
                currentPrice: 2950.00,
                isSimulated: false,
              ),
            ],
            positions: const <BrokerPositionItem>[],
            funds: BrokerFundsSummary(
              brokerAccountId: '21',
              brokerCode: 'ZERODHA',
              brokerName: 'Zerodha Kite Connect',
              accountLabel: account.displayLabel,
              availableBalance: 0.0,
              usedMargin: 0.0,
              availableMargin: 0.0,
              collateral: 0.0,
              lastSyncedAt: DateTime(2026, 12, 3, 10, 0),
              hasData: false,
              isSimulated: false,
            ),
            lastSyncedAt: DateTime(2026, 12, 3, 10, 0),
            isSimulated: false,
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('RELIANCE'), findsOneWidget);
        expect(find.text('Simulated portfolio data'), findsNothing);
        expect(find.text('Funds & Margin (Demo)'), findsNothing);
        expect(
          find.descendant(
            of: find.byType(BrokerFundsSummaryCard),
            matching: find.text('₹0.00'),
          ),
          findsNothing,
        );
        expect(
          find.descendant(
            of: find.byType(BrokerFundsSummaryCard),
            matching: find.text('—'),
          ),
          findsNWidgets(5),
        );
      },
    );
  });

  group('Production Recommendation Execution & Dashboard Zero-Fake-Data', () {
    for (final variant in ['ZERODHA', 'SHOONYA', 'refresh']) {
      final changedDuringReview = variant == 'refresh';
      final brokerCode = changedDuringReview ? 'ZERODHA' : variant;
      testWidgets(
        changedDuringReview
            ? 'Refreshing order review blocks a stale confirmation'
            : '$brokerCode: RecommendationDetailScreen executes via backend and OrdersAndActivityWorkspace shows real orders & empty ledger notice',
        (WidgetTester tester) async {
          final detailGate = Completer<void>();
          final shoonya = brokerCode == 'SHOONYA';
          final brokerName = shoonya ? 'Shoonya' : 'Zerodha Kite Connect';
          var submissions = 0;
          final apiClient = _mockApiClient((request) async {
            if (request.url.path.endsWith('/brokers/')) {
              return _json(<Map<String, dynamic>>[
                <String, dynamic>{
                  'broker_code': brokerCode,
                  'broker_name': brokerName,
                  'is_active': true,
                  'adapter_ready': true,
                },
              ]);
            }
            if (request.url.path.endsWith('/brokers/accounts/')) {
              return _json(<Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 30,
                  'broker': <String, dynamic>{
                    'id': 1,
                    'broker_code': brokerCode,
                    'broker_name': brokerName,
                    'is_active': true,
                  },
                  'account_alias': 'Main Desk',
                  'broker_client_id': 'ZD300',
                  'is_connected': true,
                  'supports_orders': true,
                  'is_token_expired': false,
                  'last_authenticated_at': '2026-12-03T09:00:00Z',
                  'last_sync_at': '2026-12-03T09:00:00Z',
                },
              ]);
            }
            if (request.url.path.endsWith('/recommendations/99/')) {
              if (changedDuringReview) await detailGate.future;
              return _json(<String, dynamic>{
                'id': 99,
                'version': changedDuringReview ? 2 : 1,
                'recommendation_code': 'REC-99',
                'title': 'TCS Breakout Idea',
                'description': 'Equity positional setup',
                'rationale': 'Strong momentum',
                'strategy_type': 'BULLISH',
                'category': 'EQUITY',
                'underlying_symbol': 'TCS',
                'exchange_code': 'NSE',
                'risk_level': 'LOW',
                'validity': 'POSITIONAL',
                'status': 'ACTIVE',
                'published_at': '2026-12-03T09:15:00Z',
                'legs': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'leg_number': 1,
                    'trading_symbol': 'TCS',
                    'exchange_code': 'NSE',
                    'transaction_type': 'BUY',
                    'product_type': 'CNC',
                    'quantity_type': 'UNITS',
                    'quantity_value': 10,
                    'order_type': shoonya ? 'MARKET' : 'LIMIT',
                    'entry_price_min': changedDuringReview
                        ? '4100.00'
                        : '4080.00',
                    'entry_price_max': '4120.00',
                    'recommended_quantity': 10,
                  },
                ],
              });
            }
            if (request.url.path.endsWith('/recommendations/99/execute/') &&
                request.method == 'POST') {
              submissions += 1;
              final body = jsonDecode(request.body) as Map<String, dynamic>;
              expect(body['user_broker_account_id'], 30);
              if (!changedDuringReview)
                expect(body['recommendation_version'], 1);
              if (shoonya) {
                expect(body['leg_overrides'], [
                  {
                    'leg_number': 1,
                    'order_type': 'LIMIT',
                    'limit_price': '4100.25',
                  },
                ]);
                expect(body.containsKey('order_session'), isFalse);
              } else {
                expect(body.containsKey('leg_overrides'), isFalse);
              }
              return _json(<String, dynamic>{
                'id': 501,
                'execution_code': 'EXEC-501',
                'strategy_name': 'TCS Breakout Idea',
                'underlying_symbol': 'TCS',
                'status': 'SUBMITTED',
                'legs': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'leg_number': 1,
                    'trading_symbol': 'TCS',
                    'exchange_code': 'NSE',
                    'transaction_type': 'BUY',
                    'order_type': 'LIMIT',
                    'product_type': 'CNC',
                    'requested_quantity': 10,
                    'filled_quantity': 10,
                    'average_fill_price': shoonya ? '4100.25' : '4080.00',
                    'status': 'FILLED',
                    'linked_order_id': '801',
                  },
                  <String, dynamic>{
                    'leg_number': 2,
                    'trading_symbol': 'RELIANCE',
                    'requested_quantity': 1,
                    'execution_status': 'FAILED',
                    'remarks':
                        'Markets are closed right now. '
                        '[Read more.](https://example.test/help)',
                  },
                  <String, dynamic>{
                    'leg_number': 3,
                    'trading_symbol': 'INFY',
                    'requested_quantity': 1,
                    'execution_status': 'FAILED',
                    'remarks': '   ',
                  },
                ],
              }, statusCode: 201);
            }
            if (request.url.path.endsWith('/orders/')) {
              return _json(<Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 801,
                  'broker_order_id': 'ORD-801',
                  'trading_symbol': 'TCS',
                  'exchange_code': 'NSE',
                  'transaction_type': 'BUY',
                  'order_type': 'LIMIT',
                  'product_type': 'CNC',
                  'quantity': 10,
                  'filled_quantity': 10,
                  'average_price': shoonya ? '4100.25' : '4080.00',
                  'status': 'EXECUTED',
                  'created_at': '2026-12-03T10:15:00Z',
                  'updated_at': '2026-12-03T10:15:02Z',
                },
              ]);
            }
            if (request.url.path.endsWith('/executions/')) {
              return _json(<Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 501,
                  'execution_code': 'EXEC-501',
                  'strategy_name': 'TCS Breakout Idea',
                  'underlying_symbol': 'TCS',
                  'status': 'SUBMITTED',
                  'legs': <Map<String, dynamic>>[],
                },
              ]);
            }
            return _json(<String, dynamic>{}, statusCode: 404);
          });

          final brokerRepo = ApiBrokerConnectionRepository(
            apiClient: apiClient,
          );
          final recRepo = ApiRecommendationRepository(apiClient: apiClient);
          final orderRepo = ApiOrderRepository(apiClient: apiClient);
          addTearDown(brokerRepo.dispose);
          addTearDown(recRepo.dispose);
          addTearDown(orderRepo.dispose);

          await brokerRepo.refresh();

          final safeRec = WiseRecommendation(
            id: 99,
            recommendationCode: 'REC-99',
            title: 'TCS Breakout Idea',
            description: 'Equity positional setup',
            rationale: 'Strong momentum',
            strategyType: RecommendationStrategyType.bullish,
            category: RecommendationCategory.equity,
            underlyingSymbol: 'TCS',
            exchangeCode: 'NSE',
            riskLevel: RecommendationRiskLevel.low,
            validity: RecommendationValidity.positional,
            status: RecommendationStatus.active,
            publishedAt: DateTime(2026, 12, 3, 9, 15),
            legs: const <RecommendationLegModel>[
              RecommendationLegModel(
                legNumber: 1,
                tradingSymbol: 'TCS',
                instrumentName: 'Tata Consultancy Services Ltd.',
                exchangeCode: 'NSE',
                transactionType: 'BUY',
                productType: 'CNC',
                quantityType: 'UNITS',
                recommendedQuantity: 10,
                entryPriceMin: 4080,
                entryPriceMax: 4120,
                targetPrice: 4350,
                stopLossPrice: 3950,
              ),
            ],
            isSimulatedDemo: false,
          );

          await tester.pumpWidget(
            MaterialApp(
              theme: UserTheme.light,
              home: RecommendationDetailScreen(
                recommendation: safeRec,
                recommendationRepository: recRepo,
                brokerRepository: brokerRepo,
                orderRepository: orderRepo,
              ),
            ),
          );
          if (changedDuringReview) {
            await tester.pump(const Duration(milliseconds: 350));
          } else {
            await tester.pumpAndSettle();
          }

          expect(
            find.text('DEMO RESEARCH SAMPLE — NOT LIVE ADVISORY'),
            findsNothing,
          );
          expect(find.text('Place All'), findsOneWidget);
          expect(find.text('Close'), findsOneWidget);
          expect(find.text('Preselected'), findsOneWidget);
          expect(orderRepo.strategyExecutions, isEmpty);

          await tester.ensureVisible(find.text('Place All'));
          await tester.tap(find.text('Place All'));
          if (changedDuringReview) {
            await tester.pump(const Duration(milliseconds: 350));
            expect(find.text('Buy limit per share (maximum)'), findsOneWidget);
            detailGate.complete();
            await tester.pumpAndSettle();
            await tester.tap(find.text('Confirm & Place All'));
            await tester.pumpAndSettle();
            expect(submissions, 0);
            expect(
              find.text(
                'Recommendation changed. Review the updated order before confirming.',
              ),
              findsOneWidget,
            );
            return;
          }
          await tester.pumpAndSettle();
          if (shoonya) {
            final price = find.byKey(const ValueKey('shoonya-limit-price-1'));
            final confirm = find.text('Confirm & Place Limit Orders');
            expect(price, findsOneWidget);
            await tester.tap(confirm);
            await tester.pumpAndSettle();
            expect(submissions, 0);
            await tester.ensureVisible(price);
            await tester.enterText(price, '0');
            await tester.tap(confirm);
            await tester.pumpAndSettle();
            expect(submissions, 0);
            await tester.enterText(price, '4100.25');
            await tester.pumpAndSettle();
            await tester.tap(confirm);
          } else {
            expect(find.text('Buy limit per share (maximum)'), findsOneWidget);
            expect(
              find.text('Order value at limit before fees'),
              findsOneWidget,
            );
            await tester.tap(find.text('Confirm & Place All'));
          }
          await tester.pumpAndSettle();
          expect(submissions, 1);

          expect(find.textContaining('EXEC-501'), findsOneWidget);
          expect(find.textContaining('Leg #1: TCS'), findsWidgets);
          expect(find.text('Filled'), findsWidgets);
          expect(find.text('Markets are closed right now.'), findsOneWidget);
          expect(find.textContaining('example.test/help'), findsNothing);
          expect(
            find.text(
              'No rejection reason was provided. Check My Trades for updates.',
            ),
            findsOneWidget,
          );

          await tester.pumpWidget(
            MaterialApp(
              key: UniqueKey(),
              theme: UserTheme.light,
              home: Scaffold(
                body: SingleChildScrollView(
                  child: OrdersAndActivityWorkspace(orderRepository: orderRepo),
                ),
              ),
            ),
          );
          await tester.pumpAndSettle();

          expect(find.text('Broker Orders (1)'), findsOneWidget);
          expect(find.text('Recommendation Executions (1)'), findsOneWidget);
          await tester.tap(find.byType(ExpansionTile).first);
          await tester.pumpAndSettle();
          expect(find.text('Reconcile Status'), findsOneWidget);
          expect(find.text('Simulated Orders Only'), findsNothing);
        },
      );
    }

    testWidgets(
      'Production UserHomeScreen shows "—" and honest empty states instead of fabricated ₹11,00,000 or ₹0.00 values',
      (WidgetTester tester) async {
        final apiClient = _mockApiClient((request) async {
          if (request.url.path.endsWith('/portfolio/')) {
            return _json(<String, dynamic>{
              'invested_value': '0.00',
              'current_value': '0.00',
              'holdings_count': 0,
              'positions_count': 0,
              'connected_broker_count': 0,
            });
          }
          return _json(const <dynamic>[]);
        });
        final dashboardRepo = ApiUserDashboardRepository(apiClient: apiClient);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'production',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              apiClient: apiClient,
              repository: dashboardRepo,
              clock: () => DateTime(2026, 12, 3, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Portfolio Overview'), findsOneWidget);
        expect(find.text('—'), findsWidgets);
        expect(find.text('₹11,00,000.00'), findsNothing);
        expect(find.text('₹12,65,000.00'), findsNothing);
        expect(find.text('₹0.00'), findsNothing);
        expect(find.text('Demo Data'), findsNothing);
        expect(find.text('Demo Quotes'), findsNothing);
      },
    );
  });

  group('Production Lifecycle, Metadata, Limits & Organization Scoping', () {
    testWidgets(
      'propagates X-Organization-ID, validates dynamic setup_fields, renders 5 statuses, syncs, renames, promotes primary, views activity, and honors account limits',
      (WidgetTester tester) async {
        final seenOrgHeaders = <String?>[];
        final recordedRequests = <String>[];
        var usedAccountsCount = 3;
        final clockNow = DateTime(2026, 12, 10, 12, 0);

        final accountsPayload = <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 11,
            'organization_id': 42,
            'broker': <String, dynamic>{
              'id': 1,
              'broker_code': 'TEST_OAUTH',
              'broker_name': 'Sandbox OAuth Broker',
              'is_active': true,
            },
            'account_alias': 'Primary Desk',
            'broker_client_id': 'MK-11',
            'status': 'CONNECTED',
            'is_connected': true,
            'is_primary': true,
            'sync_enabled': true,
            'last_sync_status': 'NEVER',
            'token_expiry': '2026-12-10T13:00:00Z',
            'last_authenticated_at': '2026-12-10T09:00:00Z',
            'last_sync_at': '2026-12-10T09:00:00Z',
          },
          <String, dynamic>{
            'id': 12,
            'organization_id': 42,
            'broker': <String, dynamic>{
              'id': 1,
              'broker_code': 'TEST_OAUTH',
              'broker_name': 'Sandbox OAuth Broker',
              'is_active': true,
            },
            'account_alias': 'Pending Desk',
            'broker_client_id': 'MK-12',
            'status': 'PENDING',
            'is_connected': false,
            'is_primary': false,
            'sync_enabled': true,
            'last_sync_status': 'NEVER',
            'last_authenticated_at': '2026-12-10T09:00:00Z',
            'last_sync_at': '2026-12-10T09:00:00Z',
          },
          <String, dynamic>{
            'id': 13,
            'organization_id': 42,
            'broker': <String, dynamic>{
              'id': 1,
              'broker_code': 'TEST_OAUTH',
              'broker_name': 'Sandbox OAuth Broker',
              'is_active': true,
            },
            'account_alias': 'Error Desk',
            'broker_client_id': 'MK-13',
            'status': 'ERROR',
            'is_connected': false,
            'is_primary': false,
            'sync_enabled': false,
            'last_sync_status': 'FAILED',
            'last_sync_error': 'Adapter rate limited',
            'last_error': 'Gateway timeout',
            'last_authenticated_at': '2026-12-10T09:00:00Z',
            'last_sync_at': '2026-12-10T09:00:00Z',
          },
          <String, dynamic>{
            'id': 14,
            'organization_id': 42,
            'broker': <String, dynamic>{
              'id': 1,
              'broker_code': 'TEST_OAUTH',
              'broker_name': 'Sandbox OAuth Broker',
              'is_active': true,
            },
            'account_alias': 'Archived Desk',
            'broker_client_id': 'MK-14',
            'status': 'DISCONNECTED',
            'is_connected': false,
            'is_primary': false,
            'sync_enabled': false,
            'last_sync_status': 'OK',
            'last_authenticated_at': '2026-12-10T09:00:00Z',
            'last_sync_at': '2026-12-10T09:00:00Z',
          },
        ];

        final apiClient = _mockApiClient((request) async {
          seenOrgHeaders.add(request.headers['X-Organization-ID']);
          recordedRequests.add('${request.method} ${request.url.path}');

          if (request.url.path.endsWith('/brokers/')) {
            return _json(<Map<String, dynamic>>[
              <String, dynamic>{
                'broker_code': 'TEST_OAUTH',
                'broker_name': 'Sandbox OAuth Broker',
                'tagline': 'Stateful sandbox broker',
                'description': 'Isolated simulation adapter',
                'connection_mode': 'OAUTH',
                'connection_mode_label': 'OAuth test',
                'docs_url': 'https://docs.wiseinvestor.local/mock',
                'supported_exchanges': <String>['NSE', 'BSE'],
                'supported_products': <String>['CNC', 'MIS'],
                'is_active': true,
                'adapter_ready': true,
                'supports_orders': true,
                'supports_quotes': true,
                'supports_funds': true,
                'supports_holdings': true,
                'supports_positions': true,
                'setup_fields': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'key': 'account_alias',
                    'label': 'Account Alias',
                    'field_type': 'text',
                    'required': false,
                    'placeholder': 'Primary Equity',
                    'help_text': 'Label shown in selectors.',
                  },
                  <String, dynamic>{
                    'key': 'broker_client_id',
                    'label': 'Required Sandbox Code',
                    'field_type': 'text',
                    'required': true,
                    'placeholder': 'MK-NEW',
                    'help_text': 'Must be provided before launch.',
                  },
                ],
              },
            ]);
          }
          if (request.url.path.endsWith('/brokers/accounts/')) {
            return _json(accountsPayload);
          }
          if (request.url.path.endsWith('/brokers/limits/')) {
            return _json(<String, dynamic>{
              'max_accounts': 3,
              'used_accounts': usedAccountsCount,
              'remaining_accounts': 3 - usedAccountsCount,
              'can_connect': usedAccountsCount < 3,
              'plan_code': 'PRO',
              'source': 'SUBSCRIPTION',
            });
          }
          if (request.url.path.endsWith('/brokers/accounts/11/sync/') &&
              request.method == 'POST') {
            return _json(<String, dynamic>{
              'account_id': 11,
              'broker_code': 'TEST_OAUTH',
              'broker_name': 'Sandbox OAuth Broker',
              'client_id': 'MK-11',
              'profile_name': 'Primary Desk',
              'funds': <String, dynamic>{
                'available_cash': 125000.0,
                'utilized_margin': 25000.0,
                'total_balance': 150000.0,
              },
              'holdings_count': 3,
              'positions_count': 1,
              'synced_at': '2026-12-10T12:05:00Z',
            });
          }
          if (request.url.path.endsWith('/brokers/accounts/11/') &&
              request.method == 'PATCH') {
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            if (body.containsKey('account_alias')) {
              accountsPayload[0]['account_alias'] = body['account_alias'];
            }
            if (body.containsKey('sync_enabled')) {
              accountsPayload[0]['sync_enabled'] = body['sync_enabled'];
            }
            return _json(accountsPayload[0]);
          }
          if (request.url.path.endsWith('/brokers/accounts/11/events/')) {
            return _json(<Map<String, dynamic>>[
              <String, dynamic>{
                'id': 1,
                'event_type': 'ACCOUNT_SYNCED',
                'event_type_label': 'Account synced',
                'detail': <String, dynamic>{'holdings_count': 3},
                'actor_email': 'investor@wiseinvestor.in',
                'created_at': '2026-12-10T12:05:00Z',
              },
            ]);
          }
          if (request.url.path.endsWith('/brokers/accounts/13/reconnect/') &&
              request.method == 'POST') {
            return _json(<String, dynamic>{
              'broker_code': 'TEST_OAUTH',
              'broker_name': 'Sandbox OAuth Broker',
              'state': 'reconnect-13',
              'authorization_url':
                  'https://sandbox.wiseinvestor.local/auth?state=reconnect-13',
            });
          }
          if (request.url.path.endsWith('/brokers/accounts/11/') &&
              request.method == 'DELETE') {
            accountsPayload[0]['status'] = 'DISCONNECTED';
            accountsPayload[0]['is_connected'] = false;
            usedAccountsCount = 2;
            return _json(accountsPayload[0]);
          }
          if (request.url.path.endsWith('/brokers/connect/') &&
              request.method == 'POST') {
            return _json(<String, dynamic>{
              'broker_code': 'TEST_OAUTH',
              'broker_name': 'Sandbox OAuth Broker',
              'state': 'new-connect-state',
              'authorization_url': 'https://sandbox.wiseinvestor.local/auth?state=new-connect-state',
            });
          }
          return _json(<String, dynamic>{}, statusCode: 404);
        });

        final brokerRepo = ApiBrokerConnectionRepository(
          apiClient: apiClient,
          clock: () => clockNow,
          organizationIdProvider: () => 42,
        );
        final launcher = _FakeBrokerAuthLauncher();
        addTearDown(brokerRepo.dispose);
        addTearDown(launcher.dispose);

        await brokerRepo.refresh();
        expect(seenOrgHeaders, everyElement('42'));

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                child: BrokerConnectionsSection(
                  brokerRepository: brokerRepo,
                  authLauncher: launcher,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Limits banner + disabled add button when 3/3 used
        expect(find.text('Broker Account Limit Reached'), findsOneWidget);
        expect(find.text('Limit Reached'), findsOneWidget);

        // Backend capability & connection-mode metadata on catalog row
        expect(find.text('OAuth test'), findsOneWidget);
        expect(find.text('Funds'), findsOneWidget);
        expect(find.text('Holdings'), findsOneWidget);
        expect(find.text('NSE • BSE'), findsOneWidget);

        // Statuses + Primary badge
        expect(find.text('Connected'), findsOneWidget);
        expect(find.text('Pending'), findsOneWidget);
        expect(find.text('Error'), findsOneWidget);
        expect(find.text('Disconnected'), findsOneWidget);
        expect(find.text('Primary'), findsOneWidget);

        // Sync Now
        await tester.ensureVisible(find.text('Sync Now'));
        await tester.tap(find.text('Sync Now'));
        await tester.pumpAndSettle();
        expect(
          find.textContaining('3 holding(s), 1 position(s)'),
          findsOneWidget,
        );

        // Rename Account via Account options menu
        await tester.ensureVisible(find.byTooltip('Account options').first);
        await tester.tap(find.byTooltip('Account options').first);
        await tester.pumpAndSettle();
        await tester.tap(find.text('Rename Account'));
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField).last, 'Swings Desk');
        await tester.tap(find.text('Save'));
        await tester.pumpAndSettle();
        expect(find.text('Swings Desk'), findsWidgets);

        // View Activity dialog
        await tester.ensureVisible(find.byTooltip('Account options').first);
        await tester.tap(find.byTooltip('Account options').first);
        await tester.pumpAndSettle();
        await tester.tap(find.text('View Activity'));
        await tester.pumpAndSettle();
        expect(find.text('Account synced'), findsOneWidget);
        await tester.tap(find.text('Close'));
        await tester.pumpAndSettle();

        // Reconnect ERROR account hits dedicated /accounts/13/reconnect/ endpoint
        await tester.ensureVisible(find.text('Reconnect').first);
        await tester.tap(find.text('Reconnect').first);
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Start Reconnect'));
        await tester.tap(find.text('Start Reconnect'));
        await tester.pumpAndSettle();
        expect(
          recordedRequests,
          contains('POST /api/v1/brokers/accounts/13/reconnect/'),
        );
        await tester.tap(find.text('Cancel'));
        await tester.pumpAndSettle();

        // Disconnect lowers quota -> enables Add Account -> dynamic setup_fields validates required field
        await tester.ensureVisible(find.text('Disconnect').first);
        await tester.tap(find.text('Disconnect').first);
        await tester.pumpAndSettle();
        await tester.tap(find.text('Disconnect Account'));
        await tester.pumpAndSettle();
        expect(find.text('Broker Account Limit Reached'), findsNothing);

        await tester.ensureVisible(find.text('Add Account'));
        await tester.tap(find.text('Add Account'));
        await tester.pumpAndSettle();
        expect(find.text('Required Sandbox Code'), findsOneWidget);
        await tester.ensureVisible(find.text('Continue to Broker Login'));
        await tester.tap(find.text('Continue to Broker Login'));
        await tester.pumpAndSettle();
        expect(find.text('Required Sandbox Code is required.'), findsOneWidget);
      },
    );

    test('parses sensitive setup_fields descriptors, scrubs sensitive defaults, and propagates X-Organization-ID across Portfolio, Dashboard, and Org switching', () async {
      final orgOne = const OrganizationSummary(
        id: 101,
        name: 'Alpha Advisory',
        slug: 'alpha-advisory',
        code: 'ALPHA',
      );
      final orgTwo = const OrganizationSummary(
        id: 202,
        name: 'Beta Advisory',
        slug: 'beta-advisory',
        code: 'BETA',
      );
      final orgController = OrganizationContextController(
        initialOrganizations: <OrganizationSummary>[orgOne, orgTwo],
        initialSelectedOrganization: orgOne,
      );
      addTearDown(orgController.dispose);

      final recordedHeadersByEndpoint = <String, List<String?>>{};
      final apiClient = _mockApiClient((request) async {
        recordedHeadersByEndpoint
            .putIfAbsent(
              '${request.method} ${request.url.path}',
              () => <String?>[],
            )
            .add(request.headers['X-Organization-ID']);

        if (request.url.path.endsWith('/brokers/')) {
          return _json(<Map<String, dynamic>>[
            <String, dynamic>{
              'broker_code': 'MOCK',
              'broker_name': 'Mock Sandbox Broker',
              'is_active': true,
              'adapter_ready': true,
              'setup_fields': <Map<String, dynamic>>[
                <String, dynamic>{
                  'key': 'account_alias',
                  'label': 'Account Alias',
                  'field_type': 'text',
                  'is_sensitive': false,
                  'default_value': 'Desk',
                },
                <String, dynamic>{
                  'key': 'api_secret',
                  'label': 'API Secret',
                  'field_type': 'password',
                  'is_sensitive': true,
                  'default_value': 'should-never-keep',
                },
                <String, dynamic>{
                  'key': 'totp_pin',
                  'label': 'TOTP / PIN',
                  'field_type': 'text',
                  'default_value': '9999',
                },
              ],
            },
          ]);
        }
        if (request.url.path.endsWith('/brokers/accounts/')) {
          return _json(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 1,
              'broker': <String, dynamic>{
                'id': 1,
                'broker_code': 'MOCK',
                'broker_name': 'Mock Sandbox Broker',
                'is_active': true,
              },
              'account_alias': 'Primary',
              'broker_client_id': 'MK-1',
              'status': 'CONNECTED',
              'is_connected': true,
              'last_authenticated_at': '2026-12-10T10:00:00Z',
              'last_sync_at': '2026-12-10T10:00:00Z',
            },
          ]);
        }
        if (request.url.path.endsWith('/brokers/connect/')) {
          return _json(<String, dynamic>{
            'broker_code': 'MOCK',
            'state': 'mock-state',
            'authorization_url': 'https://example.test/broker',
          });
        }
        if (request.url.path.endsWith('/brokers/limits/')) {
          return _json(<String, dynamic>{
            'max_accounts': 3,
            'used_accounts': 1,
            'remaining_accounts': 2,
            'can_connect': true,
            'source': 'DEFAULT',
          });
        }
        if (request.url.path.endsWith('/portfolio/')) {
          final currentOrg = request.headers['X-Organization-ID'];
          return _json(<String, dynamic>{
            'invested_value': currentOrg == '202' ? '25000.00' : '10000.00',
            'current_value': currentOrg == '202' ? '27000.00' : '11000.00',
            'connected_broker_count': 1,
            'holdings_count': 1,
            'positions_count': 0,
          });
        }
        if (request.url.path.endsWith('/portfolio/holdings/') ||
            request.url.path.endsWith('/portfolio/positions/') ||
            request.url.path.endsWith('/market/indices/') ||
            request.url.path.endsWith('/market/watchlists/') ||
            request.url.path.endsWith('/orders/')) {
          return _json(const <Map<String, dynamic>>[]);
        }
        if (request.url.path.endsWith('/portfolio/sync/')) {
          return _json(<String, dynamic>{'synced_accounts': const <dynamic>[]});
        }
        if (request.url.path.endsWith('/brokers/accounts/1/funds/')) {
          return _json(<String, dynamic>{
            'account_id': 1,
            'broker_code': 'MOCK',
            'available_cash': '50000.00',
            'utilized_margin': '0.00',
            'total_balance': '50000.00',
            'collateral': '0.00',
            'currency': 'INR',
          });
        }
        return _json(<String, dynamic>{}, statusCode: 404);
      });

      int? orgProvider() => orgController.selectedOrganization?.id;
      final brokerRepo = ApiBrokerConnectionRepository(
        apiClient: apiClient,
        organizationIdProvider: orgProvider,
      );
      final portfolioRepo = ApiBrokerPortfolioRepository(
        apiClient: apiClient,
        organizationIdProvider: orgProvider,
      );
      final dashboardRepo = ApiUserDashboardRepository(
        apiClient: apiClient,
        organizationIdProvider: orgProvider,
      );
      addTearDown(brokerRepo.dispose);

      await brokerRepo.refresh();
      final fields = brokerRepo.availableBrokers.single.setupFields;
      expect(fields.map((f) => f.key), <String>[
        'account_alias',
        'api_secret',
        'totp_pin',
      ]);
      expect(fields[0].isSensitive, isFalse);
      expect(fields[0].defaultValue, 'Desk');
      expect(fields[1].isSensitive, isTrue);
      expect(fields[1].defaultValue, isEmpty);
      expect(fields[2].isSensitive, isTrue);
      expect(fields[2].defaultValue, isEmpty);

      final account = brokerRepo.accounts.single;
      await portfolioRepo.syncPortfolioForAccount(account);
      expect(portfolioRepo.getSnapshotForAccount(account), isNotNull);

      final snap1 = await dashboardRepo.fetchDashboard();
      expect(snap1.summary.totalInvested, 10000.0);
      expect(dashboardRepo.getInitialSnapshot(), isNotNull);

      final sameOrgConnect = brokerRepo.initiateConnection(brokerCode: 'MOCK');
      expect(brokerRepo.isLoading, isTrue);
      expect(brokerRepo.hasLoaded, isTrue);
      expect(brokerRepo.availableBrokers, isNotEmpty);
      expect(brokerRepo.accounts, contains(account));
      expect(brokerRepo.accountLimits, isNotNull);
      await sameOrgConnect;

      // Switch organization -> cache invalidated and new headers sent automatically.
      await orgController.selectOrganization(orgTwo);
      expect(portfolioRepo.getSnapshotForAccount(account), isNull);
      expect(dashboardRepo.getInitialSnapshot(), isNull);

      final newOrgConnect = brokerRepo.initiateConnection(brokerCode: 'MOCK');
      expect(brokerRepo.isLoading, isTrue);
      expect(brokerRepo.hasLoaded, isFalse);
      expect(brokerRepo.availableBrokers, isEmpty);
      expect(brokerRepo.accounts, isEmpty);
      expect(brokerRepo.accountLimits, isNull);
      await newOrgConnect;
      expect(brokerRepo.isLoading, isFalse);

      await brokerRepo.refresh();
      await portfolioRepo.fetchPortfolioForAccount(account);
      final snap2 = await dashboardRepo.fetchDashboard();
      expect(snap2.summary.totalInvested, 25000.0);

      for (final endpoint in <String>[
        'GET /api/v1/brokers/',
        'GET /api/v1/brokers/accounts/',
        'GET /api/v1/brokers/limits/',
        'POST /api/v1/brokers/connect/',
        'GET /api/v1/brokers/accounts/1/funds/',
        'GET /api/v1/portfolio/',
        'GET /api/v1/portfolio/holdings/',
        'GET /api/v1/portfolio/positions/',
        'POST /api/v1/portfolio/sync/',
      ]) {
        final seen = recordedHeadersByEndpoint[endpoint] ?? const <String?>[];
        expect(seen, contains('101'), reason: '$endpoint missed org 101');
        if (endpoint != 'POST /api/v1/portfolio/sync/') {
          expect(seen, contains('202'), reason: '$endpoint missed org 202');
        }
      }
    });

    testWidgets(
      'UserHomeScreen automatically refreshes broker and portfolio repositories with new X-Organization-ID when active organization switches',
      (WidgetTester tester) async {
        final orgOne = const OrganizationSummary(
          id: 101,
          name: 'Alpha Advisory',
          slug: 'alpha-advisory',
          code: 'ALPHA',
        );
        final orgTwo = const OrganizationSummary(
          id: 202,
          name: 'Beta Advisory',
          slug: 'beta-advisory',
          code: 'BETA',
        );
        final orgController = OrganizationContextController(
          initialOrganizations: <OrganizationSummary>[orgOne, orgTwo],
          initialSelectedOrganization: orgOne,
        );
        addTearDown(orgController.dispose);

        final seenByEndpoint = <String, List<String?>>{};
        final apiClient = _mockApiClient((request) async {
          seenByEndpoint
              .putIfAbsent(request.url.path, () => <String?>[])
              .add(request.headers['X-Organization-ID']);

          if (request.url.path.endsWith('/brokers/') ||
              request.url.path.endsWith('/brokers/accounts/') ||
              request.url.path.endsWith('/portfolio/holdings/') ||
              request.url.path.endsWith('/portfolio/positions/') ||
              request.url.path.endsWith('/market/indices/') ||
              request.url.path.endsWith('/market/watchlists/') ||
              request.url.path.endsWith('/instruments/') ||
              request.url.path.endsWith('/orders/') ||
              request.url.path.endsWith('/executions/') ||
              request.url.path.endsWith('/notifications/') ||
              request.url.path.endsWith('/recommendations/')) {
            return _json(const <Map<String, dynamic>>[]);
          }
          if (request.url.path.endsWith('/brokers/limits/')) {
            return _json(<String, dynamic>{
              'max_accounts': 3,
              'used_accounts': 0,
              'remaining_accounts': 3,
              'can_connect': true,
              'source': 'DEFAULT',
            });
          }
          if (request.url.path.endsWith('/portfolio/')) {
            return _json(<String, dynamic>{
              'invested_value': '0.00',
              'current_value': '0.00',
              'connected_broker_count': 0,
              'holdings_count': 0,
              'positions_count': 0,
            });
          }
          return _json(<String, dynamic>{});
        });

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              apiClient: apiClient,
              organizationContext: orgController,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(seenByEndpoint['/api/v1/brokers/accounts/'], contains('101'));
        expect(seenByEndpoint['/api/v1/portfolio/'], contains('101'));

        await orgController.selectOrganization(orgTwo);
        await tester.pumpAndSettle();

        expect(seenByEndpoint['/api/v1/brokers/accounts/'], contains('202'));
        expect(seenByEndpoint['/api/v1/portfolio/'], contains('202'));
        for (final path in ['orders/', 'executions/', 'portfolio/pnl/']) {
          final headers = seenByEndpoint['/api/v1/$path'];
          expect(headers, containsAllInOrder(['101', '202']), reason: path);
          expect(headers, isNot(contains(null)), reason: path);
        }
      },
    );

    testWidgets(
      'reflects unconfigured vs read-only Zerodha catalog state safely without secrets',
      (tester) async {
        bool configured = false;
        final apiClient = _mockApiClient((request) async {
          final path = request.url.path;
          if (path.endsWith('/brokers/')) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'success': true,
                'data': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'broker_code': 'ZERODHA',
                    'broker_name': 'Zerodha Kite Connect',
                    'is_active': true,
                    'adapter_ready': true,
                    'is_configured': configured,
                    'is_available_for_connection': configured,
                    'supports_orders': false,
                    'supports_funds': true,
                    'supports_holdings': true,
                    'supports_positions': true,
                    'supported_exchanges': <String>['NSE', 'BSE', 'NFO'],
                  },
                ],
              }),
              200,
              headers: <String, String>{'content-type': 'application/json'},
            );
          }
          if (path.endsWith('/brokers/limits/')) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'success': true,
                'data': <String, dynamic>{
                  'max_accounts': 2,
                  'used_accounts': configured ? 1 : 0,
                  'remaining_accounts': configured ? 1 : 2,
                  'can_connect': true,
                  'source': 'DEFAULT',
                },
              }),
              200,
              headers: <String, String>{'content-type': 'application/json'},
            );
          }
          if (path.endsWith('/brokers/accounts/')) {
            return http.Response(
              jsonEncode(<String, dynamic>{
                'success': true,
                'data': configured
                    ? <Map<String, dynamic>>[
                        <String, dynamic>{
                          'id': 91,
                          'broker': <String, dynamic>{
                            'broker_code': 'ZERODHA',
                            'broker_name': 'Zerodha Kite Connect',
                          },
                          'broker_client_id': 'ZD_RO_91',
                          'account_alias': 'Kite Read-Only',
                          'status': 'CONNECTED',
                          'is_connected': true,
                          'is_usable': true,
                          'is_primary': true,
                          'sync_enabled': true,
                          'last_sync_status': 'OK',
                          'capabilities': <String, dynamic>{
                            'orders': false,
                            'funds': true,
                            'holdings': true,
                            'positions': true,
                          },
                        },
                      ]
                    : const <Map<String, dynamic>>[],
              }),
              200,
              headers: <String, String>{'content-type': 'application/json'},
            );
          }
          return http.Response('{}', 404);
        });

        final repo = ApiBrokerConnectionRepository(apiClient: apiClient);
        addTearDown(repo.dispose);
        await repo.refresh();
        expect(repo.availableBrokers.single.isBackendAdapterReady, isTrue);
        expect(repo.availableBrokers.single.isConfigured, isFalse);
        expect(repo.availableBrokers.single.isAvailableForConnection, isFalse);
        expect(repo.availableBrokers.single.supportsOrders, isFalse);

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
        expect(find.text('Configuration Required'), findsOneWidget);
        expect(find.text('Setup Pending'), findsOneWidget);

        configured = true;
        await repo.refresh();
        await tester.pumpAndSettle();
        expect(find.text('Active on Backend'), findsOneWidget);
        expect(find.text('Verified account required'), findsNWidgets(2));
        expect(repo.accounts.single.supportsOrders, isFalse);
        expect(repo.accounts.single.isUsableForOrders, isFalse);
      },
    );

    testWidgets(
      'Dhan hosted flow uses tenant-scoped consent, syncs and reconnects without exposing secrets',
      (WidgetTester tester) async {
        final accountsPayload = <Map<String, dynamic>>[];
        final connectRequests = <Map<String, dynamic>>[];
        final orgHeaders = <String?>[];
        var syncCount = 0;

        final dhanCatalog = <String, dynamic>{
          'id': 5,
          'broker_code': 'DHAN',
          'broker_name': 'DhanHQ API',
          'tagline': 'Portfolio holdings, positions & margins via DhanHQ v2 (Read-only)',
          'description': 'DhanHQ v2 integration using per-user Dhan Client ID and 24-hour Access Token.',
          'docs_url': 'https://dhanhq.co/docs/v2/',
          'connection_mode': 'CREDENTIALS',
          'connection_mode_label': 'Credential exchange',
          'supported_exchanges': <String>['NSE', 'BSE', 'NFO'],
          'supported_products': <String>['CNC', 'MIS', 'NRML'],
          'setup_fields': <Map<String, dynamic>>[
            <String, dynamic>{
              'key': 'account_alias',
              'label': 'Account Alias',
              'field_type': 'text',
              'is_sensitive': false,
              'required': false,
              'placeholder': 'e.g. Dhan Primary',
            },
            <String, dynamic>{
              'key': 'broker_client_id',
              'label': 'Dhan Client ID',
              'field_type': 'text',
              'is_sensitive': false,
              'required': true,
              'placeholder': 'e.g. 1000000001',
            },
            <String, dynamic>{
              'key': 'access_token',
              'label': 'Dhan Access Token (24h)',
              'field_type': 'password',
              'is_sensitive': true,
              'required': true,
              'placeholder': 'Paste JWT access token',
            },
          ],
          'is_active': true,
          'is_public': true,
          'adapter_ready': true,
          'is_configured': true,
          'is_available_for_connection': true,
          'supports_orders': false,
          'supports_quotes': false,
          'supports_websocket': false,
          'supports_funds': true,
          'supports_holdings': true,
          'supports_positions': true,
        };

        final apiClient = _mockApiClient((request) async {
          final path = request.url.path;
          if (path.endsWith('/brokers/')) {
            return _json(<Map<String, dynamic>>[dhanCatalog]);
          }
          if (path.endsWith('/brokers/accounts/')) {
            return _json(accountsPayload);
          }
          if (path.endsWith('/brokers/limits/')) {
            return _json(<String, dynamic>{
              'max_accounts': 5,
              'used_accounts': accountsPayload.length,
              'remaining_accounts': 5 - accountsPayload.length,
              'can_connect': true,
              'source': 'DEFAULT',
            });
          }
          if (path.endsWith('/brokers/dhan/consent/start/') &&
              request.method == 'POST') {
            expect(request.headers['X-Organization-ID'], '42');
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            expect(body['broker_client_id'], '1000000001');
            expect(body['api_key'], 'dhan-app');
            expect(body['api_secret'], 'dhan-secret');
            expect(body.containsKey('access_token'), isFalse);
            return _json(<String, dynamic>{
              'attempt_id': 'a' * 43,
              'login_url': 'https://auth.dhan.co/login/consentApp-login?consentAppId=fake',
            });
          }
          if (path.endsWith('/brokers/dhan/consent/finish/') &&
              request.method == 'POST') {
            orgHeaders.add(request.headers['X-Organization-ID']);
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            connectRequests.add(body);
            final isReconnect = body['account_id'] != null;
            final account = <String, dynamic>{
              'id': 91,
              'broker': dhanCatalog,
              'broker_client_id': body['broker_client_id'] ?? '1000000001',
              'account_alias': body['account_alias'] ?? 'Dhan Desk',
              'status': 'CONNECTED',
              'is_connected': true,
              'is_usable': true,
              'is_primary': true,
              'sync_enabled': true,
              'last_sync_status': 'NEVER',
              'last_authenticated_at': '2026-12-15T10:00:00Z',
              'last_sync_at': '2026-12-15T10:00:00Z',
              'token_expiry': '2026-12-16T10:00:00Z',
              'capabilities': <String, dynamic>{
                'orders': false,
                'funds': true,
                'holdings': true,
                'positions': true,
              },
              'profile': <String, dynamic>{
                'user_id': body['broker_client_id'] ?? '1000000001',
                'user_name': 'Dhan 1000000001',
                'broker': 'DHAN',
                'exchanges': <String>['NSE', 'BSE', 'NFO'],
              },
            };
            if (isReconnect) {
              accountsPayload[0] = account;
            } else {
              accountsPayload
                ..clear()
                ..add(account);
            }
            return _json(account);
          }
          if (path.endsWith('/brokers/accounts/91/sync/') &&
              request.method == 'POST') {
            syncCount++;
            accountsPayload[0]['last_sync_status'] = 'OK';
            return _json(<String, dynamic>{
              'account_id': 91,
              'broker_code': 'DHAN',
              'broker_name': 'DhanHQ API',
              'client_id': '1000000001',
              'funds': <String, dynamic>{
                'available_cash': '125000.50',
                'utilized_margin': '25000.00',
                'total_balance': '150000.00',
              },
              'holdings_count': 2,
              'positions_count': 1,
              'synced_at': '2026-12-15T10:05:00Z',
            });
          }
          return _json(<String, dynamic>{}, statusCode: 404);
        });

        final repo = ApiBrokerConnectionRepository(
          apiClient: apiClient,
          organizationId: 42,
        );
        addTearDown(repo.dispose);
        await repo.refresh();

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                child: BrokerConnectionsSection(
                  brokerRepository: repo,
                  localWebOrigin: Uri.parse('http://127.0.0.1:5173/'),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('DhanHQ API'), findsOneWidget);
        expect(find.text('Credential exchange'), findsOneWidget);

        // Tap Connect in Available Brokers to open the full setup page
        await tester.ensureVisible(find.text('Connect').last);
        await tester.tap(find.text('Connect').last);
        await tester.pumpAndSettle();

        expect(
          find.descendant(
            of: find.byKey(const ValueKey('broker-setup-page')),
            matching: find.text('Connect DhanHQ API'),
          ),
          findsOneWidget,
        );
        expect(find.text('Step 1 - How to connect DhanHQ'), findsOneWidget);
        expect(find.text('Continue to Broker Login'), findsNothing);

        expect(find.text('Copy Redirect URL'), findsOneWidget);
        expect(
          find.text('http://127.0.0.1:5173/dhan-callback.html'),
          findsOneWidget,
        );
        expect(find.text('Dhan Access Token (24h)'), findsNothing);
        Future<void> enter(
          String label,
          String value, {
          bool sensitive = true,
        }) async {
          final field = find.ancestor(
            of: find.text(label),
            matching: sensitive
                ? find.byType(AppPasswordTextField)
                : find.byType(AppTextField),
          );
          final input = find.descendant(
            of: field,
            matching: find.byType(TextFormField),
          );
          await tester.ensureVisible(input);
          await tester.enterText(input, value);
        }

        Future<void> complete(String token) async {
          await enter('Dhan API Key', 'dhan-app');
          await enter('Dhan API Secret', 'dhan-secret');
          await tester.ensureVisible(find.text('Prepare Dhan sign-in'));
          await tester.tap(find.text('Prepare Dhan sign-in'));
          await tester.pumpAndSettle();
          expect(find.text('Open Dhan sign-in'), findsOneWidget);
          await enter('One-time Token ID', token);
          await tester.ensureVisible(find.text('Verify & Connect'));
          await tester.tap(find.text('Verify & Connect'));
          await tester.pumpAndSettle();
        }

        await tester.ensureVisible(find.text('Prepare Dhan sign-in'));
        await tester.tap(find.text('Prepare Dhan sign-in'));
        await tester.pumpAndSettle();
        expect(
          find.text('Enter your Dhan Client ID, API Key and API Secret first.'),
          findsOneWidget,
        );
        await enter('Dhan Client ID', '1000000001', sensitive: false);
        await complete('callback-token-id');
        expect(connectRequests, hasLength(1));
        expect(connectRequests.single['broker_client_id'], '1000000001');
        expect(connectRequests.single['token_id'], 'callback-token-id');
        expect(connectRequests.single.containsKey('access_token'), isFalse);
        expect(orgHeaders.single, '42');
        expect(find.textContaining('dhan-secret'), findsNothing);
        expect(find.textContaining('Client ID: 1000000001'), findsOneWidget);
        expect(find.text('Verified account required'), findsWidgets);

        // Sync Now works for connected Dhan account
        await tester.ensureVisible(find.text('Sync Now'));
        await tester.tap(find.text('Sync Now'));
        await tester.pumpAndSettle();
        expect(syncCount, 1);
        expect(
          find.textContaining('2 holding(s), 1 position(s)'),
          findsOneWidget,
        );

        // Simulated backend expiry -> Reconnect uses _BackendCredentialsDialog with account_id
        accountsPayload[0]['status'] = 'RECONNECT_REQUIRED';
        accountsPayload[0]['is_connected'] = false;
        await repo.refresh();
        await tester.pumpAndSettle();

        await tester.ensureVisible(find.text('Reconnect'));
        await tester.tap(find.text('Reconnect'));
        await tester.pumpAndSettle();
        expect(find.text('Reconnect DhanHQ API'), findsOneWidget);

        await complete('second-callback-token');
        expect(connectRequests, hasLength(2));
        expect(connectRequests.last['account_id'], 91);
        expect(
          find.textContaining('reconnected via backend verification'),
          findsOneWidget,
        );
      },
    );
  });
}

class _StaticProductionBrokerRepo extends BrokerConnectionRepository {
  _StaticProductionBrokerRepo(this._accounts);

  final List<ConnectedBrokerAccount> _accounts;

  @override
  List<BrokerProviderInfo> get availableBrokers => const <BrokerProviderInfo>[];

  @override
  List<ConnectedBrokerAccount> get accounts =>
      List<ConnectedBrokerAccount>.unmodifiable(_accounts);

  @override
  List<ConnectedBrokerAccount> get usableAccounts =>
      _accounts.where((a) => a.isUsableForOrders).toList(growable: false);

  @override
  bool get isLoading => false;

  @override
  bool get hasLoaded => true;

  @override
  bool get isSimulatedMode => false;

  @override
  String? get errorMessage => null;

  @override
  void clearError() {}

  @override
  Future<void> refresh() async {}

  @override
  Future<BrokerAuthInitiation> initiateConnection({
    required String brokerCode,
    String? accountId,
    String accountAlias = '',
    String brokerClientId = '',
  }) => throw UnimplementedError();

  @override
  Future<ConnectedBrokerAccount> completeConnectionCallback({
    required String brokerCode,
    required String state,
    required String requestToken,
    String? brokerClientId,
    String? accountAlias,
  }) => throw UnimplementedError();

  @override
  Future<ConnectedBrokerAccount> connectAccount({
    required String brokerCode,
    required String accountAlias,
    required String brokerClientId,
  }) => throw UnimplementedError();

  @override
  Future<ConnectedBrokerAccount> reconnectAccount(String accountId) =>
      throw UnimplementedError();

  @override
  Future<void> disconnectAccount(String accountId) async {}
}
