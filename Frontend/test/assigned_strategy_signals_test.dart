import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/assigned_strategy_signals.dart';

class _Repo extends Fake implements ApiRecommendationRepository {
  bool assigned = true;
  bool hybrid = false;
  bool hybridExecution = false;
  int? reviewId = 55;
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
        'available': hybrid,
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
            if (hybrid)
              {
                'code': 'v55-hybrid',
                'name': 'V55 Hybrid',
                'version': 'v1',
                'enabled': true,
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
        if (hybridExecution && reviewId != null) 'live_review_id': reviewId,
        'observed_at': '2026-12-28T04:11:05Z',
        'result': {
          'entry': 123.45,
          'stop': 120,
          'target': 133.5,
          'model_quantity_ceiling': 10,
        },
        'expires_at': DateTime.now()
            .add(Duration(minutes: stale ? -1 : 1))
            .toIso8601String(),
        'execution_enabled': hybridExecution,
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
  ValueChanged<int>? onReviewOrder,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: SingleChildScrollView(
          child: AssignedStrategySignals(
            repo: repo,
            showDetails: details,
            onReviewOrder: onReviewOrder,
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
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
      expect(find.text('Refresh feed'), findsNWidgets(3));
      expect(find.text('No signals yet'), findsNWidgets(3));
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
    expect(find.text('No signals yet'), findsNWidgets(3));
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
    'strategies catalog dropdowns show independently authorized published signals',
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
      expect(find.textContaining('NIFTY-'), findsOneWidget);
      expect(find.textContaining('PRIVATE-HYBRID'), findsNothing);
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

  testWidgets(
    'published Hybrid has separate price metrics without fake order control',
    (tester) async {
      tester.view.physicalSize = const Size(360, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await mount(tester, _Repo()..hybrid = true);
      await tester.tap(find.text('V55 Hybrid'));
      await tester.pumpAndSettle();
      expect(find.text('PRIVATE-HYBRID'), findsOneWidget);
      for (final label in [
        'Entry',
        'Stop-loss',
        'Target',
        'BUY',
        'Analyst-published plan',
        '09:41:05 IST',
        'Model limit: 10 shares',
      ]) {
        expect(find.text(label), findsOneWidget);
      }
      expect(find.text('₹123.45'), findsOneWidget);
      expect(find.text('Review & place trade'), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

  testWidgets(
    'Hybrid review action requires backend approved id and explicit callback',
    (tester) async {
      final repo = _Repo()
        ..hybrid = true
        ..hybridExecution = true;
      final reviewed = <int>[];
      await mount(tester, repo, onReviewOrder: reviewed.add);
      await tester.tap(find.text('V55 Hybrid'));
      await tester.pumpAndSettle();
      final action = find.text('Review & place trade');
      expect(action, findsOneWidget);
      await tester.ensureVisible(action);
      await tester.tap(action);
      expect(reviewed, [55]);
      // The old rendered button exists until the next Flutter frame.
      final oldAction = tester
          .widget<FilledButton>(
            find.widgetWithText(FilledButton, 'Review & place trade'),
          )
          .onPressed!;
      final pending = Completer<Map<String, dynamic>>();
      repo.pending = pending;
      repo.switchScope();
      oldAction();
      expect(reviewed, [55]);
      pending.complete(repo.response);
      repo.pending = null;
      await tester.pumpAndSettle();

      await tester.pumpWidget(const SizedBox.shrink());
      repo.reviewId = null;
      await mount(tester, repo, onReviewOrder: reviewed.add);
      expect(find.text('Review & place trade'), findsNothing);
      expect(find.text('PRIVATE-HYBRID'), findsNothing);
      expect(
        find.byKey(const ValueKey('strategy:v55-hybrid:false')),
        findsNothing,
      );
      await tester.pumpWidget(const SizedBox.shrink());
      repo.reviewId = 55;
      repo.stale = true;
      await mount(tester, repo, onReviewOrder: reviewed.add);
      expect(find.text('Review & place trade'), findsNothing);
      expect(find.text('PRIVATE-HYBRID'), findsNothing);
      expect(
        find.byKey(const ValueKey('strategy:v55-hybrid:false')),
        findsNothing,
      );
      await tester.pumpWidget(const SizedBox.shrink());
      repo.stale = false;
      repo.hybridExecution = false;
      await mount(tester, repo, onReviewOrder: reviewed.add);
      await tester.tap(find.text('V55 Hybrid'));
      await tester.pumpAndSettle();
      expect(find.text('PRIVATE-HYBRID'), findsOneWidget);
      expect(find.text('Review & place trade'), findsNothing);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );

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
