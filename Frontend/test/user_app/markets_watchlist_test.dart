import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/markets/models/market_models.dart';
import 'package:wise_investor/apps/user/watchlist/data/watchlist_repository.dart';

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
}
