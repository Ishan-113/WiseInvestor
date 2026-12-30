import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/assigned_strategy_signals.dart';

class _Repo extends Fake implements ApiRecommendationRepository {
  bool assigned = true;
  bool enabled = true;
  bool stale = false;
  int amount = 1;
  int generation = 1;
  Completer<Map<String, dynamic>>? pending;
  final List<VoidCallback> listeners = [];
  @override
  Object get strategyReadScope => generation;
  @override
  void addListener(VoidCallback listener) => listeners.add(listener);
  @override
  void removeListener(VoidCallback listener) => listeners.remove(listener);
  void switchScope() {
    generation++;
    for (final listener in [...listeners]) listener();
  }

  Map<String, dynamic> get response => {
    'catalog': [
      {
        'code': 'v55-long',
        'name': 'V55 Long',
        'available': false,
        'status': 'Not available in this workspace',
      },
      {
        'code': 'v55-hybrid',
        'name': 'V55 Hybrid',
        'available': false,
        'status': 'Not available for execution',
        'description': 'V55-first plus compression breakout.',
      },
      {
        'code': 'options-radar',
        'name': 'Options Radar',
        'available': assigned && enabled,
        'status': 'Not available for execution',
        'description': 'Options-chain analysis.',
      },
    ],
    'strategies': assigned
        ? [
            {
              'code': 'options-radar',
              'name': 'Options Radar',
              'version': 'v1',
              'enabled': enabled,
            },
          ]
        : [],
    'signals': [
      for (var i = 1; i <= amount; i++)
        {
          'id': i,
          'strategy': 'options-radar',
          'version': 'v1',
          'symbol': 'NIFTY-$i',
          'expires_at': DateTime.now()
              .add(Duration(minutes: stale ? -1 : 1))
              .toIso8601String(),
          'execution_enabled': false,
          'result': {
            'expiry': '2026-12-31',
            'confidence': 75,
            'best': {
              'name': 'Iron Condor',
              'credit': 25,
              'max_profit': 1625,
              'max_loss': 4875,
              'lot_size': 65,
              'breakevens': [9750, 10250],
              'legs': [
                {'side': 'BUY', 'contract': 'FIXTURE-PE', 'premium': 12},
                {'side': 'SELL', 'contract': 'FIXTURE-PE2', 'premium': 37},
              ],
            },
          },
        },
      // Deliberate nonmatching synthetic entries: not rendered by another card.
      {
        'id': 900,
        'strategy': 'v55-hybrid',
        'version': 'v1',
        'symbol': 'PRIVATE-HYBRID',
        'expires_at': DateTime.now()
            .add(const Duration(minutes: 1))
            .toIso8601String(),
        'execution_enabled': false,
      },
      {
        'id': 901,
        'strategy': 'options-radar',
        'version': 'old',
        'symbol': 'OLD-OPTIONS',
        'expires_at': DateTime.now()
            .add(const Duration(minutes: 1))
            .toIso8601String(),
        'execution_enabled': false,
      },
    ],
  };
  @override
  Future<Map<String, dynamic>> assignedStrategySignals() async =>
      pending == null ? response : await pending!.future;
}

