import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/models/recommendation_models.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/recommendations/screens/paper_calls.dart';

class _PaperRepo extends Fake implements ApiRecommendationRepository {
  final old = Completer<List<Map<String, dynamic>>>();
  double? scenarioNet;
  int reads = 0;
  int archiveReads = 0;
  bool v55Available = true;
  bool? v55DetailsAvailable;
  bool useVersionedMetadata = false;
  @override
  Object strategyReadScope = 1;
  int orders = 0;
  Object? selected;
  final row = <String, dynamic>{
    'observed_at': '2026-12-28T04:02:00Z',
    'expires_at': DateTime.now()
        .add(const Duration(minutes: 1))
        .toIso8601String(),
    'model_quantity_ceiling': 12,
    'live_entry': '99.95',
    'live_stop': '97.95',
    'live_target': '109.95',
    'symbol': 'DEMO',
    'organization': 'Test',
    'id': 1,
    'note': 'Test',
    'entry_min': '100',
    'entry_max': '101',
    'target': '110',
    'stop': '98',
    'active': true,
  };

  @override
  bool get hasLoaded => true;
  @override
  int get totalPages => 1;
  @override
  int get currentPage => 1;
  @override
  int get totalCount => 0;
  @override
  bool get isLoading => false;
  @override
  void addListener(VoidCallback listener) {}
  @override
  void removeListener(VoidCallback listener) {}
  @override
  List<WiseRecommendation> getInitialRecommendations() => [];
  @override
  Future<List<WiseRecommendation>> fetchRecommendations() async => [];

  @override
  Future<Map<String, dynamic>> v55Operations(String? date) async => {
    'scanner': {
      'status': 'complete',
      'date': '2026-12-23',
      'shortlist': [
        {
          'symbol': 'SFCTECH',
          'stage': 'Entered',
          'reason': 'Paper entry at 09:30 IST',
        },
        {
          'symbol': 'IREDA',
          'stage': 'Breakout',
          'reason': 'No breakout by 09:40 IST',
        },
        {
          'symbol': 'NATCOPHARM',
          'stage': 'Breakout',
          'reason': 'No breakout by 09:40 IST',
        },
      ],
      'counts': {'Scanned': 2459, 'Shortlisted': 3},
      'signal_count': 1,
    },
    'lifecycle': {'executions': []},
  };

  @override
  Future<Map<String, dynamic>> v55Ledger(String kind) async {
    archiveReads++;
    final archive = jsonDecode(
      File("../Backend/apps/recommendations/v55/v55_sma9_backtest.json")
          .readAsStringSync(),
    ) as Map<String, dynamic>;
    if (scenarioNet != null) {
      archive['net_inr'] = scenarioNet;
      archive['equity_points'] = [
        [0, 10000000],
        [1, 10000000 + (scenarioNet! * 100).round()],
      ];
    }
    if (useVersionedMetadata) {
      archive['report_version'] = 'fixture-v2';
      archive['cost_model'] = 'Fixture tariff + 0.05% slip per side';
      archive['limitations'] = ['Fixture historical simulation only.'];
      archive['trade_count'] = (archive['trades'] as List).length;
      archive.remove('modeled_cost_pct');
      archive.remove('kite_comparison');
    }
    return archive;
  }

  @override
  Future<List<Map<String, dynamic>>> paperCalls() async {
    if (++reads == 2) return old.future;
    return [
      {...row, if (orders > 0) 'fill': '5 @ 101'},
    ];
  }

  @override
  Future<Map<String, dynamic>> assignedStrategySignals() async => {
    'catalog': [
      {
        'code': 'v55-long',
        'name': 'V55 Long',
        'available': v55Available,
        'details_available': v55DetailsAvailable ?? v55Available,
        'status': v55Available
            ? 'Available'
            : 'Not available in this workspace',
      },
      {
        'code': 'v55-hybrid',
        'name': 'V55 Hybrid',
        'available': false,
        'status': 'Not available for execution',
      },
      {
        'code': 'options-radar',
        'name': 'Options Radar',
        'available': false,
        'status': 'Not available for execution',
      },
    ],
    'strategies': [
      {'code': 'options-radar', 'name': 'Options Radar', 'enabled': false},
    ],
    'signals': [],
  };

