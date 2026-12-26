import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/screens/strategy_card.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/paper_calls.dart';

class _Repo extends Fake implements ApiRecommendationRepository {
  Object scope = 1;
  final listeners = <VoidCallback>{};
  final requests = <String>[];
  final pending = Completer<Map<String, dynamic>>();
  int originalReads = 0;
  bool allowed = true;
  bool malformedPage = false;

  @override
  Object get strategyReadScope => scope;
  @override
  void addListener(VoidCallback cb) => listeners.add(cb);
  @override
  void removeListener(VoidCallback cb) => listeners.remove(cb);
  void changeScope() {
    scope = 2;
    allowed = false;
    for (final cb in [...listeners]) {
      cb();
    }
  }

  @override
  Future<Map<String, dynamic>> assignedStrategySignals() async => {
    'catalog': [
      {
        'code': 'v55-long',
        'name': 'V55 Long',
        'available': true,
        'details_available': true,
      },
      {
        'code': 'v55-hybrid',
        'name': 'V55 Hybrid',
        'available': false,
        'details_available': allowed,
        'status': 'Not available for execution',
      },
    ],
    'strategies': [],
    'signals': [],
  };

  @override
  Future<Map<String, dynamic>> v55Ledger(String kind) async {
    originalReads++;
    return {};
  }

  @override
  Future<List<Map<String, dynamic>>> paperCalls() async => [];

  @override
  Future<Map<String, dynamic>> hybridHistory(
    String kind, {
    int page = 1,
    String search = '',
  }) async {
    requests.add('$kind:$page:$search');
    if (kind == 'summary') return pending.future;
    if (malformedPage) {
      return {
        'strategy': 'v55-hybrid',
        'kind': kind,
        'pagination': {'page': '1', 'pages': 2},
        'rows': [],
      };
    }
    return {
      'strategy': 'v55-hybrid',
      'kind': kind,
      'pagination': {'page': page, 'pages': 2, 'count': 21},
      'rows': kind == 'days'
          ? [
              {
                'date': '2022-01-03',
                'trades': 1,
                'wins': 1,
                'losses': 0,
                'net': 9,
                'running_net': 9,
                'trade_rows': [
                  {
                    'date': '2022-01-03',
                    'ticker': 'DAYFIXTURE',
                    'arm': 'compression',
                    'entry_time': '09:35',
                    'exit_time': '09:55',
                    'entry': 100,
                    'shares': 1,
                    'reason': 'target',
                    'stop': 95,
                    'target': 110,
                    'fees': 1,
                    'net': 9,
                  },
                ],
              },
            ]
          : [
              {
                'date': '2022-01-03',
                'ticker': page == 1 ? 'FIXTURE' : 'NEXT',
                'entry_time': '09:35',
                'entry': 100,
                'shares': 1,
                'exit_time': '09:55',
                'reason': 'target',
                'stop': 95,
                'target': 110,
                'fees': 1,
                'net': 9,
                'arm': 'compression',
              },
            ],
    };
  }
}

Map<String, dynamic> summary() => {
  'strategy': 'v55-hybrid',
  'kind': 'summary',
  'summary': {
    'capital': 100000,
    'net': 189,
    'trades': 21,
    'days': 21,
    'wins': 21,
    'losses': 0,
    'win_rate': 100,
    'drawdown': 0,
    'fees': 21,
    'archive_sessions': 1199,
    'equity_points': [
      [0, 10000000],
      [1, 10018900],
    ],
    'start': '2022-01-03',
    'end': '2026-11-13',
    'report_version': 'fixture',
    'cost_model': 'Fixture tariff',
    'limitations': 'Fixture historical simulation',
  },
};

Future<void> open(WidgetTester tester, _Repo repo) async {
  tester.view.physicalSize = const Size(1280, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(child: PaperCalls(repo: repo)),
      ),
    ),
  );
  await tester.pumpAndSettle();
  expect(repo.requests, isEmpty);
  await tester.tap(find.text('V55 Hybrid'));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
}