Future<void> mount(
  WidgetTester tester,
  _Repo repo, {
  bool details = false,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: AssignedStrategySignals(repo: repo, showDetails: details),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'authorized Hybrid private preview renders read-only levels without a recommendation ID',
    (tester) async {
      final repo = _Repo()..pending = Completer<Map<String, dynamic>>();
      final data = repo.response;
      (data['catalog'] as List)[1]['available'] = true;
      (data['strategies'] as List).add({
        'code': 'v55-hybrid',
        'version': 'v1',
        'enabled': true,
      });
      final preview = {
        'strategy': 'v55-hybrid',
        'version': 'v1',
        'symbol': 'OWNER-PREVIEW',
        'entry': 210.0,
        'stop': 205.0,
        'target': 225.0,
        'shares': 20,
        'observed_at': DateTime.now()
            .subtract(const Duration(seconds: 10))
            .toIso8601String(),
        'expires_at': DateTime.now()
            .add(const Duration(minutes: 1))
            .toIso8601String(),
        'is_private_preview': true,
        'execution_enabled': false,
      };
      (data['signals'] as List).addAll(<Map<String, Object>>[
        preview,
        {
          ...preview,
          'symbol': 'EXPIRED-PREVIEW',
          'expires_at': DateTime.now()
              .subtract(const Duration(minutes: 1))
              .toIso8601String(),
        },
        {...preview, 'symbol': 'FORGED-EXECUTION', 'execution_enabled': true},
        {...preview, 'symbol': 'FORGED-RECOMMENDATION', 'recommendation_id': 9},
        {...preview, 'symbol': 'WRONG-VERSION', 'version': 'old'},
      ]);
      repo.pending!.complete(data);
      await mount(tester, repo);
      await tester.tap(find.text('V55 Hybrid').first);
      await tester.pumpAndSettle();
      expect(find.text('OWNER-PREVIEW'), findsOneWidget);
      expect(find.text('Private owner preview'), findsOneWidget);
      expect(find.textContaining('210.00'), findsOneWidget);
      expect(find.textContaining('205.00'), findsOneWidget);
      expect(find.textContaining('225.00'), findsOneWidget);
      expect(find.textContaining('EXPIRED-PREVIEW'), findsNothing);
      expect(find.textContaining('FORGED-EXECUTION'), findsNothing);
      expect(find.textContaining('FORGED-RECOMMENDATION'), findsNothing);
      expect(find.textContaining('WRONG-VERSION'), findsNothing);
      expect(find.textContaining('Review & place trade'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets('Hybrid displays only an assigned published recommendation', (
    tester,
  ) async {
    final repo = _Repo()..pending = Completer<Map<String, dynamic>>();
    final data = repo.response;
    (data['catalog'] as List)[1]['available'] = true;
    (data['strategies'] as List).add({
      'code': 'v55-hybrid',
      'version': 'v1',
      'enabled': true,
    });
    (data['signals'] as List).add({
      'strategy': 'v55-hybrid',
      'version': 'v1',
      'recommendation_id': 12,
      'symbol': 'PUBLISHED-HYBRID',
      'execution_enabled': true,
      'expires_at': DateTime.now()
          .add(const Duration(minutes: 1))
          .toIso8601String(),
    });
    repo.pending!.complete(data);
    await mount(tester, repo);
    await tester.tap(find.text('V55 Hybrid').first);
    await tester.pumpAndSettle();
    expect(find.text('PUBLISHED-HYBRID'), findsOneWidget);
    expect(
      find.text('Kite entry review available in Recommendations'),
      findsOneWidget,
    );
    expect(find.text('Refresh'), findsNWidgets(3));
    expect(find.textContaining('PRIVATE-HYBRID'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
    'disabled named strategies use consistent mobile feed sections without overflow',
    (tester) async {
      tester.view.physicalSize = const Size(360, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await mount(tester, _Repo()..enabled = false);
      for (final name in ['V55 Long', 'V55 Hybrid', 'Options Radar']) {
        expect(find.text(name), findsOneWidget);
      }
      expect(find.text('Not available for execution'), findsNWidgets(2));
      expect(find.text('0 published'), findsNWidgets(3));
      expect(find.text('Refresh'), findsNWidgets(3));
      expect(
        find.text('Published signals appear here when available.'),
        findsOneWidget,
      );
      expect(find.byTooltip('Refresh V55 Hybrid feed'), findsOneWidget);
      expect(find.byTooltip('Refresh Options Radar feed'), findsOneWidget);
      expect(find.text('Review & place trade'), findsNothing);
      expect(find.text('0 ready'), findsNothing);
      expect(find.text('Other strategy signals'), findsNothing);
      expect(find.text('Research only'), findsNothing);
      expect(find.byType(ExpansionTile), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'assigned strategy opens own read-only published details, rejects unmatched rows',
    (tester) async {
      await mount(tester, _Repo());
      expect(find.text('V55 Hybrid'), findsOneWidget);
      expect(find.text('Options Radar'), findsOneWidget);
      expect(find.textContaining('NIFTY-'), findsNothing);
      await tester.tap(find.text('Options Radar'));
      await tester.pumpAndSettle();
      expect(find.textContaining('NIFTY-1'), findsOneWidget);
      expect(find.textContaining('75% rule agreement'), findsOneWidget);
      expect(find.textContaining('FIXTURE-PE2'), findsOneWidget);
      expect(find.textContaining('PRIVATE-HYBRID'), findsNothing);
      expect(find.textContaining('OLD-OPTIONS'), findsNothing);
      expect(find.textContaining('Review & place'), findsNothing);
      await tester.tap(find.text('Options Radar'));
      await tester.pumpAndSettle();
      expect(find.textContaining('FIXTURE-PE2'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets('unassigned and expired signals are hidden while names remain', (
    tester,
  ) async {
    final r = _Repo()..stale = true;
    await mount(tester, r);
    expect(find.textContaining('Iron Condor'), findsNothing);
    expect(find.text('No published signals'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    r.assigned = false;
    r.stale = false;
    await mount(tester, r);
    expect(find.text('Options Radar'), findsOneWidget);
    expect(find.textContaining('NIFTY-'), findsNothing);
    expect(find.byType(ExpansionTile), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
    'strategies catalog dropdowns show independent metadata and never scan details',
    (tester) async {
      await mount(tester, _Repo(), details: true);
      expect(find.byType(ExpansionTile), findsNWidgets(3));
      expect(find.text('V55-first plus compression breakout.'), findsNothing);
      await tester.tap(find.text('V55 Hybrid'));
      await tester.pumpAndSettle();
      expect(find.text('V55-first plus compression breakout.'), findsOneWidget);
      expect(find.text('Options-chain analysis.'), findsNothing);
      await tester.ensureVisible(find.text('Options Radar'));
      await tester.tap(find.text('Options Radar'));
      await tester.pumpAndSettle();
      expect(find.text('Options-chain analysis.'), findsOneWidget);
      expect(find.text('V55-first plus compression breakout.'), findsOneWidget);
      expect(find.textContaining('NIFTY-'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets('published list paginates at ten in each strategy', (
    tester,
  ) async {
    await mount(tester, _Repo()..amount = 11);
    await tester.tap(find.text('Options Radar'));
    await tester.pumpAndSettle();
    expect(find.textContaining('NIFTY-11 |'), findsNothing);
    final next = find.byTooltip('Next signal page');
    await tester.ensureVisible(next);
    await tester.tap(next);
    await tester.pumpAndSettle();
    expect(find.textContaining('NIFTY-11 |'), findsOneWidget);
    expect(find.textContaining('NIFTY-1 |'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('late tenant response cannot populate current strategy catalog', (
    tester,
  ) async {
    final r = _Repo();
    final old = r.response;
    final pending = Completer<Map<String, dynamic>>();
    r.pending = pending;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: AssignedStrategySignals(repo: r)),
      ),
    );
    await tester.pump();
    r.pending = null;
    r.assigned = false;
    r.switchScope();
    await tester.pumpAndSettle();
    pending.complete(old);
    await tester.pumpAndSettle();
    expect(find.text('Options Radar'), findsOneWidget);
    expect(find.byType(ExpansionTile), findsNothing);
    expect(find.textContaining('NIFTY-'), findsNothing);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
