import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/recommendations/screens/strategy_performance.dart';

Map<String, dynamic> dataset(String date, String symbol, int n) {
  final metrics = <String, dynamic>{
    'net_pnl': n,
    'gross_pnl': n,
    'total_trades': 1,
    'wins': n > 0 ? 1 : 0,
    'losses': n < 0 ? 1 : 0,
    'win_rate': n > 0 ? 100 : 0,
    'profit_factor': null,
    'max_drawdown': 0,
    'pnl_basis': 'net',
    'ce_trades': 0,
    'pe_trades': 0,
    'equity_curve': [
      {'date': date, 'cumulative_pnl': n, 'drawdown': 0},
    ],
    'duplicate_trade_ids': [],
  };
  return {
    'summary': metrics,
    'export_ready': true,
    'checks': {'mismatched_days': [], 'missing_days': []},
    'days': [
      {
        'date': date,
        'summary': metrics,
        'running_total': n,
        'trades': [
          {
            'tradingsymbol': symbol,
            'side': 'BUY',
            'qty': 1,
            'entry_time': '${date}T09:30:00+05:30',
            'exit_time': '${date}T12:00:00+05:30',
            'entry_price': 220,
            'exit_price': 224,
            'exit_qty': 1,
            'gross_pnl': n,
            'charges': 0,
            'net_pnl': n,
            'strategy': 'v55_long',
            'execution_source': 'simulation',
          },
        ],
      },
    ],
  };
}

void main() {
  testWidgets('server page requests and admin-only export visibility', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    int requested = 0;
    bool admin = false;
    Future<Map<String, dynamic>> loadPage(
      int wallet,
      String from,
      String to,
      int page,
    ) async {
      requested = page;
      final a = dataset(page == 1 ? '2026-10-01' : '2026-09-01', 'ARCHIVE', 30);
      a['pagination'] = {'count': 41, 'pages': 3, 'page': page};
      a['first_date'] = '2026-08-01';
      a['last_date'] = '2026-10-01';
      return {
        'can_export_pdf': admin,
        'backtest': a,
        'forward': dataset('2026-12-22', 'SCI', -20),
      };
    }

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: StrategyPerformanceButton(
            load: (w, f, t) => loadPage(w, f, t, 1),
            loadPage: loadPage,
            exportPdf: (w, f, t, m) async => {},
          ),
        ),
      ),
    );
    await tester.tap(find.text('Daily performance'));
    await tester.pumpAndSettle();
    expect(find.text('Export PDF'), findsNothing);
    expect(find.text('41 trading days'), findsOneWidget);
    await tester.ensureVisible(find.byTooltip('Next page'));
    await tester.tap(find.byTooltip('Next page'));
    await tester.pumpAndSettle();
    expect(requested, 2);
    await tester.ensureVisible(find.text('Page 2 of 3'));
    expect(find.text('Page 2 of 3'), findsOneWidget);
    admin = true;
    await tester.tap(find.text('Clear'));
    await tester.pumpAndSettle();
    expect(requested, 1);
    await tester.ensureVisible(find.text('Export PDF'));
    expect(find.text('Export PDF'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final size in [const Size(390, 844), const Size(1280, 900)]) {
    testWidgets('comparison and expandable days at $size', (tester) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      Future<Map<String, dynamic>> load(
        int wallet,
        String from,
        String to,
      ) async {
        expect(wallet, 100000);
        return {
          'backtest': dataset('2026-10-01', 'ARCHIVE', 30),
          'forward': dataset('2026-12-22', 'SCI', -24875),
        };
      }

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: StrategyPerformanceButton(load: load)),
        ),
      );
      await tester.tap(find.text('Daily performance'));
      await tester.pumpAndSettle();
      expect(find.text('Strategy performance'), findsOneWidget);
      expect(find.textContaining("wallet"), findsNothing);
      expect(find.text("Drawdown (INR)"), findsNothing);
      await tester.enterText(find.byType(TextField).first, '10/01/26');
      await tester.tap(find.text('Apply'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      final mode = find.byKey(const Key("forward-mode"));
      final forwardCard = find.byKey(
        const ValueKey<String>('performance-card:Your forward test'),
      );
      final historicalCard = find.byKey(
        const ValueKey<String>('performance-card:Historical backtest'),
      );
      final forwardBody = find.descendant(
        of: forwardCard,
        matching: find.text('Net P&L after modeled costs'),
      );
      await tester.ensureVisible(forwardBody);
      await tester.pumpAndSettle();
      await tester.tap(forwardBody);
      await tester.pumpAndSettle();
      expect(tester.widget<ChoiceChip>(mode).selected, isTrue);
      final historicalBody = find.descendant(
        of: historicalCard,
        matching: find.text('Net P&L after modeled costs'),
      );
      await tester.ensureVisible(historicalBody);
      await tester.pumpAndSettle();
      await tester.tap(historicalBody);
      await tester.pumpAndSettle();
      expect(tester.widget<ChoiceChip>(mode).selected, isFalse);
      await tester.ensureVisible(forwardBody);
      await tester.pumpAndSettle();
      await tester.tap(forwardBody);
      await tester.pumpAndSettle();
      expect(tester.widget<ChoiceChip>(mode).selected, isTrue);
      final curve = find.byKey(const Key('performance-equity-curve'));
      await tester.ensureVisible(curve);
      await tester.pumpAndSettle();
      final dynamic painter = tester.widget<CustomPaint>(curve).painter;
      expect(painter.accent, Theme.of(tester.element(curve)).colorScheme.error);
      expect(find.text('-₹24,875.00'), findsWidgets);
      final day = find.text('12/22/26');
      await tester.scrollUntilVisible(
        day,
        180,
        scrollable: find
            .descendant(
              of: find.byKey(const Key("performance-scroll")),
              matching: find.byType(Scrollable),
            )
            .first,
      );
      await tester.ensureVisible(day);
      await tester.pumpAndSettle();
      await tester.tap(day);
      await tester.pumpAndSettle();
      expect(find.textContaining('SCI'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
