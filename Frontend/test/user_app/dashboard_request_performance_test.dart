import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:wise_investor/apps/user/account/data/api_broker_repository.dart';
import 'package:wise_investor/apps/user/dashboard/data/api_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/trading/data/api_order_repository.dart';
import 'package:wise_investor/core/config/app_environment.dart';
import 'package:wise_investor/core/network/api_client.dart';

import '../support/fake_auth_service.dart';

ApiClient clientFor(Future<http.Response> Function(http.Request) handler) =>
    ApiClient(
      config: const AppConfig(
        environment: AppEnvironment.development,
        flavor: AppFlavor.user,
        apiBaseUrl: 'http://127.0.0.1:8000/api/v1',
        enableLogging: false,
      ),
      authService: FakeAuthService(
        initialSession: FakeAuthService.authenticatedSession(),
      ),
      client: MockClient(handler),
    );
http.Response response(Object data) => http.Response(
  jsonEncode(data),
  200,
  headers: {'content-type': 'application/json'},
);

void main() {
  test('dashboard bootstrap has one request per shared list and no serialized secondary requests', () async {
    final times = <int>[];
    final brokerTimes = <int>[];
    final orderTimes = <int>[];
    for (var run = 0; run < 3; run++) {
      final calls = <String>[];
      final client = clientFor((r) async {
        final endpoint = r.url.path.replaceFirst('/api/v1/', '');
        calls.add(endpoint);
        await Future<void>.delayed(const Duration(milliseconds: 40));
        return response(switch (endpoint) {
          'brokers/limits/' => {'max_accounts': 2, 'remaining_accounts': 2},
          'portfolio/pnl/' || 'portfolio/' => <String, dynamic>{},
          _ => <dynamic>[],
        });
      });
      final broker = ApiBrokerConnectionRepository(
        apiClient: client,
        organizationId: 42,
      );
      final dashboard = ApiUserDashboardRepository(
        apiClient: client,
        organizationId: 42,
      );
      final orders = ApiOrderRepository(apiClient: client, organizationId: 42);
      final sw = Stopwatch()..start();
      await Future.wait<dynamic>([
        broker.refresh().then((_) => brokerTimes.add(sw.elapsedMilliseconds)),
        orders.refresh().then((_) => orderTimes.add(sw.elapsedMilliseconds)),
        dashboard.fetchDashboard(),
      ]);
      times.add(sw.elapsedMilliseconds);
      expect(broker.hasLoaded, isTrue);
      expect(broker.accountLimits?.maxAccounts, 2);
      expect(orders.hasLoaded, isTrue);
      expect(calls.where((s) => s == 'orders/').length, 1);
      expect(calls.where((s) => s == 'brokers/accounts/').length, 1);
      expect(calls.length, 9);
      broker.dispose();
      orders.dispose();
    }
    print(
      'DASHBOARD bootstrap (ms): $times; broker: $brokerTimes; orders: $orderTimes',
    );
  });

  test(
    'shared reads cannot cross tenant or auth generation and are not cached',
    () async {
      final requested = <String>[];
      final gate = Completer<void>();
      final client = clientFor((r) async {
        requested.add(r.headers['X-Organization-ID'] ?? '-');
        await gate.future;
        return response([
          {'id': requested.length},
        ]);
      });
      Future<dynamic> fetch(int org) => client.get(
        'brokers/accounts/',
        headers: {'X-Organization-ID': '$org'},
      );
      final a = fetch(42);
      final duplicate = fetch(42);
      final otherTenant = fetch(43);
      client.authService.updateSession(
        FakeAuthService.authenticatedSession(email: 'new@example.com'),
      );
      final newSession = fetch(42);
      gate.complete();
      final result = await Future.wait([a, duplicate, otherTenant, newSession]);
      expect(requested, ['42', '43', '42']);
      expect(identical(result[0], result[1]), isFalse);
      (result[0] as List).clear();
      expect(result[1], isNotEmpty);
      await fetch(42);
      expect(requested.length, 4);
    },
  );

  test('write invalidates any pending shared list response', () async {
    final release = Completer<void>();
    var gets = 0;
    final client = clientFor((r) async {
      if (r.method != 'GET') return response({});
      final index = ++gets;
      if (index == 1) await release.future;
      return response([index]);
    });
    final older = client.get('orders/');
    await client.post('orders/example/cancel/');
    expect(await client.get('orders/'), [2]);
    release.complete();
    expect(await older, [1]);
    expect(await client.get('orders/'), [3]);
  });

  test('failed shared read does not poison the next attempt', () async {
    var count = 0;
    final client = clientFor((r) async {
      if (++count == 1) return http.Response('error', 503);
      return response([1]);
    });
    final first = client.get('orders/');
    final second = client.get('orders/');
    await Future.wait([
      expectLater(first, throwsA(anything)),
      expectLater(second, throwsA(anything)),
    ]);
    expect(count, 1);
    expect(await client.get('orders/'), [1]);
    expect(count, 2);
  });

  // Each account/catalog/limits payload identifies its refresh scope. Gates
  // establish actual completion order rather than relying on timing delays.
  http.Response brokerResponse(http.Request r, int id) =>
      response(switch (r.url.path) {
        '/api/v1/brokers/' => [
          {'broker_code': 'BROKER$id', 'broker_name': 'Broker $id'},
        ],
        '/api/v1/brokers/accounts/' => [
          {'id': id, 'broker_code': 'BROKER$id', 'is_connected': true},
        ],
        '/api/v1/brokers/limits/' => {
          'max_accounts': id,
          'remaining_accounts': id,
        },
        _ => throw StateError('Unexpected mock endpoint: ${r.url.path}'),
      });

  for (final oldFails in [false, true]) {
    test(
      'late tenant A ${oldFails ? "failure" : "success"} cannot replace tenant B',
      () async {
        final startedA = Completer<void>();
        final startedB = Completer<void>();
        final releaseA = Completer<void>();
        final releaseB = Completer<void>();
        var countA = 0, countB = 0;
        var org = 42;
        final client = clientFor((r) async {
          final id = int.parse(r.headers['X-Organization-ID']!);
          if (id == 42) {
            if (++countA == 3) startedA.complete();
            await releaseA.future;
            if (oldFails && r.url.path.endsWith('/accounts/'))
              return http.Response('error', 503);
          } else {
            if (++countB == 3) startedB.complete();
            await releaseB.future;
          }
          return brokerResponse(r, id);
        });
        final repo = ApiBrokerConnectionRepository(
          apiClient: client,
          organizationIdProvider: () => org,
        );
        addTearDown(repo.dispose);
        final first = repo.refresh();
        await startedA.future;
        org = 43;
        expect(repo.accounts, isEmpty);
        final second = repo.refresh();
        await startedB.future;
        if (oldFails) {
          releaseA.complete();
          await first;
          expect(repo.isLoading, isTrue);
          expect(repo.errorMessage, isNull);
          expect(repo.accounts, isEmpty);
          releaseB.complete();
          await second;
        } else {
          releaseB.complete();
          await second;
          expect(repo.accounts.single.id, '43');
          releaseA.complete();
          await first;
        }
        expect(repo.accounts.single.id, '43');
        expect(repo.availableBrokers.single.brokerCode, 'BROKER43');
        expect(repo.accountLimits?.maxAccounts, 43);
        expect(repo.hasLoaded, isTrue);
        expect(repo.isLoading, isFalse);
        expect(repo.errorMessage, isNull);
      },
    );
  }

  test('same-org overlapping refresh requests new list data; completed data is not cached', () async {
    final started = Completer<void>();
    final release = Completer<void>();
    final counts = <String, int>{};
    final client = clientFor((r) async {
      final count = counts.update(r.url.path, (v) => v + 1, ifAbsent: () => 1);
      if (count == 1) {
        if (counts.length == 3) started.complete();
        await release.future;
      }
      return brokerResponse(r, count);
    });
    final repo = ApiBrokerConnectionRepository(
      apiClient: client,
      organizationId: 42,
    );
    addTearDown(repo.dispose);
    final first = repo.refresh();
    await started.future;
    await repo.refresh();
    expect(repo.accounts.single.id, '2');
    expect(repo.accountLimits?.maxAccounts, 2);
    release.complete();
    await first;
    expect(repo.accounts.single.id, '2');
    expect(repo.availableBrokers.single.brokerCode, 'BROKER2');
    await repo.refresh();
    expect(repo.accounts.single.id, '3');
    expect(counts.values, everyElement(3));
  });

  test('logout immediately hides prior broker scope and discards an in-flight refresh', () async {
    final started = Completer<void>();
    final release = Completer<void>();
    final counts = <String, int>{};
    var pending = 0;
    final client = clientFor((r) async {
      final count = counts.update(r.url.path, (v) => v + 1, ifAbsent: () => 1);
      if (count == 2) {
        if (++pending == 3) started.complete();
        await release.future;
      }
      return brokerResponse(r, count);
    });
    final repo = ApiBrokerConnectionRepository(
      apiClient: client,
      organizationId: 42,
    );
    addTearDown(repo.dispose);
    await repo.refresh();
    expect(repo.accounts.single.id, '1');
    final old = repo.refresh();
    await started.future;
    await client.authService.clearSession();
    expect(repo.accounts, isEmpty);
    expect(repo.availableBrokers, isEmpty);
    expect(repo.accountLimits, isNull);
    expect(repo.hasLoaded, isFalse);
    expect(repo.isLoading, isFalse);
    client.authService.updateSession(
      FakeAuthService.authenticatedSession(email: 'replacement@example.com'),
    );
    await repo.refresh();
    release.complete();
    await old;
    expect(repo.accounts.single.id, '3');
    expect(repo.availableBrokers.single.brokerCode, 'BROKER3');
    expect(repo.accountLimits?.maxAccounts, 3);
    expect(repo.isLoading, isFalse);
    expect(repo.errorMessage, isNull);
  });

  test('order refresh discards late prior-session rows after logout and replacement', () async {
    final started = Completer<void>();
    final release = Completer<void>();
    final counts = <String, int>{};
    var pending = 0;
    final client = clientFor((r) async {
      final count = counts.update(r.url.path, (v) => v + 1, ifAbsent: () => 1);
      if (count == 2) {
        if (++pending == 3) started.complete();
        await release.future;
      }
      return response(switch (r.url.path) {
        '/api/v1/orders/' => [
          {'id': count, 'trading_symbol': 'TEST$count'},
        ],
        '/api/v1/portfolio/pnl/' => {'strategies': []},
        _ => <dynamic>[],
      });
    });
    final repo = ApiOrderRepository(apiClient: client);
    addTearDown(repo.dispose);
    await repo.refresh();
    expect(repo.orders.single.id, '1');
    final old = repo.refresh();
    await started.future;
    await client.authService.clearSession();
    expect(repo.orders, isEmpty);
    expect(repo.strategyExecutions, isEmpty);
    expect(repo.trades, isEmpty);
    expect(repo.isLoading, isFalse);
    expect(repo.hasLoaded, isFalse);
    client.authService.updateSession(
      FakeAuthService.authenticatedSession(email: 'replacement@example.com'),
    );
    await repo.refresh();
    release.complete();
    await old;
    expect(repo.orders.single.id, '3');
    expect(repo.isLoading, isFalse);
    expect(repo.errorMessage, isNull);
  });

  test('profile-only metadata updates preserve loaded lists but invalidate older refreshes', () async {
    final client = clientFor((r) async {
      if (r.url.path.contains('/brokers/')) return brokerResponse(r, 42);
      return response(switch (r.url.path) {
        '/api/v1/orders/' => [
          {'id': 1, 'trading_symbol': 'TEST'},
        ],
        '/api/v1/portfolio/pnl/' => {'strategies': []},
        _ => <dynamic>[],
      });
    });
    final brokers = ApiBrokerConnectionRepository(
      apiClient: client,
      organizationId: 42,
    );
    final orders = ApiOrderRepository(apiClient: client);
    addTearDown(brokers.dispose);
    addTearDown(orders.dispose);
    await Future.wait([brokers.refresh(), orders.refresh()]);
    final auth = client.authService;
    auth.updateSession(
      auth.session.copyWith(
        user: {...auth.session.user!, 'first_name': 'Changed', 'mobile': '555'},
      ),
    );
    expect(brokers.accounts.single.id, '42');
    expect(brokers.accountLimits?.maxAccounts, 42);
    expect(orders.orders.single.id, '1');
    auth.updateSession(auth.session.copyWith(role: 'ADMIN'));
    expect(brokers.accounts, isEmpty);
    expect(orders.orders, isEmpty);
  });

  test(
    'late tenant A credential save cannot insert its account or fetch B limits',
    () async {
      final started = Completer<void>();
      final release = Completer<void>();
      final limitScopes = <String>[];
      var org = 42;
      final client = clientFor((r) async {
        final scope = r.headers['X-Organization-ID']!;
        if (r.url.path.endsWith('/zerodha/credentials/')) {
          expect(scope, '42');
          started.complete();
          await release.future;
          return response({
            'account': {'id': 420, 'broker_code': 'ZERODHA'},
            'callback_url': 'http://example.invalid',
          });
        }
        if (r.url.path.endsWith('/limits/')) limitScopes.add(scope);
        return brokerResponse(r, int.parse(scope));
      });
      final repo = ApiBrokerConnectionRepository(
        apiClient: client,
        organizationIdProvider: () => org,
      );
      addTearDown(repo.dispose);
      final save = repo.saveZerodhaCredentials(
        apiKey: 'mock',
        apiSecret: 'mock',
      );
      final assertion = expectLater(save, throwsStateError);
      await started.future;
      expect(repo.isLoading, isTrue);
      org = 43;
      await repo.refresh();
      expect(repo.accounts.single.id, '43');
      release.complete();
      await assertion;
      expect(repo.accounts.single.id, '43');
      expect(repo.accountLimits?.maxAccounts, 43);
      expect(limitScopes, ['43']);
      expect(repo.errorMessage, isNull);
      expect(repo.isLoading, isFalse);
    },
  );

  test(
    'late callback after logout cannot insert account into replacement session',
    () async {
      final started = Completer<void>();
      final release = Completer<void>();
      var limitCalls = 0;
      final client = clientFor((r) async {
        if (r.url.path.endsWith('/callback/')) {
          started.complete();
          await release.future;
          return response({'id': 999, 'broker_code': 'ZERODHA'});
        }
        if (r.url.path.endsWith('/limits/')) limitCalls++;
        return brokerResponse(r, 43);
      });
      final repo = ApiBrokerConnectionRepository(
        apiClient: client,
        organizationId: 42,
      );
      addTearDown(repo.dispose);
      final callback = repo.completeConnectionCallback(
        brokerCode: 'ZERODHA',
        state: 'mock',
        requestToken: 'mock',
      );
      final assertion = expectLater(callback, throwsStateError);
      await started.future;
      await client.authService.clearSession();
      expect(repo.accounts, isEmpty);
      expect(repo.isLoading, isFalse);
      client.authService.updateSession(
        FakeAuthService.authenticatedSession(email: 'replacement@example.com'),
      );
      await repo.refresh();
      release.complete();
      await assertion;
      expect(repo.accounts.single.id, '43');
      expect(repo.accountLimits?.maxAccounts, 43);
      expect(repo.errorMessage, isNull);
      expect(repo.isLoading, isFalse);
      expect(limitCalls, 1);
    },
  );

  test('tenant switch during credential follow-up limits cannot publish old limits or return old account', () async {
    final oldLimitsStarted = Completer<void>();
    final releaseOldLimits = Completer<void>();
    var org = 42;
    final client = clientFor((r) async {
      final scope = int.parse(r.headers['X-Organization-ID']!);
      if (r.url.path.endsWith('/zerodha/credentials/')) {
        return response({
          'account': {'id': 420, 'broker_code': 'ZERODHA'},
        });
      }
      if (scope == 42 && r.url.path.endsWith('/limits/')) {
        oldLimitsStarted.complete();
        await releaseOldLimits.future;
      }
      return brokerResponse(r, scope);
    });
    final repo = ApiBrokerConnectionRepository(
      apiClient: client,
      organizationIdProvider: () => org,
    );
    addTearDown(repo.dispose);
    final save = repo.saveZerodhaCredentials(apiKey: 'mock', apiSecret: 'mock');
    final assertion = expectLater(save, throwsStateError);
    await oldLimitsStarted.future;
    expect(repo.accounts.single.id, '420');
    org = 43;
    await repo.refresh();
    releaseOldLimits.complete();
    await assertion;
    expect(repo.accounts.single.id, '43');
    expect(repo.accountLimits?.maxAccounts, 43);
    expect(repo.isLoading, isFalse);
  });

  test('same-tenant independent mutations both apply and loading counts all pending operations', () async {
    final startedA = Completer<void>();
    final startedB = Completer<void>();
    final releaseA = Completer<void>();
    final releaseB = Completer<void>();
    final client = clientFor((r) async {
      if (r.url.path.endsWith('/groww/approval/connect/')) {
        startedA.complete();
        await releaseA.future;
        return response({'id': 21, 'broker_code': 'GROWW'});
      }
      if (r.url.path.endsWith('/dhan/consent/finish/')) {
        startedB.complete();
        await releaseB.future;
        return response({'id': 22, 'broker_code': 'DHAN'});
      }
      throw StateError('Unexpected mock request');
    });
    final repo = ApiBrokerConnectionRepository(
      apiClient: client,
      organizationId: 42,
    );
    addTearDown(repo.dispose);
    final a = repo.connectGrowwApproval({});
    final b = repo.finishDhanConsent({});
    await Future.wait([startedA.future, startedB.future]);
    expect(repo.isLoading, isTrue);
    releaseA.complete();
    expect((await a).id, '21');
    expect(repo.accounts.single.id, '21');
    expect(repo.isLoading, isTrue);
    releaseB.complete();
    expect((await b).id, '22');
    expect(repo.accounts.map((a) => a.id), unorderedEquals(['21', '22']));
    expect(repo.isLoading, isFalse);
    expect(repo.errorMessage, isNull);
  });

  test(
    'late mutation failure cannot replace newer tenant loading or error state',
    () async {
      final startedA = Completer<void>();
      final startedB = Completer<void>();
      final releaseA = Completer<void>();
      final releaseB = Completer<void>();
      var org = 42;
      final client = clientFor((r) async {
        if (r.headers['X-Organization-ID'] == '42') {
          startedA.complete();
          await releaseA.future;
          return http.Response('error', 503);
        }
        startedB.complete();
        await releaseB.future;
        return response({'id': 43, 'broker_code': 'GROWW'});
      });
      final repo = ApiBrokerConnectionRepository(
        apiClient: client,
        organizationIdProvider: () => org,
      );
      addTearDown(repo.dispose);
      final a = repo.connectGrowwApproval({});
      final assertion = expectLater(a, throwsA(anything));
      await startedA.future;
      org = 43;
      final b = repo.connectGrowwApproval({});
      await startedB.future;
      releaseA.complete();
      await assertion;
      expect(repo.isLoading, isTrue);
      expect(repo.errorMessage, isNull);
      expect(repo.accounts, isEmpty);
      releaseB.complete();
      expect((await b).id, '43');
      expect(repo.isLoading, isFalse);
      expect(repo.errorMessage, isNull);
      expect(repo.accounts.single.id, '43');
    },
  );
}