void main() {
  testWidgets(
    'Hybrid history loads only on expansion; own results and paged dialogs',
    (tester) async {
      final repo = _Repo();
      await open(tester, repo);
      expect(find.text('Loading Hybrid historical backtest…'), findsOneWidget);
      expect(repo.requests, ['summary:1:']);
      expect(repo.originalReads, 0);
      repo.pending.complete(summary());
      await tester.pumpAndSettle();
      expect(find.text('Historical backtest'), findsOneWidget);
      expect(find.text('+₹189.00'), findsOneWidget);
      expect(find.text('21 wins'), findsOneWidget);
      expect(find.text('No signals yet'), findsOneWidget);
      expect(find.byType(StrategySignalsEmpty), findsOneWidget);
      expect(find.text('Not available for execution'), findsOneWidget);
      expect(
        find.text('Historical evidence only. No customer signals or orders.'),
        findsNothing,
      );
      expect(find.byKey(const Key('v55-equity-curve')), findsOneWidget);
      expect(find.text('Review & place trade'), findsNothing);

      repo.malformedPage = true;
      await tester.ensureVisible(find.text('Daily performance'));
      await tester.tap(find.text('Daily performance'));
      await tester.pumpAndSettle();
      expect(find.text('Strategy performance — V55 Hybrid'), findsOneWidget);
      expect(
        find.text('Verified Hybrid historical evidence unavailable.'),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
      repo.malformedPage = false;
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();
      expect(find.text('Page 1 of 2'), findsOneWidget);
      expect(find.text('Historical backtest · full archive'), findsOneWidget);
      expect(find.text('Equity growth'), findsOneWidget);
      expect(find.text('Forward performance unavailable'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.text('01/03/22'),
        220,
        scrollable: find.descendant(
          of: find.byKey(const Key('hybrid-history-scroll')),
          matching: find.byType(Scrollable),
        ),
      );
      await tester.tap(find.text('01/03/22'));
      await tester.pumpAndSettle();
      expect(find.text('DAYFIXTURE'), findsOneWidget);
      await tester.tap(find.byTooltip('Next Hybrid page'));
      await tester.pumpAndSettle();
      expect(repo.requests, contains('days:2:'));
      await tester.tap(find.byTooltip('Close Hybrid records'));
      await tester.pumpAndSettle();

      await tester.ensureVisible(find.text('Daily trade records'));
      await tester.tap(find.text('Daily trade records'));
      await tester.pumpAndSettle();
      expect(find.text('V55 Hybrid · Daily trade records'), findsOneWidget);
      expect(find.textContaining('FIXTURE'), findsOneWidget);
      expect(find.text('Trade details'), findsOneWidget);
      await tester.tap(find.text('Trade details'));
      await tester.pumpAndSettle();
      expect(find.text('Not recorded'), findsOneWidget);
      await tester.tap(find.byTooltip('Next Hybrid page'));
      await tester.pumpAndSettle();
      expect(find.textContaining('NEXT'), findsOneWidget);
      expect(repo.requests, contains('trades:2:'));
      expect(repo.originalReads, 0);
      repo.changeScope();
      await tester.pumpAndSettle();
      expect(
        find.text('Workspace changed. Close and reopen the report.'),
        findsOneWidget,
      );
      expect(find.textContaining('NEXT'), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets('missing report does not fall back to original V55', (
    tester,
  ) async {
    final repo = _Repo();
    await open(tester, repo);
    repo.pending.completeError(StateError('Missing verified report'));
    await tester.pumpAndSettle();
    expect(
      find.text('Verified Hybrid historical evidence unavailable.'),
      findsOneWidget,
    );
    expect(find.text('Historical backtest'), findsNothing);
    expect(repo.originalReads, 0);
    expect(find.text('Daily performance'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('unavailable catalog only names Hybrid; no archive reads', (
    tester,
  ) async {
    final repo = _Repo()..allowed = false;
    await open(tester, repo);
    expect(
      find.text('No investor backtest details published for this strategy.'),
      findsOneWidget,
    );
    expect(repo.requests, isEmpty);
    expect(repo.originalReads, 0);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
