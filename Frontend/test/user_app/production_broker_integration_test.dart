import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart' as http_testing;
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/account/data/api_broker_repository.dart';
import 'package:wise_investor/apps/user/account/widgets/broker_connections_section.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/api_user_dashboard_repository.dart';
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
      },
    );
  });

  group('Optional Broker Onboarding', () {
    testWidgets(
      'displays Zerodha Kite Connect and persists skip decision on "I\'ll do this later"',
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
      'handles Zerodha OAuth success via deep-link callback, cancellation, expired reconnect, multiple accounts, and disconnect',
      (WidgetTester tester) async {
        final accountsPayload = <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 1,
            'broker': <String, dynamic>{
              'id': 1,
              'broker_code': 'ZERODHA',
              'broker_name': 'Zerodha Kite Connect',
              'is_active': true,
            },
            'account_alias': 'Primary Equity',
            'broker_client_id': 'ZD101',
            'is_connected': true,
            'is_token_expired': true,
            'last_authenticated_at': '2026-11-29T09:00:00Z',
            'last_sync_at': '2026-11-29T09:00:00Z',
          },
        ];
        var nextConnectId = 2;
        var failCallbackWithDuplicate = false;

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
            ]);
          }
          if (request.url.path.endsWith('/brokers/accounts/')) {
            return _json(accountsPayload);
          }
          if ((request.url.path.endsWith('/brokers/connect/') ||
                  request.url.path.endsWith('/brokers/accounts/1/reconnect/')) &&
              request.method == 'POST') {
            return _json(<String, dynamic>{
              'broker_code': 'ZERODHA',
              'broker_name': 'Zerodha Kite Connect',
              'state': 'oauth-state-1',
              'authorization_url': 'https://kite.zerodha.com/connect/login?api_key=live&v=3&state=oauth-state-1',
            });
          }
          if (request.url.path.endsWith('/brokers/callback/')) {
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
            final alias =
                request.url.queryParameters['account_alias'] ?? 'Options Desk';
            if (token == 'reauth-token') {
              accountsPayload[0]['is_connected'] = true;
              accountsPayload[0]['is_token_expired'] = false;
              return _json(accountsPayload[0]);
            }
            final created = <String, dynamic>{
              'id': nextConnectId++,
              'broker': <String, dynamic>{
                'id': 1,
                'broker_code': 'ZERODHA',
                'broker_name': 'Zerodha Kite Connect',
                'is_active': true,
              },
              'account_alias': alias,
              'broker_client_id': 'ZD102',
              'is_connected': true,
              'is_token_expired': false,
              'last_authenticated_at': '2026-12-03T10:15:00Z',
              'last_sync_at': '2026-12-03T10:15:00Z',
            };
            accountsPayload.add(created);
            return _json(created);
          }
          if (request.url.path.endsWith('/brokers/accounts/1/') &&
              request.method == 'DELETE') {
            accountsPayload[0]['is_connected'] = false;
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

        // Expired account shows Reconnect Required and Reconnect action
        expect(find.text('Reconnect Required'), findsOneWidget);
        expect(find.text('Reconnect'), findsOneWidget);

        // 1. Reconnect expired account via deep-link callback
        await tester.tap(find.text('Reconnect'));
        await tester.pumpAndSettle();
        expect(find.text('Reconnect Zerodha Kite Connect'), findsOneWidget);

        await tester.tap(find.text('Start Reconnect'));
        await tester.pumpAndSettle();
        expect(
          launcher.launchedUrls.last,
          contains('https://kite.zerodha.com/connect/login'),
        );

        launcher.emitCallbackUri(
          Uri.parse(
            'wiseinvestor://broker-callback?request_token=reauth-token&state=oauth-state-1&broker_code=ZERODHA',
          ),
        );
        await tester.pumpAndSettle();
        expect(
          find.textContaining('reconnected via backend authorization'),
          findsOneWidget,
        );

        // 2. Add second account -> verify cancellation then duplicate failure then success
        await tester.ensureVisible(find.text('Add Broker Account'));
        await tester.tap(find.text('Add Broker Account'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Continue to Broker Login'));
        await tester.pumpAndSettle();

        // Cancellation callback keeps dialog open with honest error
        launcher.emitCallbackUri(
          Uri.parse(
            'wiseinvestor://broker-callback?status=cancelled&state=oauth-state-1',
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Authorization Error'), findsOneWidget);
        expect(find.textContaining('cancelled'), findsWidgets);

        // Backend duplicate rejection
        failCallbackWithDuplicate = true;
        launcher.emitCallbackUri(
          Uri.parse(
            'wiseinvestor://broker-callback?request_token=dup-token&state=oauth-state-1',
          ),
        );
        await tester.pumpAndSettle();
        expect(find.textContaining('already linked'), findsWidgets);

        // Valid callback succeeds
        failCallbackWithDuplicate = false;
        launcher.emitCallbackUri(
          Uri.parse(
            'wiseinvestor://broker-callback?request_token=good-token&state=oauth-state-1&broker_code=ZERODHA',
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Connected Broker Accounts (2)'), findsOneWidget);
        expect(find.text('Client ID: ZD101'), findsOneWidget);
        expect(find.text('Client ID: ZD102'), findsOneWidget);
        // Never display Simulated / Demo / API secrets
        expect(find.textContaining('Demo Margin'), findsNothing);
        expect(find.text('Simulated Only'), findsNothing);

        // 3. Disconnect second account with confirmation
        await tester.ensureVisible(find.text('Disconnect').last);
        await tester.pumpAndSettle();
        await tester.tap(find.text('Disconnect').last);
        await tester.pumpAndSettle();
        expect(find.text('Disconnect Broker Account'), findsOneWidget);
        await tester.tap(find.text('Disconnect Account'));
        await tester.pumpAndSettle();

        expect(
          brokerRepo.accounts.firstWhere((a) => a.id == '1').status,
          BrokerAccountStatus.disconnected,
        );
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
        expect(
          find.text('Simulated portfolio data'),
          findsNothing,
        );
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
    testWidgets(
      'RecommendationDetailScreen executes via backend and OrdersAndActivityWorkspace shows real orders & empty ledger notice',
      (WidgetTester tester) async {
        final apiClient = _mockApiClient((request) async {
          if (request.url.path.endsWith('/brokers/')) {
            return _json(<Map<String, dynamic>>[
              <String, dynamic>{
                'broker_code': 'ZERODHA',
                'broker_name': 'Zerodha Kite Connect',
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
                  'broker_code': 'ZERODHA',
                  'broker_name': 'Zerodha Kite Connect',
                  'is_active': true,
                },
                'account_alias': 'Main Desk',
                'broker_client_id': 'ZD300',
                'is_connected': true,
                'is_token_expired': false,
                'last_authenticated_at': '2026-12-03T09:00:00Z',
                'last_sync_at': '2026-12-03T09:00:00Z',
              },
            ]);
          }
          if (request.url.path.endsWith('/recommendations/99/')) {
            return _json(<String, dynamic>{
              'id': 99,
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
                  'order_type': 'MARKET',
                },
              ],
            });
          }
          if (request.url.path.endsWith('/recommendations/99/execute/') &&
              request.method == 'POST') {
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
                  'order_type': 'MARKET',
                  'product_type': 'CNC',
                  'requested_quantity': 10,
                  'filled_quantity': 10,
                  'average_fill_price': '4100.00',
                  'status': 'FILLED',
                  'linked_order_id': '801',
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
                'order_type': 'MARKET',
                'product_type': 'CNC',
                'quantity': 10,
                'filled_quantity': 10,
                'average_price': '4100.00',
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

        final brokerRepo = ApiBrokerConnectionRepository(apiClient: apiClient);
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
        await tester.pumpAndSettle();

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
        await tester.pumpAndSettle();
        await tester.tap(find.text('Confirm & Place All'));
        await tester.pumpAndSettle();

        expect(find.textContaining('EXEC-501'), findsOneWidget);
        expect(find.textContaining('Leg #1: TCS'), findsWidgets);
        expect(find.text('Filled'), findsWidgets);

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
              'broker_code': 'MOCK',
              'broker_name': 'Mock Sandbox Broker',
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
              'broker_code': 'MOCK',
              'broker_name': 'Mock Sandbox Broker',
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
              'broker_code': 'MOCK',
              'broker_name': 'Mock Sandbox Broker',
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
              'broker_code': 'MOCK',
              'broker_name': 'Mock Sandbox Broker',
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
                'broker_code': 'MOCK',
                'broker_name': 'Mock Sandbox Broker',
                'tagline': 'Stateful sandbox broker',
                'description': 'Isolated simulation adapter',
                'connection_mode': 'DEMO',
                'connection_mode_label': 'Simulated / demo',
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
              'broker_code': 'MOCK',
              'broker_name': 'Mock Sandbox Broker',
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
              'broker_code': 'MOCK',
              'broker_name': 'Mock Sandbox Broker',
              'state': 'reconnect-13',
              'authorization_url': 'https://sandbox.wiseinvestor.local/auth?state=reconnect-13',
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
              'broker_code': 'MOCK',
              'broker_name': 'Mock Sandbox Broker',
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
        expect(find.text('Simulated / demo'), findsOneWidget);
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
        expect(find.textContaining('3 holding(s), 1 position(s)'), findsOneWidget);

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
        await tester.tap(find.text('Continue to Broker Login'));
        await tester.pumpAndSettle();
        expect(find.text('Required Sandbox Code is required.'), findsOneWidget);
      },
    );

    test(
      'parses sensitive setup_fields descriptors, scrubs sensitive defaults, and propagates X-Organization-ID across Portfolio, Dashboard, and Org switching',
      () async {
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
              .putIfAbsent('${request.method} ${request.url.path}', () => <String?>[])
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
        expect(fields.map((f) => f.key), <String>['account_alias', 'api_secret', 'totp_pin']);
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

        // Switch organization -> cache invalidated and new headers sent automatically.
        await orgController.selectOrganization(orgTwo);
        expect(portfolioRepo.getSnapshotForAccount(account), isNull);
        expect(dashboardRepo.getInitialSnapshot(), isNull);

        await brokerRepo.refresh();
        await portfolioRepo.fetchPortfolioForAccount(account);
        final snap2 = await dashboardRepo.fetchDashboard();
        expect(snap2.summary.totalInvested, 25000.0);

        for (final endpoint in <String>[
          'GET /api/v1/brokers/',
          'GET /api/v1/brokers/accounts/',
          'GET /api/v1/brokers/limits/',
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
      },
    );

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
        expect(find.text('Read-Only'), findsNWidgets(2));
        expect(repo.accounts.single.supportsOrders, isFalse);
        expect(repo.accounts.single.isUsableForOrders, isFalse);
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
