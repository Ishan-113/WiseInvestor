import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/portfolio/data/api_broker_portfolio_repository.dart';
import 'package:wise_investor/apps/user/portfolio/data/broker_portfolio_repository.dart';
import 'package:wise_investor/apps/user/portfolio/models/broker_portfolio_models.dart';
import 'package:wise_investor/apps/user/portfolio/widgets/broker_portfolio_workspace.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

final _fixed = DateTime(2026, 12, 21, 9);

ConnectedBrokerAccount _account(String id, int tenant) =>
    ConnectedBrokerAccount(
      id: id,
      organizationId: tenant,
      brokerCode: 'ZERODHA',
      brokerName: 'Fixture Broker',
      brokerClientId: 'FIXTURE-$id',
      accountAlias: 'Fixture $id',
      status: BrokerAccountStatus.connected,
      lastAuthenticatedAt: _fixed,
      lastSyncAt: _fixed,
      availableDemoMargin: 100,
      isSimulated: true,
    );

class _PulsingBrokerRepo extends MockBrokerRepository {
  _PulsingBrokerRepo(List<ConnectedBrokerAccount> initial)
    : _visible = initial,
      super(initialAccounts: initial, clock: () => _fixed);

  List<ConnectedBrokerAccount> _visible;

  @override
  List<ConnectedBrokerAccount> get accounts => List.unmodifiable(_visible);

  void pulse() => notifyListeners();

  void replaceAccounts(List<ConnectedBrokerAccount> next) {
    _visible = next;
    pulse();
  }
}

class _CountingApiPortfolioRepo extends ApiBrokerPortfolioRepository {
  _CountingApiPortfolioRepo({required ApiClient apiClient})
    : super(apiClient: apiClient, organizationId: 42, clock: () => _fixed);

  int fetches = 0;
  int cacheLookups = 0;

  @override
  BrokerAccountPortfolioSnapshot? getSnapshotForAccount(
    ConnectedBrokerAccount account,
  ) {
    cacheLookups++;
    return super.getSnapshotForAccount(account);
  }

  @override
  Future<BrokerAccountPortfolioSnapshot> fetchPortfolioForAccount(
    ConnectedBrokerAccount account,
  ) {
    fetches++;
    return super.fetchPortfolioForAccount(account);
  }
}

class _DeferredRead {
  _DeferredRead(this.account);

  final ConnectedBrokerAccount account;
  final gate = Completer<BrokerAccountPortfolioSnapshot>();
}

class _DeferredPortfolioRepo implements BrokerPortfolioRepository {
  final reads = <_DeferredRead>[];
  final _fixture = MockBrokerPortfolioRepository(clock: () => _fixed);
  BrokerAccountPortfolioSnapshot? cached;

  @override
  BrokerAccountPortfolioSnapshot? getSnapshotForAccount(
    ConnectedBrokerAccount account,
  ) => cached;

  @override
  Future<BrokerAccountPortfolioSnapshot> fetchPortfolioForAccount(
    ConnectedBrokerAccount account,
  ) {
    final read = _DeferredRead(account);
    reads.add(read);
    return read.gate.future;
  }

  void complete(int index, String marker) {
    final read = reads[index];
    read.gate.complete(snapshot(read.account, marker));
  }

  BrokerAccountPortfolioSnapshot snapshot(
    ConnectedBrokerAccount account,
    String marker,
  ) {
    final sample = _fixture.getSnapshotForAccount(account)!;
    return BrokerAccountPortfolioSnapshot(
      account: account,
      holdings: [
        BrokerHoldingItem(
          id: marker,
          brokerAccountId: account.id,
          brokerCode: account.brokerCode,
          tradingSymbol: marker,
          instrumentName: 'Synthetic $marker',
          exchangeCode: 'NSE',
          quantity: 1,
          averagePrice: 100,
          currentPrice: 101,
          isSimulated: true,
        ),
      ],
      positions: [],
      funds: sample.funds,
      lastSyncedAt: _fixed,
      isSimulated: true,
    );
  }

  void fail(int index) {
    reads[index].gate.completeError(StateError('Synthetic read error'));
  }
}

Widget _host(
  BrokerConnectionRepository broker,
  BrokerPortfolioRepository portfolio,
) => MaterialApp(
  theme: UserTheme.light,
  home: Scaffold(
    body: SingleChildScrollView(
      child: BrokerPortfolioWorkspace(
        brokerRepository: broker,
        portfolioRepository: portfolio,
      ),
    ),
  ),
);

