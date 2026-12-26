import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/paper_calls.dart';

class _Repo extends Fake implements ApiRecommendationRepository {
  final requests = <Completer<Map<String, dynamic>>>[];
  @override
  Object get strategyReadScope => 1;
  @override
  void addListener(VoidCallback listener) {}
  @override
  void removeListener(VoidCallback listener) {}
  @override
  Future<Map<String, dynamic>> assignedStrategySignals() async => {
    'catalog': [
      {'name': 'V55 Long', 'code': 'v55-long', 'available': true},
    ],
    'strategies': [],
    'signals': [],
  };
  @override
  Future<List<Map<String, dynamic>>> paperCalls() async => [];
  @override
  Future<Map<String, dynamic>> v55Ledger(String kind) {
    final pending = Completer<Map<String, dynamic>>();
    requests.add(pending);
    return pending.future;
  }
}

Map<String, dynamic> _archive() => {
  'trade_count': 2,
  'wins': 1,
  'losses': 1,
  'equity_points': [
    [0, 10000000],
    [1, 11000000],
  ],
  'strategy': 'Fixture',
  'archive_start': '2022-01-03',
  'archive_end': '2022-12-31',
  'net_inr': 10000,
  'max_drawdown_inr': 100,
  'traded_sessions': 2,
  'archive_sessions': 20,
  'starting_capital_inr': 100000,
  'modeled_cost_pct': .2,
};

Future<void> _show(WidgetTester tester, _Repo repo, ThemeData theme) async {
  tester.view.physicalSize = const Size(1280, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    MaterialApp(
      theme: theme,
      home: Scaffold(
        body: SingleChildScrollView(child: PaperCalls(repo: repo)),
      ),
    ),
  );
  await tester.pumpAndSettle();
  expect(repo.requests, isEmpty);
  await tester.tap(find.text('V55 Long'));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
}

void main() {
  testWidgets('pending archive shown with explicit compact status', (
    tester,
  ) async {
    final repo = _Repo();
    await _show(tester, repo, ThemeData.dark());
    expect(repo.requests, hasLength(1));
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    expect(find.text('Loading historical backtest…'), findsOneWidget);
    expect(
      tester.getSize(find.byKey(const Key('v55-archive-status'))).height,
      lessThan(120),
    );
    // Closing and reopening while pending neither duplicates the IO nor loses its status.
    await tester.tap(find.text('V55 Long'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    await tester.tap(find.text('V55 Long'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    expect(repo.requests, hasLength(1));
    expect(find.text('Loading historical backtest…'), findsOneWidget);
    repo.requests.single.complete(_archive());
    await tester.pumpAndSettle();
    expect(find.text('Historical backtest'), findsOneWidget);
    expect(find.byKey(const Key('strategy-net-result')), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });
  testWidgets('malformed 200 response must not produce ErrorWidget', (
    tester,
  ) async {
    final repo = _Repo();
    await _show(tester, repo, ThemeData.light());
    repo.requests.single.complete({'trade_count': 2});
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text('Historical backtest unavailable'), findsOneWidget);
    expect(find.text('No signals yet'), findsOneWidget);
    await tester.tap(find.text('Retry'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    expect(repo.requests, hasLength(2));
    expect(find.text('Loading historical backtest…'), findsOneWidget);
    expect(find.text('Historical backtest unavailable'), findsNothing);
    repo.requests.last.completeError(TimeoutException('synthetic timeout'));
    await tester.pumpAndSettle();
    expect(find.text('Historical backtest unavailable'), findsOneWidget);
    await tester.tap(find.text('Retry'));
    await tester.pump();
    expect(repo.requests, hasLength(3));
    repo.requests.last.complete(_archive());
    await tester.pumpAndSettle();
    expect(find.text('Historical backtest'), findsOneWidget);
    expect(find.text('+₹10,000.00'), findsOneWidget);
    expect(find.text('Historical backtest unavailable'), findsNothing);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
