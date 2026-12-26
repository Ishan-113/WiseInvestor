import 'dart:convert';

import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/screens/v55_trade_ledger.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final data = jsonDecode(
    File('../Backend/apps/recommendations/v55/v55_sma9_backtest.json')
        .readAsStringSync(),
  ) as Map<String, dynamic>;
  test('backend ledger reconciles with historical card', () async {
    final rows = data['trades'] as List;
    expect(rows.length, 690);
    expect(rows.where((r) => r['net'] > 0).length, 285);
    expect(rows.where((r) => r['net'] < 0).length, 405);
    expect(rows.map((r) => r['date']).toSet().length, 520);
    expect(
      rows.fold<int>(0, (sum, r) => sum + ((r['net'] as num) * 100).round()),
      20487513,
    );
    expect(rows.where((r) => r['partial_qty'] > 0).length, 33);
    expect(data['kind'], 'historical_simulation');
  });

  testWidgets('daily and subscriber records stay separate', (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    Future<Map<String, dynamic>> daily(String kind) async => {
      'sessions': kind == 'daily'
          ? [
              {'date': '2026-12-23', 'status': 'no_snapshot'},
            ]
          : [],
      'trades': kind == 'forward'
          ? [
              {
                'date': '2026-12-22',
                'ticker': 'SCI',
                'shares': 14,
                'wallet': 20000,
                'entry_time': '09:32:39',
                'entry': '220.90',
                'exit_time': '12:00',
                'exit': '224.20',
                'net': '40.01',
              },
            ]
          : [],
    };
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: V55DailyLedgerButton(load: daily)),
      ),
    );
    await tester.tap(find.text('Daily trade records'));
    await tester.pumpAndSettle();
    expect(find.textContaining('no_snapshot'), findsNothing);
    await tester.tap(find.text('Session coverage (1)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('no_snapshot'), findsOneWidget);
    await tester.tap(find.text('Strategy simulation (daily)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('My forward-test fills').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('SCI'), findsOneWidget);
    expect(find.textContaining('09:32:39'), findsOneWidget);
    expect(find.textContaining('no_snapshot'), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