  @override
  Future<Map<String, dynamic>> v55ExitAlerts() async => {
    'unavailable': false,
    'positions': [
      {
        'id': 4,
        'account': 'Fixture',
        'symbol': 'DEMO',
        'quantity': 2,
        'stop': '98',
        'target': '110',
        'quote_fresh': true,
        'sma_checked': true,
        'triggers': ['Target reached'],
      },
    ],
  };

  @override
  Future<void> placePaper(int id, {Object wallet = 100000}) async {
    selected = wallet;
    orders++;
  }
}

Future<void> openV55(WidgetTester tester) async {
  await tester.ensureVisible(find.text('V55 Long'));
  await tester.tap(find.text('V55 Long'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'all catalog strategies are named on both pages, details load on expansion',
    (tester) async {
      final repo = _PaperRepo();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: PaperCalls(repo: repo)),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Options Radar'), findsOneWidget);
      expect(find.text('V55 Hybrid'), findsOneWidget);
      expect(find.text('Historical backtest'), findsNothing);
      expect(repo.reads, 0);
      expect(repo.archiveReads, 0);
      await tester.pumpWidget(const SizedBox.shrink());
      repo.reads = 0;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: PaperCalls(repo: repo, signalsOnly: true)),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('V55 Long'), findsOneWidget);
      expect(find.text('Other strategy signals'), findsNothing);
      expect(find.text('V55 Hybrid'), findsOneWidget);
      expect(find.text('Options Radar'), findsOneWidget);
      expect(find.text('Not available for execution'), findsNWidgets(2));
      expect(find.text('Review & place trade'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'unselected V55 only shows metadata and never loads evidence or calls',
    (tester) async {
      final repo = _PaperRepo()..v55Available = false;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: PaperCalls(repo: repo)),
        ),
      );
      await tester.pumpAndSettle();
      await openV55(tester);
      expect(find.text('Not available in this workspace'), findsOneWidget);
      expect(find.text('Historical backtest'), findsNothing);
      expect(repo.archiveReads, 0);
      expect(repo.reads, 0);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'standalone historical archive does not load or expose tenant calls',
    (tester) async {
      final repo = _PaperRepo()
        ..v55Available = false
        ..v55DetailsAvailable = true;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: PaperCalls(repo: repo)),
        ),
      );
      await tester.pumpAndSettle();
      await openV55(tester);
      expect(find.text('Historical backtest'), findsOneWidget);
      expect(
        find.text('Historical backtest only; no organization selected.'),
        findsOneWidget,
      );
      expect(repo.archiveReads, 1);
      expect(repo.reads, 0);
      expect(find.text('Review live order'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: PaperCalls(repo: repo, signalsOnly: true)),
        ),
      );
      await tester.pumpAndSettle();
      expect(repo.reads, 0);
      expect(find.text('V55 Long'), findsOneWidget);
      expect(find.text('Historical backtest'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );
  testWidgets(
    'new report labels use API cost and limitation metadata, not flat-cost fallback',
    (tester) async {
      tester.view.physicalSize = const Size(1280, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final repo = _PaperRepo()..useVersionedMetadata = true;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: PaperCalls(repo: repo)),
        ),
      );
      await tester.pumpAndSettle();
      await openV55(tester);
      expect(find.text('Modeled charges and slippage'), findsOneWidget);
      await tester.ensureVisible(find.text('Methodology details'));
      await tester.tap(find.text('Methodology details'));
      await tester.pumpAndSettle();
      expect(find.text('Fixture tariff + 0.05% slip per side'), findsOneWidget);
      expect(find.text('Fixture historical simulation only.'), findsOneWidget);
      expect(find.text('Report: fixture-v2'), findsOneWidget);
      expect(find.text('0.20%'), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  for (final (net, expectedText) in [
    (204875.13, '+₹2,04,875.13'),
    (-24875.13, '-₹24,875.13'),
    (0.0, '₹0.00'),
  ]) {
    testWidgets('historical result and curve match numeric sign $net', (
      tester,
    ) async {
      tester.view.physicalSize = const Size(1280, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final repo = _PaperRepo()..scenarioNet = net;
      await tester.pumpWidget(
        MaterialApp(
          theme: ThemeData.light(),
          home: Scaffold(body: PaperCalls(repo: repo)),
        ),
      );
      await tester.pumpAndSettle();
      await openV55(tester);
      final result = find.byKey(const Key('strategy-net-result'));
      expect(tester.widget<Text>(result).data, expectedText);
      final colors = Theme.of(tester.element(result)).colorScheme;
      final expected = net < 0
          ? colors.error
          : net > 0
          ? const Color(0xff087a59)
          : colors.onSurfaceVariant;
      expect(tester.widget<Text>(result).style?.color, expected);
      final plot = find.descendant(
        of: find.byKey(const Key('v55-equity-curve')),
        matching: find.byType(CustomPaint),
      );
      final dynamic painter = tester.widget<CustomPaint>(plot).painter;
      expect(painter.accent, expected);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    });
  }

  testWidgets('Review live order opens review without using the simulator', (
    tester,
  ) async {
    final repo = _PaperRepo();
    repo.row['live_review_id'] = 42;
    int? reviewed;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: PaperCalls(repo: repo, onReviewOrder: (id) => reviewed = id),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await openV55(tester);
    await tester.ensureVisible(find.text('Review live order'));
    await tester.tap(find.text('Review live order'));
    await tester.pumpAndSettle();
    expect(reviewed, 42);
    expect(find.text('Target reached · Review exit in Kite'), findsOneWidget);

    expect(repo.orders, 0);
    await tester.pumpWidget(const SizedBox.shrink());
  });
  testWidgets('Signals only shows actionable review and never simulates', (
    tester,
  ) async {
    final repo = _PaperRepo();
    repo.row['live_review_id'] = 42;
    int? reviewed;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: PaperCalls(
            repo: repo,
            signalsOnly: true,
            onReviewOrder: (id) => reviewed = id,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Historical backtest'), findsNothing);
    expect(find.text('Simulate entry'), findsNothing);
    expect(find.text('Review & place trade'), findsOneWidget);
    await tester.ensureVisible(find.text('Review & place trade'));
    await tester.tap(find.text('Review & place trade'));
    expect(reviewed, 42);
    expect(find.text('09:32:00 IST'), findsOneWidget);
    expect(find.text('Model limit: 12 shares'), findsOneWidget);
    expect(find.text('₹99.95'), findsOneWidget);
    reviewed = null;
    repo.strategyReadScope = 2;
    await tester.tap(find.text('Review & place trade'));
    expect(reviewed, isNull);
    repo.strategyReadScope = 1;
    expect(
      find.text('Exit plan only - not submitted to Kite.'),
      findsOneWidget,
    );
    expect(find.text('SELL stop trigger: 98'), findsOneWidget);
    expect(find.text('SELL limit target: 110'), findsOneWidget);
    expect(repo.orders, 0);
    // API removes the live review ID on expiry or when publication is withdrawn.
    await tester.ensureVisible(find.text('Refresh'));
    await tester.tap(find.text('Refresh'));
    repo.old.complete([
      {...repo.row, 'live_review_id': null, 'active': false},
    ]);
    await tester.pumpAndSettle();
    expect(find.text('Review & place trade'), findsNothing);
    expect(find.text('No actionable signals'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
    'Strategy navigation is lazy; V55 expansion loads the paper feed',
    (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(1280, 900);
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final repo = _PaperRepo();
      await tester.pumpWidget(
        MaterialApp(
          home: UserHomeScreen(
            environmentLabel: 'test',
            repository: const MockUserDashboardRepository(),
            recommendationRepository: repo,
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Recommendations').first);
      await tester.pumpAndSettle();
      expect(find.byType(PaperCalls), findsNothing);
      expect(repo.reads, 0);
      await tester.tap(find.text('Strategies'));
      await tester.pumpAndSettle();
      expect(find.text('V55 Long'), findsOneWidget);
      expect(find.text('V55 Hybrid'), findsOneWidget);
      expect(repo.reads, 0);
      expect(repo.archiveReads, 0);
      await openV55(tester);
      expect(find.text('DEMO'), findsOneWidget);
      expect(find.text('View all 690 historical trades'), findsNothing);
      expect(find.text('Daily performance'), findsOneWidget);
      expect(find.text('SFCTECH'), findsNothing);
      expect(find.text('IREDA'), findsNothing);
      expect(find.text('NATCOPHARM'), findsNothing);
      expect(find.text('Trade details'), findsOneWidget);
      expect(repo.reads, 1);
      final backtest = find.text('Historical backtest');
      final signals = find.textContaining('s signals');
      expect(
        tester.getTopLeft(backtest).dx,
        greaterThan(tester.getTopLeft(signals).dx),
      );
      expect(find.text('Test details'), findsNothing);
      await tester.ensureVisible(find.text('Coverage & methodology'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Methodology details'));
      await tester.tap(find.text('Methodology details'));
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Retrospective in-sample archive'),
        findsOneWidget,
      );
      expect(find.text('285 wins'), findsOneWidget);
      expect(find.text('405 losses'), findsOneWidget);
      expect(find.text('520 / 1195'), findsOneWidget);
      final winBar = tester.getSize(find.byKey(const Key('backtest-wins-bar')));
      final lossBar = tester.getSize(
        find.byKey(const Key('backtest-losses-bar')),
      );
      expect(winBar.height, 8);
      expect(lossBar.height, 8);
      expect(
        winBar.width / (winBar.width + lossBar.width),
        closeTo(285 / 690, .001),
      );

      final heading = find.byKey(const Key('investor-strategies-heading'));
      await tester.ensureVisible(heading);
      await tester.pumpAndSettle();
      expect(tester.getTopLeft(heading).dy, lessThan(140));
      await tester.tap(find.text('V55 Long'));
      await tester.pumpAndSettle();
      expect(find.text('Historical backtest'), findsNothing);
      expect(tester.getTopLeft(heading).dy, lessThan(140));
      expect(repo.orders, 0);
      repo.old.complete([
        {...repo.row, 'live_review_id': 42},
      ]);
      await tester.tap(find.text('Signals').first);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('investor-signals-heading')), findsOneWidget);
      expect(find.text('Review & place trade'), findsOneWidget);
      expect(find.text('Historical backtest'), findsNothing);
      expect(repo.orders, 0);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'One tap sends all four virtual wallets and displays net results',
    (tester) async {
      final repo = _PaperRepo();
      final wallets = [
        for (final size in [20000, 100000, 300000, 500000])
          {
            'wallet': size,
            'cash': '$size',
            'balance': '$size',
            'deployed': '0',
            'risk': size * .005,
            'preview': 9,
            'day_summary': {'closed': 0, 'open': 0, 'net': '0.00'},
          },
      ];
      repo.row.addAll({'wallets': wallets, 'window_open': true});
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: PaperCalls(repo: repo)),
        ),
      );
      await tester.pumpAndSettle();
      await openV55(tester);
      await tester.ensureVisible(find.text('Simulate entry in 4 wallets'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Simulate entry in 4 wallets'));
      repo.old.complete([
        {
          ...repo.row,
          'wallets': [
            for (final w in wallets)
              {
                ...w,
                'fill': '9 @ ₹500',
                'settlement': {'net': '90.00', 'reason': 'target'},
              },
          ],
        },
      ]);
      await tester.pumpAndSettle();
      expect(repo.selected, 'all');
      expect(repo.orders, 1);
      expect(find.text('Closed · Net ₹90.00'), findsNWidgets(4));
      expect(find.text('Simulate entry in 4 wallets'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets('Subscriber sees partial and final net after automatic refresh', (
    tester,
  ) async {
    final repo = _PaperRepo();
    repo.row.addAll({
      'fill': '10 @ ₹100',
      'active': false,
      'settlement': {
        'partial_qty': 8,
        'partial_price': '103.00',
        'partial_time': '09:45',
        'remaining': 2,
      },
    });
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: PaperCalls(repo: repo)),
      ),
    );
    await tester.pumpAndSettle();
    await openV55(tester);
    expect(find.textContaining('8 @ ₹103.00'), findsOneWidget);
    expect(find.textContaining('2 shares'), findsOneWidget);
    expect(find.text('Simulate entry'), findsNothing);
    repo.old.complete([
      {
        ...repo.row,
        'settlement': {
          ...repo.row['settlement'] as Map,
          'net': '22.40',
          'gross': '24.40',
          'costs': '2.00',
          'exit_qty': 2,
          'exit_price': '100.20',
          'exit_time': '10:00',
          'reason': 'breakeven',
        },
        'day_summary': {'closed': 1, 'open': 0, 'net': '22.40'},
      },
    ]);
    await tester.pump(const Duration(seconds: 16));
    await tester.pumpAndSettle();
    expect(find.text('Net P&L ₹22.40'), findsOneWidget);
    expect(find.textContaining('Closed trades net ₹22.40'), findsOneWidget);
    expect(find.textContaining('Estimated costs ₹2.00'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('An open paper fill remains visible through a failed refresh', (
    tester,
  ) async {
    final repo = _PaperRepo();
    repo.row.addAll({'fill': '5 @ 101', 'active': false});
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: PaperCalls(repo: repo)),
      ),
    );
    await tester.pumpAndSettle();

    await openV55(tester);
    await tester.pump(const Duration(seconds: 16));
    expect(repo.reads, 2);
    repo.old.completeError(StateError('Temporary network error'));
    await tester.pumpAndSettle();
    expect(find.textContaining('5 @ 101'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);

    await tester.pump(const Duration(seconds: 15));
    await tester.pumpAndSettle();
    expect(repo.reads, 3);
    expect(find.text('Retry'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('Phone shows the paper terms and disables closed entries', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(360, 640);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final repo = _PaperRepo();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: PaperCalls(repo: repo)),
      ),
    );
    await tester.pumpAndSettle();
    await openV55(tester);
    expect(find.text('Historical backtest').hitTestable(), findsOneWidget);
    expect(
      find.byKey(const Key('v55-equity-curve')).hitTestable(),
      findsOneWidget,
    );
    expect(find.text('41.3%').hitTestable(), findsOneWidget);
    expect(tester.takeException(), isNull);
    expect(find.text('Test details'), findsNothing);
    await tester.ensureVisible(find.text('Coverage & methodology'));
    await tester.pumpAndSettle();
    expect(find.text('285 wins'), findsOneWidget);
    expect(find.text('0.20% of entry notional'), findsOneWidget);
    expect(tester.takeException(), isNull);

    await tester.ensureVisible(find.text('Simulate entry'));
    await tester.pumpAndSettle();
    for (final term in [
      'DEMO',
      '\u20b9100 - \u20b9101',
      'Stop-loss',
      '\u20b998',
      'Target',
      '\u20b9110',
      'before 9:40 AM IST',
      'Simulate entry',
    ]) {
      expect(find.textContaining(term), findsOneWidget);
    }
    final dynamic feed = tester.state(find.byType(PaperCalls));
    repo.old.complete([
      {...repo.row, 'active': false},
    ]);
    await feed.refresh();
    await tester.pumpAndSettle();
    expect(find.textContaining('Entry closed'), findsOneWidget);
    expect(find.text('Simulate entry'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('A stale refresh cannot overwrite a confirmed fill', (
    tester,
  ) async {
    final repo = _PaperRepo();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: PaperCalls(repo: repo)),
      ),
    );
    await tester.pumpAndSettle();
    await openV55(tester);
    final dynamic feed = tester.state(find.byType(PaperCalls));
    final pending = feed.refresh() as Future<void>;
    await tester.ensureVisible(find.text('Simulate entry'));
    await tester.tap(find.text('Simulate entry'));
    await tester.pumpAndSettle();
    repo.old.complete([repo.row]);
    await pending;
    await tester.pumpAndSettle();
    expect(repo.orders, 1);
    expect(find.textContaining('Simulated fill · 5 @ 101'), findsOneWidget);
    expect(find.text('Simulate entry'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