void main() {
  testWidgets('one pending portfolio fan-out survives repeated broker notices', (
    tester,
  ) async {
    final broker = _PulsingBrokerRepo([_account('1', 42)]);
    final auth = FakeAuthService(
      initialSession: FakeAuthService.authenticatedSession(),
    );
    final release = Completer<void>();
    final requests = <String>[];
    var responseBytes = 0;
    var explicitSyncs = 0;
    final responses = <String, Object>{
      '/api/v1/portfolio/holdings/': [
        {
          'id': 11,
          'trading_symbol': 'FIXTURE',
          'instrument_name': 'Synthetic fixture',
          'quantity': 1,
          'average_price': 100,
          'current_price': 101,
        },
      ],
      '/api/v1/portfolio/positions/': [],
      '/api/v1/brokers/accounts/1/funds/': {'available_cash': 100},
    };
    final httpClient = MockClient((request) async {
      expect(
        request.headers.entries
            .singleWhere((e) => e.key.toLowerCase() == 'x-organization-id')
            .value,
        '42',
      );
      final path = request.url.path;
      if (request.method == 'POST') {
        expect(path, '/api/v1/portfolio/sync/');
        explicitSyncs++;
        return http.Response('{}', 200);
      }
      expect(request.method, 'GET');
      requests.add(path);
      final response = jsonEncode(responses[path]!);
      await release.future;
      responseBytes += utf8.encode(response).length;
      return http.Response(
        response,
        200,
        headers: {'content-type': 'application/json'},
      );
    });
    final client = ApiClient(
      config: const AppConfig(
        environment: AppEnvironment.development,
        flavor: AppFlavor.user,
        apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        enableLogging: false,
      ),
      authService: auth,
      client: httpClient,
    );
    final repo = _CountingApiPortfolioRepo(apiClient: client);
    addTearDown(broker.dispose);
    addTearDown(auth.dispose);
    addTearDown(httpClient.close);

    await tester.pumpWidget(_host(broker, repo));
    await tester.pump();
    final initial = requests.length;
    for (var i = 0; i < 5; i++) {
      broker.pulse();
      await tester.pump(const Duration(milliseconds: 1));
    }
    final beforeRelease = requests.length;
    release.complete();
    await tester.pumpAndSettle();

    final singleFanoutBytes = responses.values.fold<int>(
      0,
      (sum, value) => sum + utf8.encode(jsonEncode(value)).length,
    );
    print(
      'PORTFOLIO_NOTIFY_FIXTURE initial=$initial pending=$beforeRelease '
              'requests=' +
          requests.length.toString() +
          ' response_bytes=$responseBytes single_fanout_bytes=$singleFanoutBytes'
              ' fetches=' +
          repo.fetches.toString() +
          ' cache_lookups=' +
          repo.cacheLookups.toString(),
    );
    expect(find.text('FIXTURE'), findsWidgets);
    expect(initial, 3);
    expect(beforeRelease, 3);
    expect(requests.length, 3);
    expect(responseBytes, singleFanoutBytes);
    expect(repo.fetches, 1);
    expect(repo.cacheLookups, 1);

    // The explicit action must not be served from the pending/cached read.
    await tester.tap(find.text('Sync Portfolio'));
    await tester.pumpAndSettle();
    expect(explicitSyncs, 1);
    expect(repo.fetches, 2);
    expect(requests.length, 6);
    expect(responseBytes, singleFanoutBytes * 2);
  });

  testWidgets('deferred repository is not fetched up to six times', (
    tester,
  ) async {
    final broker = _PulsingBrokerRepo([_account('1', 42)]);
    final repo = _DeferredPortfolioRepo();
    addTearDown(broker.dispose);

    await tester.pumpWidget(_host(broker, repo));
    for (var i = 0; i < 5; i++) {
      broker.pulse();
      await tester.pump(const Duration(milliseconds: 1));
    }
    final observed = repo.reads.length;
    for (var i = 0; i < observed; i++) {
      repo.complete(i, 'SAME_PAYLOAD');
    }
    await tester.pumpAndSettle();
    print('PORTFOLIO_DEFERRED_FIXTURE reads=$observed');
    expect(find.text('SAME_PAYLOAD'), findsWidgets);
    expect(observed, 1);
  });

  testWidgets('A to B to A ignores both superseded read completions', (
    tester,
  ) async {
    final a = _account('1', 42);
    final b = _account('2', 42);
    final broker = _PulsingBrokerRepo([a]);
    final repo = _DeferredPortfolioRepo();
    addTearDown(broker.dispose);

    await tester.pumpWidget(_host(broker, repo));
    broker.replaceAccounts([b]);
    await tester.pump();
    broker.replaceAccounts([a]);
    await tester.pump();
    expect(repo.reads.length, 3);

    repo.complete(2, 'LATEST');
    await tester.pumpAndSettle();
    expect(find.text('LATEST'), findsWidgets);
    repo.complete(0, 'STALE');
    repo.fail(1);
    await tester.pumpAndSettle();
    expect(find.text('LATEST'), findsWidgets);
    expect(find.text('STALE'), findsNothing);
    expect(find.text('Sync Warning'), findsNothing);
  });

  testWidgets('replacing repository ignores older read with same account ID', (
    tester,
  ) async {
    final broker = _PulsingBrokerRepo([_account('1', 42)]);
    final first = _DeferredPortfolioRepo();
    final second = _DeferredPortfolioRepo();
    addTearDown(broker.dispose);

    await tester.pumpWidget(_host(broker, first));
    await tester.pumpWidget(_host(broker, second));
    expect(second.reads.length, 1);
    second.complete(0, 'CURRENT');
    await tester.pumpAndSettle();
    first.complete(0, 'OLD_REPO');
    await tester.pumpAndSettle();
    expect(find.text('CURRENT'), findsWidgets);
    expect(find.text('OLD_REPO'), findsNothing);
  });

  testWidgets('same ID in different tenant must not share pending read', (
    tester,
  ) async {
    final broker = _PulsingBrokerRepo([_account('1', 42)]);
    final repo = _DeferredPortfolioRepo();
    addTearDown(broker.dispose);

    await tester.pumpWidget(_host(broker, repo));
    broker.replaceAccounts([_account('1', 43)]);
    await tester.pump();
    expect(repo.reads.length, 2);
    expect(repo.reads[1].account.organizationId, 43);

    repo.complete(1, 'CURRENT_TENANT');
    await tester.pumpAndSettle();
    repo.complete(0, 'OLD_TENANT');
    await tester.pumpAndSettle();
    expect(find.text('CURRENT_TENANT'), findsWidgets);
    expect(find.text('OLD_TENANT'), findsNothing);
  });

  testWidgets('mismatched cached tenant and credential never paints', (
    tester,
  ) async {
    final current = _account('1', 42).copyWith(credentialVersion: 1);
    final broker = _PulsingBrokerRepo([current]);
    final repo = _DeferredPortfolioRepo();
    repo.cached = repo.snapshot(_account('1', 43), 'WRONG_SCOPE');
    addTearDown(broker.dispose);

    await tester.pumpWidget(_host(broker, repo));
    await tester.pump();
    expect(find.text('WRONG_SCOPE'), findsNothing);
    expect(repo.reads.length, 1);
    repo.complete(0, 'CURRENT_SCOPE');
    await tester.pumpAndSettle();
    expect(find.text('CURRENT_SCOPE'), findsWidgets);
  });

  testWidgets('credential rotation and disconnect supersede pending reads', (
    tester,
  ) async {
    final first = _account('1', 42);
    final broker = _PulsingBrokerRepo([first]);
    final repo = _DeferredPortfolioRepo();
    addTearDown(broker.dispose);

    await tester.pumpWidget(_host(broker, repo));
    broker.replaceAccounts([first.copyWith(credentialVersion: 1)]);
    await tester.pump();
    expect(repo.reads.length, 2);
    expect(repo.reads[1].account.credentialVersion, 1);
    repo.complete(0, 'EXPIRED');
    await tester.pump();
    expect(find.text('EXPIRED'), findsNothing);
    broker.replaceAccounts([]);
    await tester.pump();
    repo.complete(1, 'DISCONNECTED');
    await tester.pumpAndSettle();
    expect(find.text('No Broker Account Connected'), findsOneWidget);
    expect(find.text('DISCONNECTED'), findsNothing);
  });

  testWidgets(
    'listener can recover failed read and explicit refresh still runs',
    (tester) async {
      final broker = _PulsingBrokerRepo([_account('1', 42)]);
      final repo = _DeferredPortfolioRepo();
      addTearDown(broker.dispose);

      await tester.pumpWidget(_host(broker, repo));
      repo.fail(0);
      await tester.pumpAndSettle();
      expect(find.text('Unable to Load Broker Portfolio'), findsOneWidget);
      broker.pulse();
      await tester.pump();
      expect(repo.reads.length, 2);
      repo.complete(1, 'RECOVERED');
      await tester.pumpAndSettle();
      expect(find.text('RECOVERED'), findsWidgets);

      await tester.tap(find.text('Refresh Portfolio'));
      await tester.pump();
      expect(repo.reads.length, 3);
      broker.pulse();
      await tester.pump();
      expect(repo.reads.length, 3);
      repo.complete(2, 'REFRESHED');
      await tester.pumpAndSettle();
      expect(find.text('REFRESHED'), findsWidgets);
      expect(find.text('RECOVERED'), findsNothing);
    },
  );
}
