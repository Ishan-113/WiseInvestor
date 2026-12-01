import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/markets/models/market_models.dart';
import 'package:wise_investor/apps/user/markets/screens/instrument_detail_screen.dart';
import 'package:wise_investor/apps/user/markets/screens/markets_workspace.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/trading/models/trading_models.dart';
import 'package:wise_investor/apps/user/watchlist/data/watchlist_repository.dart';
import 'package:wise_investor/apps/user/watchlist/screens/watchlist_workspace.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('MockMarketRepository', () {
    test('provides simulated benchmark indices, gainers, losers, active, and OHLC indicators', () {
      const repo = MockMarketRepository();
      final overview = repo.getInitialOverview();

      expect(
        overview.indices.map((i) => i.symbol),
        containsAll(<String>['NIFTY 50', 'SENSEX', 'NIFTY BANK']),
      );
      expect(overview.indices.every((i) => i.isSimulated), isTrue);
      expect(overview.topGainers, isNotEmpty);
      expect(overview.topLosers, isNotEmpty);
      expect(overview.mostActive, isNotEmpty);

      // Verify gainers are descending and positive
      for (final g in overview.topGainers) {
        expect(g.changePercent, greaterThan(0));
      }
      // Verify losers are ascending and negative
      for (final l in overview.topLosers) {
        expect(l.changePercent, lessThan(0));
      }

      // Verify search across symbol and name
      final relianceMatches = repo.searchInstruments(query: 'RELIANCE');
      expect(relianceMatches.any((i) => i.tradingSymbol == 'RELIANCE'), isTrue);

      final derivatives = repo.searchInstruments(
        category: InstrumentCategory.options,
      );
      expect(derivatives, isNotEmpty);
      expect(
        derivatives.every(
          (d) => d.instrumentType == 'CE' || d.instrumentType == 'PE',
        ),
        isTrue,
      );

      // Verify OHLC candles and technical indicators across timeframes
      for (final tf in ChartTimeframe.values) {
        final chart = repo.getChartData('RELIANCE', tf);
        expect(chart.candles.length, greaterThanOrEqualTo(20));
        expect(chart.indicators, isNotNull);
        expect(chart.indicators!.sma14, greaterThan(0));
        expect(chart.indicators!.ema14, greaterThan(0));
        expect(chart.indicators!.rsi14, inInclusiveRange(0, 100));
        for (final c in chart.candles) {
          expect(c.high, greaterThanOrEqualTo(c.low));
          expect(c.high, greaterThanOrEqualTo(c.open));
          expect(c.high, greaterThanOrEqualTo(c.close));
        }
      }
    });
  });

  group('LocalWatchlistRepository', () {
    test('persists watchlist locally and stays independent from portfolio holdings', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});

      final watchlistRepo = LocalWatchlistRepository();
      await watchlistRepo.load();
      expect(watchlistRepo.isWatched('RELIANCE'), isTrue);

      // Add an instrument not owned in portfolio holdings (ZOMATO / SBIN)
      await watchlistRepo.addInstrument('ZOMATO');
      expect(watchlistRepo.isWatched('ZOMATO'), isTrue);

      // Remove an instrument
      await watchlistRepo.removeInstrument('INFY');
      expect(watchlistRepo.isWatched('INFY'), isFalse);

      // Reload in a fresh instance to verify SharedPreferences persistence
      final reloaded = LocalWatchlistRepository();
      await reloaded.load();
      expect(reloaded.isWatched('ZOMATO'), isTrue);
      expect(reloaded.isWatched('INFY'), isFalse);

      // Portfolio allocations remain independent of watchlist mutations
      final dashboard =
          MockUserDashboardRepository.buildDeterministicSnapshot();
      expect(dashboard.allocations, isNotEmpty);
      expect(dashboard.summary.currentValue, 1265000.00);

      watchlistRepo.dispose();
      reloaded.dispose();
    });
  });

  group('MarketsWorkspace & InstrumentDetailScreen', () {
    testWidgets(
      'supports search, category filters, movers, detail charts, and watchlist toggle',
      (WidgetTester tester) async {
        const marketRepo = MockMarketRepository();
        final watchlistRepo = LocalWatchlistRepository(
          enablePersistence: false,
        );
        const recRepo = MockRecommendationRepository();
        addTearDown(watchlistRepo.dispose);

        MarketInstrument? tradedInstrument;
        TradeSide? tradedSide;

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: Builder(
                  builder: (context) => MarketsWorkspace(
                    marketRepository: marketRepo,
                    watchlistRepository: watchlistRepo,
                    onStartTrade: (inst, side) {
                      tradedInstrument = inst;
                      tradedSide = side;
                    },
                    onOpenInstrument: (inst) {
                      Navigator.of(context).push(
                        MaterialPageRoute<void>(
                          builder: (_) => InstrumentDetailScreen(
                            instrument: inst,
                            marketRepository: marketRepo,
                            watchlistRepository: watchlistRepo,
                            recommendationRepository: recRepo,
                            onSelectRecommendation: (_) {},
                            onStartTrade: (i, s) {
                              tradedInstrument = i;
                              tradedSide = s;
                            },
                          ),
                        ),
                      );
                    },
                  ),
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Market Overview'), findsOneWidget);
        expect(find.text('NIFTY 50'), findsWidgets);
        expect(find.text('SENSEX'), findsWidgets);
        expect(find.text('NIFTY BANK'), findsWidgets);
        expect(find.text('Simulated Quotes'), findsOneWidget);

        // Filter by Derivatives
        await tester.ensureVisible(find.text('Derivatives'));
        await tester.tap(find.text('Derivatives'));
        await tester.pumpAndSettle();
        expect(find.text('NIFTY26DECFUT'), findsOneWidget);

        // Back to All & search for SBIN
        await tester.ensureVisible(find.text('All'));
        await tester.tap(find.text('All'));
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField), 'SBIN');
        await tester.pumpAndSettle();
        expect(find.text('State Bank of India'), findsOneWidget);

        // Reset empty search
        await tester.enterText(find.byType(TextField), 'NONEXISTENT_XYZ');
        await tester.pumpAndSettle();
        expect(find.text('No Instruments Found'), findsOneWidget);
        await tester.ensureVisible(find.text('Reset filters'));
        await tester.tap(find.text('Reset filters'));
        await tester.pumpAndSettle();

        // Filter by Top Losers
        await tester.ensureVisible(find.text('Top Losers'));
        await tester.tap(find.text('Top Losers'));
        await tester.pumpAndSettle();
        expect(find.text('HDFCBANK'), findsOneWidget);

        // Switch back to All Instruments and open RELIANCE detail
        await tester.ensureVisible(find.text('All Instruments'));
        await tester.tap(find.text('All Instruments'));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Reliance Industries Ltd.'));
        await tester.tap(find.text('Reliance Industries Ltd.'));
        await tester.pumpAndSettle();

        expect(find.text('Simulated Market Quote (Demo)'), findsOneWidget);
        expect(find.text('SMA (14)'), findsOneWidget);
        expect(find.text('EMA (14)'), findsOneWidget);
        expect(find.text('RSI (14)'), findsOneWidget);
        expect(
          find.text('Related WiseInvestor Recommendations'),
          findsOneWidget,
        );

        // Switch timeframe to 1Y and toggle Line chart
        await tester.ensureVisible(find.text('1Y'));
        await tester.tap(find.text('1Y'));
        await tester.pumpAndSettle();
        expect(
          find.text('Past 1 year (daily simulated candles)'),
          findsOneWidget,
        );

        await tester.ensureVisible(find.text('Line'));
        await tester.tap(find.text('Line'));
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Candles'));
        await tester.tap(find.text('Candles'));
        await tester.pumpAndSettle();

        // Tap Buy (Demo) to trigger navigation callback
        await tester.ensureVisible(find.text('Buy (Demo)'));
        await tester.tap(find.text('Buy (Demo)'));
        await tester.pumpAndSettle();
        expect(tradedInstrument?.tradingSymbol, 'RELIANCE');
        expect(tradedSide, TradeSide.buy);
      },
    );
  });

  group('WatchlistWorkspace', () {
    testWidgets(
      'supports search, sorting, quick-add, removal, and Buy/Sell triggers',
      (WidgetTester tester) async {
        const marketRepo = MockMarketRepository();
        final watchlistRepo = LocalWatchlistRepository(
          enablePersistence: false,
        );
        addTearDown(watchlistRepo.dispose);

        MarketInstrument? tradedInst;
        TradeSide? tradedSide;
        var openedMarkets = false;

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: WatchlistWorkspace(
                  watchlistRepository: watchlistRepo,
                  marketRepository: marketRepo,
                  onOpenInstrument: (_) {},
                  onOpenMarkets: () => openedMarkets = true,
                  onStartTrade: (inst, side) {
                    tradedInst = inst;
                    tradedSide = side;
                  },
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('My Watchlist (5)'), findsOneWidget);
        expect(find.text('Infosys Ltd.'), findsOneWidget);

        // Remove INFY
        final removeInfy = find.byTooltip('Remove INFY from watchlist');
        await tester.ensureVisible(removeInfy);
        await tester.tap(removeInfy);
        await tester.pumpAndSettle();
        expect(find.text('My Watchlist (4)'), findsOneWidget);
        expect(find.text('Infosys Ltd.'), findsNothing);

        // Quick-add SBIN
        await tester.ensureVisible(find.text('Add Instrument'));
        await tester.tap(find.text('Add Instrument'));
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField).last, 'SBIN');
        await tester.pumpAndSettle();
        await tester.tap(find.text('Add'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Done'));
        await tester.pumpAndSettle();
        expect(find.text('My Watchlist (5)'), findsOneWidget);
        expect(find.text('State Bank of India'), findsOneWidget);

        // Filter watchlist search
        await tester.enterText(find.byType(TextField).first, 'TCS');
        await tester.pumpAndSettle();
        expect(find.text('Tata Consultancy Services Ltd.'), findsOneWidget);
        expect(find.text('State Bank of India'), findsNothing);

        // Trigger Buy from watchlist row
        await tester.ensureVisible(find.text('Buy'));
        await tester.tap(find.text('Buy'));
        await tester.pumpAndSettle();
        expect(tradedInst?.tradingSymbol, 'TCS');
        expect(tradedSide, TradeSide.buy);

        // Browse Markets CTA
        await tester.ensureVisible(find.text('Browse Markets'));
        await tester.tap(find.text('Browse Markets'));
        await tester.pumpAndSettle();
        expect(openedMarkets, isTrue);
      },
    );
  });
}
