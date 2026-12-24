import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/data/api_recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/assigned_strategy_signals.dart';

class _Repo extends Fake implements ApiRecommendationRepository {
  bool assigned = true;
  bool enabled = true;
  bool stale = false;
  @override
  Future<Map<String, dynamic>> assignedStrategySignals() async => {
    'strategies': assigned
        ? [
            {
              'code': 'options-radar',
              'name': 'Options Radar',
              'enabled': enabled,
            },
            {'code': 'another', 'name': 'Another strategy', 'enabled': false},
          ]
        : [],
    'signals': assigned && enabled
        ? [
            {
              'id': 3,
              'strategy': 'options-radar',
              'symbol': 'NIFTY',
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
          ]
        : [],
  };
}

void main() {
  testWidgets('disabled research uses compact mobile status without overflow', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final repo = _Repo()..enabled = false;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: AssignedStrategySignals(repo: repo),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Options Radar'), findsOneWidget);
    expect(find.text('Strategy not available for execution.'), findsWidgets);
    expect(find.byType(ExpansionTile), findsNothing);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('assigned strategy shows research legs but no execution button', (
    tester,
  ) async {
    final r = _Repo();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(child: AssignedStrategySignals(repo: r)),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Other strategy signals'), findsOneWidget);
    expect(find.text('Options Radar'), findsOneWidget);
    expect(find.text('Another strategy'), findsOneWidget);
    expect(find.textContaining('NIFTY'), findsOneWidget);
    expect(find.textContaining('75% rule agreement'), findsOneWidget);
    expect(find.textContaining('FIXTURE-PE2'), findsOneWidget);
    expect(find.textContaining('Review & place'), findsNothing);
    expect(find.text('Assigned strategies'), findsNothing);
    await tester.tap(find.text('Options Radar'));
    await tester.pumpAndSettle();
    expect(find.textContaining('FIXTURE-PE2'), findsNothing);
    await tester.tap(find.text('Options Radar'));
    await tester.pumpAndSettle();
    expect(find.textContaining('FIXTURE-PE2'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('unassigned and expired signals do not appear', (tester) async {
    final r = _Repo()..stale = true;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: AssignedStrategySignals(repo: r)),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('Iron Condor'), findsNothing);
    expect(find.text('No fresh published research signals'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    r.assigned = false;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: AssignedStrategySignals(repo: r)),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Options Radar'), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });
}
