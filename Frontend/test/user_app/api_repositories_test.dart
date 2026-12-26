import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart' as http_testing;
import 'package:wise_investor/apps/user/account/data/api_broker_repository.dart';
import 'package:wise_investor/apps/user/account/data/api_user_profile_repository.dart';
import 'package:wise_investor/apps/user/markets/data/api_market_repository.dart';
import 'package:wise_investor/apps/user/markets/models/market_models.dart';
import 'package:wise_investor/apps/user/notifications/data/notification_repository.dart';
import 'package:wise_investor/apps/user/notifications/models/notification_models.dart';
import 'package:wise_investor/apps/user/portfolio/data/api_broker_portfolio_repository.dart';
import 'package:wise_investor/apps/user/portfolio/models/broker_portfolio_models.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/models/recommendation_models.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/api_order_repository.dart';
import 'package:wise_investor/apps/user/trading/models/trading_models.dart';
import 'package:wise_investor/apps/user/watchlist/data/api_watchlist_repository.dart';
import 'package:wise_investor/apps/user/dashboard/data/api_user_dashboard_repository.dart';
import 'package:wise_investor/core/authentication/auth_session.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';
import 'package:wise_investor/core/network/api_exception.dart';

import '../support/fake_auth_service.dart';

ApiClient _makeApiClient(
  Future<http.Response> Function(http.Request request) handler, {
  FakeAuthService? authService,
}) {
  final auth =
      authService ??
      FakeAuthService(initialSession: FakeAuthService.authenticatedSession());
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

http.Response _jsonResponse(Object body, {int statusCode = 200}) {
  return http.Response(
    jsonEncode(body),
    statusCode,
    headers: const <String, String>{'content-type': 'application/json'},
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('ApiBrokerConnectionRepository', () {
    test(
      'Groww approval sends app details only in the scoped POST body',
      () async {
        final calls = <String>[];
        final client = _makeApiClient((request) async {
          expect(request.method, 'POST');
          expect(request.url.queryParameters, isEmpty);
          expect(request.headers['X-Organization-ID'], '42');
          calls.add(request.url.path);
          if (request.url.path.endsWith('/ip/')) {
            expect(jsonDecode(request.body), isEmpty);
            return _jsonResponse({
              'success': true,
              'data': {'state': 'match'},
            });
          }
          expect(jsonDecode(request.body), {
            'broker_client_id': 'G1234',
            'api_key': 'fake-key',
            'api_secret': 'fake-secret',
          });
          return _jsonResponse({
            'success': true,
            'data': {
              'id': 37,
              'broker': {'broker_code': 'GROWW', 'broker_name': 'Groww'},
              'broker_client_id': 'G1234',
              'has_credentials': true,
              'capabilities': {'orders': false},
            },
          });
        });
        final repo = ApiBrokerConnectionRepository(
          apiClient: client,
          organizationId: 42,
        );
        addTearDown(repo.dispose);
        final account = await repo.connectGrowwApproval({
          'broker_client_id': 'G1234',
          'api_key': 'fake-key',
          'api_secret': 'fake-secret',
        });
        expect(account.brokerCode, 'GROWW');
        expect(account.hasCredentials, isTrue);
        expect(account.supportsOrders, isFalse);
        expect((await repo.checkGrowwApiIp())['state'], 'match');
        expect(calls, [
          '/api/v1/brokers/groww/approval/connect/',
          '/api/v1/brokers/groww/approval/ip/',
        ]);
      },
    );

    test('Shoonya personal credentials go only in the POST body', () async {
      var sent = false;
      final client = _makeApiClient((request) async {
        if (request.url.path.endsWith('/brokers/limits/')) {
          return _jsonResponse({'data': {}});
        }
        expect(request.method, 'POST');
        expect(request.url.path, endsWith('/brokers/credentials/connect/'));
        expect(request.url.query, isEmpty);
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        expect(body, {
          'broker_code': 'SHOONYA',
          'broker_client_id': 'OWNER123',
          'api_key': 'fake-app',
          'api_secret': 'fake-secret',
          'request_token': 'fake-code',
        });
        sent = true;
        return _jsonResponse({
          'success': true,
          'data': {
            'id': 123,
            'broker': {'broker_code': 'SHOONYA', 'broker_name': 'Shoonya'},
            'broker_client_id': 'OWNER123',
            'is_connected': true,
            'capabilities': {'orders': false},
          },
        });
      });
      final repo = ApiBrokerConnectionRepository(apiClient: client);
      addTearDown(repo.dispose);
      final account = await repo.connectWithCredentials(
        brokerCode: 'SHOONYA',
        accessToken: '',
        brokerClientId: 'OWNER123',
        apiKey: 'fake-app',
        apiSecret: 'fake-secret',
        requestToken: 'fake-code',
      );
      expect(sent, isTrue);
      expect(account.brokerCode, 'SHOONYA');
      expect(account.supportsOrders, isFalse);
    });

    test('refresh parses active/inactive brokers and connected/expired accounts, and supports connect, callback, and disconnect', () async {
      final requests = <String>[];
      var disconnected = false;
      final apiClient = _makeApiClient((request) async {
        requests.add(
          '${request.method} ${request.url.path}?${request.url.query}',
        );
        if (request.url.path.endsWith('/brokers/')) {
          return _jsonResponse(<String, dynamic>{
            'results': <Map<String, dynamic>>[
              <String, dynamic>{
                'broker_code': 'ZERODHA',
                'broker_name': 'Zerodha Kite Connect',
                'is_active': true,
                'adapter_ready': true,
                'supports_orders': true,
                'supports_quotes': true,
                'supports_websocket': false,
              },
              <String, dynamic>{
                'broker_code': 'UPSTOX',
                'broker_name': 'Upstox',
                'is_active': false,
                'adapter_ready': false,
              },
            ],
          });
        }
        if (request.url.path.endsWith('/brokers/accounts/')) {
          return _jsonResponse(<String, dynamic>{
            'success': true,
            'data': <Map<String, dynamic>>[
              <String, dynamic>{
                'id': 11,
                'broker': <String, dynamic>{
                  'id': 1,
                  'broker_code': 'ZERODHA',
                  'broker_name': 'Zerodha Kite Connect',
                  'is_active': true,
                },
                'account_alias': 'Primary Equity',
                'broker_client_id': 'ZD1001',
                'capabilities': {'orders': true},
                'is_connected': !disconnected,
                'is_token_expired': false,
                'last_authenticated_at': '2026-12-01T09:15:00Z',
                'last_sync_at': '2026-12-01T09:15:00Z',
              },
              <String, dynamic>{
                'id': 12,
                'broker': <String, dynamic>{
                  'id': 1,
                  'broker_code': 'ZERODHA',
                  'broker_name': 'Zerodha Kite Connect',
                  'is_active': true,
                },
                'account_alias': 'Options Desk',
                'broker_client_id': 'ZD1002',
                'is_connected': true,
                'is_token_expired': true,
                'last_authenticated_at': '2026-11-28T09:15:00Z',
                'last_sync_at': '2026-11-28T09:15:00Z',
              },
            ],
          });
        }
        if (request.url.path.endsWith('/brokers/connect/') &&
            request.method == 'POST') {
          final payload = jsonDecode(request.body) as Map<String, dynamic>;
          expect(payload['broker_code'], 'ZERODHA');
          expect(payload['account_alias'], 'New Desk');
          return _jsonResponse(<String, dynamic>{
            'success': true,
            'data': <String, dynamic>{
              'broker_code': 'ZERODHA',
              'broker_name': 'Zerodha Kite Connect',
              'state': 'state-xyz',
              'authorization_url': 'https://kite.zerodha.com/connect/login?api_key=abc&state=state-xyz',
            },
          });
        }
        if (request.url.path.endsWith('/brokers/callback/')) {
          expect(request.url.queryParameters['request_token'], 'req-tok-1');
          expect(request.url.queryParameters['state'], 'state-xyz');
          return _jsonResponse(<String, dynamic>{
            'id': 13,
            'broker': <String, dynamic>{
              'id': 1,
              'broker_code': 'ZERODHA',
              'broker_name': 'Zerodha Kite Connect',
              'is_active': true,
            },
            'account_alias': 'New Desk',
            'broker_client_id': 'ZD1003',
            'is_connected': true,
            'is_token_expired': false,
            'last_authenticated_at': '2026-12-03T10:00:00Z',
            'last_sync_at': '2026-12-03T10:00:00Z',
          });
        }
        if (request.url.path.endsWith('/brokers/accounts/11/') &&
            request.method == 'DELETE') {
          disconnected = true;
          return _jsonResponse(<String, dynamic>{'detail': 'Disconnected'});
        }
        return _jsonResponse(<String, dynamic>{
          'detail': 'Not found',
        }, statusCode: 404);
      });

      final repo = ApiBrokerConnectionRepository(
        apiClient: apiClient,
        clock: () => DateTime(2026, 12, 3, 10, 0),
      );
      addTearDown(repo.dispose);

      await repo.refresh();
      expect(repo.isSimulatedMode, isFalse);
      expect(repo.hasLoaded, isTrue);
      expect(repo.availableBrokers.length, 2);
      expect(repo.availableBrokers.first.brokerCode, 'ZERODHA');
      expect(repo.availableBrokers.first.isAvailableForConnection, isTrue);
      expect(repo.availableBrokers.last.isAvailableForConnection, isFalse);
      expect(repo.accounts.length, 2);
      expect(repo.usableAccounts.length, 1);
      expect(repo.accounts.last.status, BrokerAccountStatus.reconnectRequired);

      final initiation = await repo.initiateConnection(
        brokerCode: 'ZERODHA',
        accountAlias: 'New Desk',
        brokerClientId: 'zd1003',
      );
      expect(initiation.state, 'state-xyz');
      expect(initiation.authorizationUrl, contains('kite.zerodha.com'));

      final connected = await repo.completeConnectionCallback(
        brokerCode: 'ZERODHA',
        state: 'state-xyz',
        requestToken: 'req-tok-1',
        brokerClientId: 'ZD1003',
        accountAlias: 'New Desk',
      );
      expect(connected.id, '13');
      expect(connected.status, BrokerAccountStatus.connected);
      expect(connected.isSimulated, isFalse);
      // A connected callback without an order grant remains read-only.
      expect(connected.supportsOrders, isFalse);
      expect(connected.isUsableForOrders, isFalse);
      expect(repo.usableAccounts.single.id, '11');
      expect(repo.accounts.length, 3);

      await repo.disconnectAccount('11');
      expect(
        repo.accounts.firstWhere((a) => a.id == '11').status,
        BrokerAccountStatus.disconnected,
      );
      expect(requests.every((r) => !r.contains('/api/v1/api/v1')), isTrue);
      expect(requests.length, greaterThanOrEqualTo(5));
    });
  });

  group('ApiUserProfileRepository', () {
    test('fetches and patches users/profile/ and syncs auth session', () async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(),
      );
      final apiClient = _makeApiClient((request) async {
        if (request.url.path.endsWith('/users/profile/') &&
            request.method == 'GET') {
          return _jsonResponse(<String, dynamic>{
            'success': true,
            'data': {
              'id': 51,
              'user': <String, dynamic>{
                'id': 7,
                'first_name': 'Aarav',
                'last_name': 'Mehta',
                'email': 'aarav@example.com',
                'mobile': '+919876543210',
                'is_verified': true,
                'is_active': true,
                'roles': <String>['USER'],
              },
            },
          });
        }
        if (request.url.path.endsWith('/users/profile/') &&
            request.method == 'PATCH') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          return _jsonResponse(<String, dynamic>{
            'success': true,
            'data': {
              'id': 51,
              'user': <String, dynamic>{
                'id': 7,
                'first_name': body['first_name'],
                'last_name': body['last_name'],
                'email': 'aarav@example.com',
                'mobile': body['mobile'],
                'is_verified': true,
                'is_active': true,
                'roles': <String>['USER'],
              },
            },
          });
        }
        return _jsonResponse(<String, dynamic>{}, statusCode: 404);
      }, authService: auth);

      final repo = ApiUserProfileRepository(
        apiClient: apiClient,
        authService: auth,
      );

      final fetched = await repo.fetchProfile();
      expect(fetched.displayName, 'Aarav Mehta');
      expect(fetched.mobile, '+919876543210');
      expect(auth.session.user?['id'], 7);

      final updated = await repo.updateProfile(
        firstName: 'Rohan',
        lastName: 'Kapoor',
        mobile: '+919999988888',
      );
      expect(updated.displayName, 'Rohan Kapoor');
      expect(auth.session.status, AuthStatus.authenticated);
      expect(auth.session.user?['first_name'], 'Rohan');
    });
  });

  test(
    'disposed tenant cannot reload or retry an in-flight cancellation',
    () async {
      final sent = Completer<void>();
      final reply = Completer<http.Response>();
      final headers = <String?>[];
      final client = _makeApiClient((request) async {
        headers.add(request.headers['X-Organization-ID']);
        sent.complete();
        return reply.future;
      });
      final repo = ApiOrderRepository(apiClient: client, organizationId: 101);
      final pending = repo.cancelOrderAsync('21');
      await sent.future;
      repo.dispose();
      reply.complete(_jsonResponse({}));
      expect(await pending, isFalse);
      expect(await repo.reconcileExecution('21'), isNull);
      expect(headers, ['101']);
    },
  );

  test(
    'dashboard rejects stale same-ID funds fanout on session switch',
    () async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(),
      );
      var org = 101;
      final seen = <String>[];
      final client = _makeApiClient((r) async {
        seen.add(r.url.path);
        if (r.url.path.endsWith('/brokers/accounts/')) {
          org = 202;
          auth.updateSession(
            FakeAuthService.authenticatedSession(email: 'other@example.test'),
          );
          return _jsonResponse([
            {'id': 21, 'is_connected': true},
          ]);
        }
        return _jsonResponse({});
      }, authService: auth);
      final repo = ApiUserDashboardRepository(
        apiClient: client,
        organizationIdProvider: () => org,
      );
      await expectLater(repo.fetchDashboard(), throwsStateError);
      expect(seen.any((s) => s.endsWith('/funds/')), isFalse);
      expect(repo.getInitialSnapshot(), isNull);
    },
  );

  group('ApiBrokerPortfolioRepository', () {
    final account = ConnectedBrokerAccount(
      id: '21',
      brokerCode: 'ZERODHA',
      brokerName: 'Zerodha Kite Connect',
      accountAlias: 'Primary',
      brokerClientId: 'ZD9001',
      status: BrokerAccountStatus.connected,
      lastAuthenticatedAt: DateTime(2026, 12, 1, 9, 0),
      lastSyncAt: DateTime(2026, 12, 1, 9, 5),
      isSimulated: false,
    );

    for (final sync in [false, true]) {
      test(
        'tenant switch during ${sync ? "sync" : "fetch"} rejects stale result',
        () async {
          var org = 1;
          final requests = <String>[];
          final client = _makeApiClient((request) async {
            requests.add(
              '${request.method} ${request.headers['X-Organization-ID']}',
            );
            org = 2;
            return _jsonResponse({'results': []});
          });
          final repo = ApiBrokerPortfolioRepository(
            apiClient: client,
            organizationIdProvider: () => org,
          );
          await expectLater(
            sync
                ? repo.syncPortfolioForAccount(account)
                : repo.fetchPortfolioForAccount(account),
            throwsA(isA<ApiException>()),
          );
          expect(requests, sync ? ['POST 1'] : ['GET 1', 'GET 1', 'GET 1']);
          expect(repo.getSnapshotForAccount(account), isNull);
          org = 1;
          expect(repo.getSnapshotForAccount(account), isNull);
        },
      );
    }

    test('switch away and back while syncing still cancels reload', () async {
      late ApiBrokerPortfolioRepository repo;
      var requests = 0;
      final client = _makeApiClient((request) async {
        requests++;
        repo.invalidateScope();
        repo.invalidateScope();
        return _jsonResponse({'results': []});
      });
      repo = ApiBrokerPortfolioRepository(apiClient: client, organizationId: 1);
      await expectLater(
        repo.syncPortfolioForAccount(account),
        throwsA(isA<ApiException>()),
      );
      expect(requests, 1);
      expect(repo.getSnapshotForAccount(account), isNull);
    });

    test('a slow pre-sync read cannot replace the synced cache', () async {
      final started = Completer<void>();
      final release = Completer<void>();
      final client = _makeApiClient((request) async {
        if (request.url.path.endsWith('/funds/') && !started.isCompleted) {
          started.complete();
          await release.future;
          return _jsonResponse({'available_cash': '10'});
        }
        return _jsonResponse({'results': [], 'available_cash': '20'});
      });
      final repo = ApiBrokerPortfolioRepository(
        apiClient: client,
        organizationId: 1,
      );
      final early = repo.fetchPortfolioForAccount(account);
      await started.future;
      final fresh = await repo.syncPortfolioForAccount(account);
      release.complete();
      await expectLater(early, throwsA(isA<ApiException>()));
      expect(repo.getSnapshotForAccount(account), same(fresh));
      expect(fresh.funds.availableBalance, 20);
    });

    test('session replacement blocks delivery and cache reuse', () async {
      final auth = FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(),
      );
      var replace = false;
      final client = _makeApiClient((request) async {
        if (replace)
          auth.updateSession(
            FakeAuthService.authenticatedSession(email: 'other@example.test'),
          );
        return _jsonResponse({'results': []});
      }, authService: auth);
      final repo = ApiBrokerPortfolioRepository(
        apiClient: client,
        organizationId: 1,
      );
      final saved = await repo.fetchPortfolioForAccount(account);
      expect(repo.getSnapshotForAccount(account), same(saved));
      expect(
        repo.getSnapshotForAccount(account.copyWith(credentialVersion: 2)),
        isNull,
      );
      replace = true;
      await expectLater(
        repo.fetchPortfolioForAccount(account),
        throwsA(isA<ApiException>()),
      );
      expect(repo.getSnapshotForAccount(account), isNull);
    });

    test('explicit foreign account never reaches sync or reads', () async {
      var requests = 0;
      final client = _makeApiClient((request) async {
        requests++;
        return _jsonResponse({'results': []});
      });
      final repo = ApiBrokerPortfolioRepository(
        apiClient: client,
        organizationId: 1,
      );
      final foreign = account.copyWith(organizationId: 2);
      await expectLater(
        repo.syncPortfolioForAccount(foreign),
        throwsA(isA<ApiException>()),
      );
      await expectLater(
        repo.fetchPortfolioForAccount(foreign),
        throwsA(isA<ApiException>()),
      );
      expect(requests, 0);
    });

    test(
      'parses holdings, positions, and funds with string decimals',
      () async {
        final apiClient = _makeApiClient((request) async {
          if (request.url.path.endsWith('/portfolio/holdings/')) {
            expect(request.url.queryParameters['user_broker_account'], '21');
            return _jsonResponse(<String, dynamic>{
              'results': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': '101',
                  'user_broker_account': 21,
                  'broker_code': 'ZERODHA',
                  'trading_symbol': 'RELIANCE',
                  'instrument_name': 'Reliance Industries Ltd.',
                  'exchange_code': 'NSE',
                  'quantity': 10,
                  'average_price': '2750.50',
                  'current_price': '2900.00',
                  'last_synced_at': '2026-12-03T10:15:00Z',
                },
              ],
            });
          }
          if (request.url.path.endsWith('/portfolio/positions/')) {
            return _jsonResponse(<String, dynamic>{
              'results': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': '201',
                  'user_broker_account': 21,
                  'broker_code': 'ZERODHA',
                  'trading_symbol': 'INFY',
                  'instrument_name': 'Infosys Ltd.',
                  'exchange_code': 'NSE',
                  'product_type': 'MIS',
                  'net_quantity': 20,
                  'average_buy_price': '1800.00',
                  'average_sell_price': '0.00',
                  'last_market_price': '1825.00',
                  'realized_pnl': '0.00',
                  'unrealized_pnl': '500.00',
                },
              ],
            });
          }
          if (request.url.path.endsWith('/brokers/accounts/21/funds/')) {
            return _jsonResponse(<String, dynamic>{
              'broker_code': 'ZERODHA',
              'account_id': 'ZD9001',
              'available_cash': '125000.50',
              'utilized_margin': '25000.00',
              'collateral': '10000.00',
              'total_balance': '150000.50',
              'currency': 'INR',
            });
          }
          return _jsonResponse(<String, dynamic>{}, statusCode: 404);
        });

        final repo = ApiBrokerPortfolioRepository(
          apiClient: apiClient,
          clock: () => DateTime(2026, 12, 3, 10, 20),
        );
        final snapshot = await repo.fetchPortfolioForAccount(account);

        expect(snapshot.isSimulated, isFalse);
        expect(snapshot.holdings.length, 1);
        expect(snapshot.holdings.first.tradingSymbol, 'RELIANCE');
        expect(snapshot.holdings.first.averagePrice, 2750.50);
        expect(snapshot.positions.length, 1);
        expect(
          snapshot.positions.first.productType,
          PositionProductType.intraday,
        );
        expect(snapshot.positions.first.unrealizedPnl, 500.00);
        expect(snapshot.funds.hasData, isTrue);
        expect(snapshot.funds.availableMargin, 125000.50);
        expect(snapshot.funds.usedMargin, 25000.00);
        expect(snapshot.funds.supportsWithdrawableCashDistinction, isFalse);
      },
    );

    test('handles BROKER_ADAPTER_UNAVAILABLE on funds without inventing zero balance', () async {
      final apiClient = _makeApiClient((request) async {
        if (request.url.path.endsWith('/portfolio/holdings/')) {
          return _jsonResponse(const <dynamic>[]);
        }
        if (request.url.path.endsWith('/portfolio/positions/')) {
          return _jsonResponse(const <dynamic>[]);
        }
        if (request.url.path.endsWith('/brokers/accounts/21/funds/')) {
          return _jsonResponse(<String, dynamic>{
            'success': false,
            'error': <String, dynamic>{
              'code': 'BROKER_ADAPTER_UNAVAILABLE',
              'message': 'Zerodha adapter is inactive on backend.',
            },
          }, statusCode: 503);
        }
        return _jsonResponse(<String, dynamic>{}, statusCode: 404);
      });

      final repo = ApiBrokerPortfolioRepository(apiClient: apiClient);
      final snapshot = await repo.fetchPortfolioForAccount(account);

      expect(snapshot.funds.hasData, isFalse);
      expect(snapshot.errorMessage, contains('Zerodha adapter is inactive'));
    });
  });

  group('ApiMarketRepository & ApiWatchlistRepository', () {
    test('Catalog and search only request instruments', () async {
      final paths = <String>[];
      final client = _makeApiClient((request) async {
        paths.add(request.url.path);
        return _jsonResponse({
          'success': true,
          'count': 10388,
          'results': [
            {'id': 10, 'trading_symbol': 'RELIANCE', 'exchange_code': 'NSE'},
          ],
        });
      });
      final repo = ApiMarketRepository(apiClient: client);
      addTearDown(repo.dispose);
      final overview = await repo.fetchOverview();
      await repo.searchRemote(query: 'RELIANCE');
      expect(overview.instruments.single.tradingSymbol, 'RELIANCE');
      expect(overview.instruments.single.hasQuote, isFalse);
      expect(paths, hasLength(2));
      expect(paths, everyElement(endsWith('/instruments/')));
    });

    test('failed catalog refresh recovers', () async {
      var fail = true;
      final client = _makeApiClient((request) async {
        if (fail)
          return _jsonResponse({'message': 'Unavailable'}, statusCode: 503);
        if (request.url.path.endsWith('/instruments/')) {
          return _jsonResponse([
            {'id': 10, 'trading_symbol': 'RELIANCE', 'exchange_code': 'NSE'},
          ]);
        }
        return _jsonResponse([]);
      });
      final repo = ApiMarketRepository(apiClient: client);
      final offline = await repo.fetchOverview();
      expect(offline.instruments, isEmpty);
      expect(offline.errorMessage, isNotNull);
      fail = false;
      final online = await repo.fetchOverview();
      expect(online.instruments, hasLength(1));
      expect(online.errorMessage, isNull);
    });

    test(
      'parses indices, instruments, quotes, candles, and watchlist operations',
      () async {
        var failNextRemoval = true;
        final watchlistItems = <Map<String, dynamic>>[
          <String, dynamic>{
            'id': 1,
            'instrument': 10,
            'trading_symbol': 'RELIANCE',
            'created_at': '2026-12-01T10:00:00Z',
          },
        ];
        final apiClient = _makeApiClient((request) async {
          if (request.url.path.endsWith('/market/indices/')) {
            return _jsonResponse(<Map<String, dynamic>>[
              <String, dynamic>{
                'symbol': 'NIFTY 50',
                'name': 'NIFTY 50',
                'last_value': '24350.25',
                'change': '112.40',
                'change_percent': '0.46',
              },
            ]);
          }
          if (request.url.path.endsWith('/api/v1/instruments/')) {
            return _jsonResponse(<String, dynamic>{
              'results': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 10,
                  'trading_symbol': 'RELIANCE',
                  'name': 'Reliance Industries Ltd.',
                  'exchange_code': 'NSE',
                  'instrument_type': 'EQ',
                  'lot_size': 1,
                  'is_tradable': true,
                },
                <String, dynamic>{
                  'id': 11,
                  'trading_symbol': 'TCS',
                  'name': 'Tata Consultancy Services Ltd.',
                  'exchange_code': 'NSE',
                  'instrument_type': 'EQ',
                  'lot_size': 1,
                  'is_tradable': true,
                },
              ],
            });
          }
          if (request.url.path.endsWith('/market/quotes/')) {
            return _jsonResponse(<Map<String, dynamic>>[
              <String, dynamic>{
                'instrument_id': 10,
                'last_price': '2945.00',
                'close_price': '2920.00',
                'provider': 'Kite Connect (local)',
                'quote_timestamp': '2026-12-18T15:59:08+05:30',
                'stale': true,
              },
              <String, dynamic>{
                'instrument_id': 11,
                'last_price': '100.00',
                'provider': 'MOCK_FEED',
              },
            ]);
          }
          if (request.url.path.endsWith('/market/candles/')) {
            return _jsonResponse(<String, dynamic>{
              'candles': <Map<String, dynamic>>[
                <String, dynamic>{
                  'timestamp': '2026-12-02T09:15:00Z',
                  'open': '2900',
                  'high': '2960',
                  'low': '2890',
                  'close': '2945',
                  'volume': 125000,
                  'source': 'Backend Historical Cache',
                },
              ],
              'indicators': <String, dynamic>{
                'sma_14': 2910.0,
                'ema_14': 2915.0,
                'rsi_14': 58.2,
              },
            });
          }
          if (request.url.path.endsWith('/market/watchlists/') &&
              request.method == 'GET') {
            return _jsonResponse(<Map<String, dynamic>>[
              <String, dynamic>{
                'id': 5,
                'name': 'My Watchlist',
                'is_default': true,
                'items': List<Map<String, dynamic>>.from(watchlistItems),
              },
            ]);
          }
          if (request.url.path.endsWith('/market/watchlists/5/instruments/') &&
              request.method == 'POST') {
            final body = jsonDecode(request.body) as Map<String, dynamic>;
            expect(body['instrument'], 11);
            watchlistItems.add(<String, dynamic>{
              'id': 2,
              'instrument': 11,
              'trading_symbol': 'TCS',
              'created_at': '2026-12-03T10:00:00Z',
            });
            expect(watchlistItems.length, 2);
            return _jsonResponse(<String, dynamic>{'id': 2}, statusCode: 201);
          }
          if (request.url.path.endsWith(
                '/market/watchlists/5/instruments/11/',
              ) &&
              request.method == 'DELETE') {
            if (failNextRemoval) {
              failNextRemoval = false;
              return _jsonResponse(<String, dynamic>{
                'success': false,
                'error': <String, dynamic>{
                  'code': 'INTERNAL_ERROR',
                  'message': 'Removal failed.',
                },
              }, statusCode: 500);
            }
            watchlistItems.removeWhere((item) => item['instrument'] == 11);
            return _jsonResponse(<String, dynamic>{'removed': true});
          }
          return _jsonResponse(<String, dynamic>{}, statusCode: 404);
        });

        final marketRepo = ApiMarketRepository(apiClient: apiClient);
        addTearDown(marketRepo.dispose);

        final overview = await marketRepo.fetchOverview();
        expect(overview.isSimulated, isFalse);
        expect(overview.indices, isEmpty);

        final reliance = marketRepo.findBySymbol('RELIANCE')!;
        final tcs = marketRepo.findBySymbol('TCS')!;
        expect(reliance.hasQuote, isFalse);
        expect(tcs.hasQuote, isFalse);

        final chart = await marketRepo.fetchChartData(
          'RELIANCE',
          ChartTimeframe.oneDay,
        );
        expect(chart.isSimulated, isFalse);
        expect(chart.candles.single.source, 'Backend Historical Cache');
        expect(chart.candles.single.close, 2945.0);
        expect(chart.indicators?.rsi14, 58.2);

        final watchlistRepo = ApiWatchlistRepository(
          apiClient: apiClient,
          marketRepository: marketRepo,
        );
        addTearDown(watchlistRepo.dispose);

        await watchlistRepo.load();
        expect(watchlistRepo.supportsRemove, isTrue);
        expect(watchlistRepo.isWatched('RELIANCE'), isTrue);

        await watchlistRepo.addInstrument('TCS');
        expect(watchlistRepo.errorMessage, isNull);
        expect(
          watchlistRepo.entries.map((e) => e.tradingSymbol).toList(),
          containsAll(<String>['RELIANCE', 'TCS']),
        );
        expect(watchlistRepo.isWatched('TCS'), isTrue);
        await expectLater(
          () => watchlistRepo.removeInstrument('TCS'),
          throwsA(isA<ApiException>()),
        );
        expect(watchlistRepo.isWatched('TCS'), isTrue);
        expect(watchlistRepo.entries, hasLength(2));
        expect(watchlistRepo.errorMessage, contains('Removal failed'));

        await watchlistRepo.removeInstrument('TCS');
        expect(watchlistRepo.isWatched('TCS'), isFalse);
        expect(watchlistRepo.isWatched('RELIANCE'), isTrue);
        expect(watchlistItems, hasLength(1));
      },
    );
  });

  group('ApiRecommendationRepository & ApiOrderRepository & ApiUserDashboardRepository', () {
    test('parses recommendations, handles 403 locked detail, executes & reconciles orders', () async {
      final apiClient = _makeApiClient((request) async {
        if (request.url.path.endsWith('/recommendations/')) {
          return _jsonResponse(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 50,
              'recommendation_code': 'REC-50',
              'title': 'NIFTY Covered Call',
              'description': 'Multi-leg options strategy',
              'rationale': 'Range-bound view',
              'strategy_type': 'BULLISH',
              'category': 'OPTIONS',
              'underlying_symbol': 'NIFTY',
              'exchange_code': 'NFO',
              'risk_level': 'MEDIUM',
              'validity': 'POSITIONAL',
              'status': 'PUBLISHED',
              'published_at': '2026-12-03T09:15:00Z',
              'legs': <Map<String, dynamic>>[
                <String, dynamic>{
                  'leg_number': 1,
                  'trading_symbol': 'NIFTY26DEC24500CE',
                  'exchange_code': 'NFO',
                  'transaction_type': 'BUY',
                  'product_type': 'NRML',
                  'quantity_type': 'LOTS',
                  'quantity_value': 1,
                  'lot_size': 75,
                  'order_type': 'MARKET',
                },
              ],
            },
          ]);
        }
        if (request.url.path.endsWith('/recommendations/50/')) {
          return _jsonResponse(<String, dynamic>{
            'success': false,
            'error': <String, dynamic>{
              'code': 'SUBSCRIPTION_REQUIRED',
              'message': 'Subscription tier required.',
            },
          }, statusCode: 403);
        }
        if (request.url.path.endsWith('/recommendations/50/execute/') &&
            request.method == 'POST') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          expect(body['execution_mode'], 'ASSISTED');
          expect(body['user_broker_account_id'], 21);
          expect(body['lots'], 2);
          return _jsonResponse(<String, dynamic>{
            'id': 700,
            'execution_code': 'EXEC-700',
            'strategy_name': 'NIFTY Covered Call',
            'underlying_symbol': 'NIFTY',
            'status': 'SUBMITTED',
            'recommendation': 50,
            'user_broker_account': 21,
            'broker_name': 'Zerodha Kite Connect',
            'legs': <Map<String, dynamic>>[
              <String, dynamic>{
                'leg_number': 1,
                'trading_symbol': 'NIFTY26DEC24500CE',
                'exchange_code': 'NFO',
                'transaction_type': 'BUY',
                'order_type': 'MARKET',
                'product_type': 'NRML',
                'requested_quantity': 150,
                'filled_quantity': 150,
                'average_fill_price': '125.00',
                'status': 'FILLED',
                'linked_order_id': '901',
              },
            ],
          }, statusCode: 201);
        }
        if (request.url.path.endsWith('/orders/')) {
          return _jsonResponse(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 901,
              'broker_order_id': 'ORD-901',
              'trading_symbol': 'NIFTY26DEC24500CE',
              'exchange_code': 'NFO',
              'transaction_type': 'BUY',
              'order_type': 'MARKET',
              'product_type': 'NRML',
              'quantity': 150,
              'filled_quantity': 150,
              'average_price': '125.00',
              'status': 'EXECUTED',
              'created_at': '2026-12-03T10:05:00Z',
              'updated_at': '2026-12-03T10:05:05Z',
            },
          ]);
        }
        if (request.url.path.endsWith('/executions/')) {
          return _jsonResponse(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 700,
              'execution_code': 'EXEC-700',
              'strategy_name': 'NIFTY Covered Call',
              'underlying_symbol': 'NIFTY',
              'status': 'COMPLETED',
              'legs': <Map<String, dynamic>>[],
            },
          ]);
        }
        if (request.url.path.endsWith('/executions/700/reconcile/') &&
            request.method == 'POST') {
          return _jsonResponse(<String, dynamic>{
            'id': 700,
            'execution_code': 'EXEC-700',
            'strategy_name': 'NIFTY Covered Call',
            'underlying_symbol': 'NIFTY',
            'status': 'COMPLETED',
            'legs': <Map<String, dynamic>>[],
          });
        }
        if (request.url.path.endsWith('/orders/901/cancel/') &&
            request.method == 'POST') {
          return _jsonResponse(<String, dynamic>{'status': 'CANCELLED'});
        }
        return _jsonResponse(<String, dynamic>{}, statusCode: 404);
      });

      final recRepo = ApiRecommendationRepository(apiClient: apiClient);
      addTearDown(recRepo.dispose);

      final recs = await recRepo.fetchRecommendations();
      expect(recs.single.isSimulatedDemo, isFalse);
      expect(recs.single.status, RecommendationStatus.published);

      final locked = await recRepo.fetchById(50);
      expect(locked?.isLocked, isTrue);

      final orderRepo = ApiOrderRepository(apiClient: apiClient);
      addTearDown(orderRepo.dispose);

      final execution = await orderRepo.executeRecommendation(
        recommendationId: 50,
        executionMode: 'ASSISTED',
        brokerAccountId: '21',
        lots: 2,
      );
      expect(execution.executionCode, 'EXEC-700');
      expect(orderRepo.orders.single.isDemo, isFalse);
      expect(orderRepo.trades.single.filledQuantity, 150);

      final reconciled = await orderRepo.reconcileExecution('700');
      expect(reconciled?.status, StrategyExecutionStatus.completed);
      expect(await orderRepo.cancelOrderAsync('901'), isTrue);
      expect(
        () => orderRepo.submitEquityOrder(
          const EquityOrderDraft(
            instrument: MarketInstrument(
              id: 11,
              tradingSymbol: 'INFY',
              underlyingSymbol: 'INFY',
              name: 'Infosys',
              exchangeCode: 'NSE',
              supportedExchanges: <String>['NSE'],
              category: InstrumentCategory.equity,
              instrumentType: 'EQ',
              segment: 'EQUITY',
              sector: 'IT',
              lastPrice: 1800,
              openPrice: 1795,
              highPrice: 1810,
              lowPrice: 1785,
              previousClose: 1790,
              volume: 10000,
              lotSize: 1,
            ),
            side: TradeSide.buy,
            exchangeCode: 'NSE',
            orderType: OrderType.market,
            productType: ProductType.cnc,
            quantity: 1,
          ),
        ),
        throwsUnsupportedError,
      );
    });

    test('ApiUserDashboardRepository distinguishes unavailable vs genuine portfolio values', () async {
      var connectedCount = 0;
      final requestPaths = <String>[];
      final apiClient = _makeApiClient((request) async {
        requestPaths.add(request.url.path);
        if (request.url.path.endsWith('/portfolio/')) {
          return _jsonResponse(<String, dynamic>{
            'invested_value': '0.00',
            'current_value': '0.00',
            'realized_pnl': '0.00',
            'unrealized_pnl': '0.00',
            'total_pnl': '0.00',
            'holdings_count': 0,
            'positions_count': 0,
            'connected_broker_count': connectedCount,
          });
        }
        return _jsonResponse(const <dynamic>[]);
      });

      final repo = ApiUserDashboardRepository(apiClient: apiClient);

      final unlinked = await repo.fetchDashboard();
      expect(unlinked.isDemo, isFalse);
      expect(unlinked.summary.hasData, isFalse);
      expect(unlinked.performanceByTimeframe, isEmpty);

      connectedCount = 1;
      final linkedZero = await repo.fetchDashboard();
      expect(linkedZero.summary.hasData, isTrue);
      expect(linkedZero.summary.totalInvested, 0.0);
      expect(requestPaths, isNotEmpty);
      expect(requestPaths.where((path) => path.contains('/market/')), isEmpty);
    });

    test('ApiOrderRepository parses Backend BrokerOrderSerializer, TradeExecutionSerializer, fills, and /portfolio/pnl/', () async {
      final apiClient = _makeApiClient((request) async {
        if (request.url.path.endsWith('/orders/')) {
          return _jsonResponse(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 910,
              'broker_order_id': 'KITE-910',
              'trading_symbol': 'NIFTY26DEC24500CE',
              'instrument_name': 'NIFTY Dec 24500 CE',
              'exchange_code': 'NFO',
              'transaction_type': 'BUY',
              'order_type': 'LIMIT',
              'product_type': 'NRML',
              'quantity': 150,
              'filled_quantity': 75,
              'price': '120.50',
              'average_price': '120.00',
              'order_status': 'PARTIALLY_FILLED',
              'submitted_at': '2026-12-03T10:00:00Z',
              'updated_at': '2026-12-03T10:02:00Z',
              'trade_execution': 710,
              'trade_execution_leg': 7101,
              'leg_number': 1,
              'user_broker_account': 21,
              'broker_code': 'ZERODHA',
              'account_alias': 'Primary Zerodha',
              'fills': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 5001,
                  'broker_trade_id': 'TRD-5001',
                  'fill_quantity': 75,
                  'fill_price': '120.00',
                  'brokerage': '20.00',
                  'charges': '5.50',
                  'exchange_timestamp': '2026-12-03T10:01:30Z',
                },
              ],
            },
          ]);
        }
        if (request.url.path.endsWith('/executions/')) {
          return _jsonResponse(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 710,
              'execution_code': 'EXE-710',
              'recommendation': 55,
              'recommendation_code': 'REC-55',
              'execution_mode': 'ASSISTED',
              'execution_status': 'PARTIALLY_EXECUTED',
              'initiated_at': '2026-12-03T10:00:00Z',
              'user_broker_account': 21,
              'broker_code': 'ZERODHA',
              'account_alias': 'Primary Zerodha',
              'total_lots': 2,
              'remarks': 'Leg 2 awaiting limit price',
              'recommendation_snapshot': <String, dynamic>{
                'title': 'NIFTY Iron Condor',
                'underlying_symbol': 'NIFTY',
                'expiry_date': '2026-12-31',
                'version': 3,
              },
              'legs': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 7101,
                  'leg_number': 1,
                  'trading_symbol': 'NIFTY26DEC24500CE',
                  'exchange_code': 'NFO',
                  'transaction_type': 'BUY',
                  'order_type': 'LIMIT',
                  'product_type': 'NRML',
                  'requested_quantity': 150,
                  'execution_status': 'PARTIALLY_FILLED',
                  'filled_quantity': 75,
                  'average_fill_price': '120.00',
                  'limit_price': '120.50',
                  'remarks': 'Partial fill at NSE',
                },
              ],
            },
          ]);
        }
        if (request.url.path.endsWith('/portfolio/pnl/')) {
          return _jsonResponse(<String, dynamic>{
            'strategies': <Map<String, dynamic>>[
              <String, dynamic>{
                'trade_execution': 710,
                'net_realized_pnl': '450.25',
                'unrealized_pnl': '-125.00',
                'brokerage': '20.00',
                'exchange_charges': '3.00',
                'stt': '1.50',
                'stamp_duty': '0.50',
                'gst': '0.50',
              },
            ],
          });
        }
        return _jsonResponse(<String, dynamic>{}, statusCode: 404);
      });

      final repo = ApiOrderRepository(apiClient: apiClient);
      addTearDown(repo.dispose);

      await repo.refresh();
      expect(repo.hasLoaded, isTrue);
      expect(repo.errorMessage, isNull);

      final order = repo.orders.single;
      expect(order.status, OrderStatus.partiallyFilled);
      expect(order.submittedAt.toUtc(), DateTime.utc(2026, 12, 3, 10, 0));
      expect(order.brokerAccountLabel, 'Primary Zerodha');

      final fill = repo.trades.single;
      expect(fill.tradeId, 'TRD-5001');
      expect(fill.filledQuantity, 75);
      expect(fill.fillPrice, 120.0);
      expect(fill.charges, 25.5);

      final exec = repo.strategyExecutions.single;
      expect(exec.status, StrategyExecutionStatus.partiallyExecuted);
      expect(exec.recommendationCode, 'REC-55');
      expect(exec.recommendationVersion, 3);
      expect(exec.actualRealizedPnl, 450.25);
      expect(exec.actualUnrealizedPnl, -125.0);
      expect(exec.legs.single.status, StrategyLegStatus.partiallyFilled);
      expect(exec.legs.single.requestedQuantity, 150);
      expect(exec.legs.single.filledQuantity, 75);
      expect(exec.legs.single.remarks, 'Partial fill at NSE');
    });
  });

  group('ApiNotificationRepository', () {
    test('loads notifications, marks single and category-visible items read, and manages preferences', () async {
      final readIds = <int>{};
      final apiClient = _makeApiClient((request) async {
        if (request.url.path.endsWith('/notifications/') &&
            request.method == 'GET') {
          return _jsonResponse(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 1,
              'notification_type': 'NEW_SUGGESTION',
              'title': 'New Bull Call Spread',
              'body': 'Check NIFTY strategy',
              'payload': <String, dynamic>{'recommendation_id': 102},
              'read_at': readIds.contains(1) ? '2026-12-03T10:15:00Z' : null,
              'created_at': '2026-12-03T09:00:00Z',
            },
            <String, dynamic>{
              'id': 2,
              'notification_type': 'EXECUTION_STATUS',
              'title': 'Execution Completed',
              'body': 'EXE-100 filled',
              'payload': <String, dynamic>{'execution_id': 'EXE-100'},
              'read_at': readIds.contains(2) ? '2026-12-03T10:15:00Z' : null,
              'created_at': '2026-12-03T09:10:00Z',
            },
            <String, dynamic>{
              'id': 3,
              'notification_type': 'BROKER_SESSION',
              'title': 'Token Expiring',
              'body': 'Reconnect Zerodha',
              'payload': <String, dynamic>{},
              'read_at': '2026-12-03T08:00:00Z',
              'created_at': '2026-12-03T07:00:00Z',
            },
          ]);
        }
        if (request.url.path.endsWith('/notifications/1/read/') &&
            request.method == 'POST') {
          readIds.add(1);
          return _jsonResponse(<String, dynamic>{
            'id': 1,
            'notification_type': 'NEW_SUGGESTION',
            'title': 'New Bull Call Spread',
            'body': 'Check NIFTY strategy',
            'payload': <String, dynamic>{'recommendation_id': 102},
            'read_at': '2026-12-03T10:15:00Z',
            'created_at': '2026-12-03T09:00:00Z',
          });
        }
        if (request.url.path.endsWith('/notifications/2/read/') &&
            request.method == 'POST') {
          readIds.add(2);
          return _jsonResponse(<String, dynamic>{
            'id': 2,
            'notification_type': 'EXECUTION_STATUS',
            'title': 'Execution Completed',
            'body': 'EXE-100 filled',
            'payload': <String, dynamic>{'execution_id': 'EXE-100'},
            'read_at': '2026-12-03T10:16:00Z',
            'created_at': '2026-12-03T09:10:00Z',
          });
        }
        if (request.url.path.endsWith('/notifications/preferences/') &&
            request.method == 'GET') {
          return _jsonResponse(<Map<String, dynamic>>[
            <String, dynamic>{
              'id': 10,
              'channel': 'IN_APP',
              'event_type': 'NEW_SUGGESTION',
              'enabled': true,
            },
            <String, dynamic>{
              'id': 11,
              'channel': 'EMAIL',
              'event_type': 'EXECUTION_STATUS',
              'enabled': false,
            },
          ]);
        }
        if (request.url.path.endsWith('/notifications/preferences/') &&
            request.method == 'PUT') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          return _jsonResponse(<String, dynamic>{
            'id': 12,
            'channel': body['channel'],
            'event_type': body['event_type'],
            'enabled': body['enabled'],
            'updated_at': '2026-12-03T10:20:00Z',
          });
        }
        return _jsonResponse(<String, dynamic>{}, statusCode: 404);
      });

      final repo = ApiNotificationRepository(apiClient: apiClient);
      addTearDown(repo.dispose);

      await repo.refresh();
      expect(repo.hasLoaded, isTrue);
      expect(repo.notifications, hasLength(3));
      expect(repo.unreadCount, 2);
      expect(
        repo.filtered(NotificationCategory.suggestions).single.recommendationId,
        102,
      );
      expect(
        repo.filtered(NotificationCategory.trades).single.executionId,
        'EXE-100',
      );
      expect(repo.filtered(NotificationCategory.account), hasLength(1));

      expect(await repo.markAsRead(1), isTrue);
      expect(repo.unreadCount, 1);

      await repo.markAllVisibleAsRead(NotificationCategory.trades);
      expect(repo.unreadCount, 0);

      await repo.loadPreferences();
      expect(
        repo.isPreferenceEnabled(
          NotificationPreferenceChannel.inApp,
          'NEW_SUGGESTION',
        ),
        isTrue,
      );
      expect(
        repo.isPreferenceEnabled(
          NotificationPreferenceChannel.email,
          'EXECUTION_STATUS',
        ),
        isFalse,
      );

      final saved = await repo.updatePreference(
        channel: NotificationPreferenceChannel.email,
        eventType: 'EXECUTION_STATUS',
        enabled: true,
      );
      expect(saved, isTrue);
      expect(
        repo.isPreferenceEnabled(
          NotificationPreferenceChannel.email,
          'EXECUTION_STATUS',
        ),
        isTrue,
      );
    });

    test('surfaces errors cleanly and supports clearError', () async {
      final apiClient = _makeApiClient(
        (request) async => _jsonResponse(<String, dynamic>{
          'detail': 'Notifications service unavailable',
        }, statusCode: 503),
      );
      final repo = ApiNotificationRepository(apiClient: apiClient);
      addTearDown(repo.dispose);

      await repo.refresh();
      expect(repo.errorMessage, isNotNull);
      repo.clearError();
      expect(repo.errorMessage, isNull);
    });
  });
}
