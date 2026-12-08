import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/data/mock_user_dashboard_repository.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/market_watchlist_section.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/markets/models/market_models.dart';
import 'package:wise_investor/apps/user/markets/screens/instrument_detail_screen.dart';
import 'package:wise_investor/apps/user/markets/screens/markets_workspace.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/data/suggestion_decision_repository.dart';
import 'package:wise_investor/apps/user/recommendations/models/recommendation_models.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendations_screen.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
import 'package:wise_investor/apps/user/trading/screens/orders_and_activity_workspace.dart';
import 'package:wise_investor/apps/user/watchlist/data/watchlist_repository.dart';
import 'package:wise_investor/apps/user/watchlist/screens/watchlist_workspace.dart';
import 'package:wise_investor/shared/components/components.dart';

import '../support/fake_auth_service.dart';

class _FailingThenRecoveringMarketRepository extends MockMarketRepository {
  _FailingThenRecoveringMarketRepository({this.shouldFail = true});

  bool shouldFail;

  @override
  Future<MarketOverviewData> fetchOverview() async {
    if (shouldFail) {
      throw Exception('Simulated refresh failure');
    }
    return getInitialOverview();
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('Suggestions Directory & Historical/Cancelled/Expired Handling', () {
    testWidgets(
      'Dashboard View All Suggestions opens full directory, handles Closed/Cancelled/Expired read-only states, and displays multi-leg details',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(1280, 900);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              repository: const MockUserDashboardRepository(),
              marketRepository: const MockMarketRepository(),
              recommendationRepository: const MockRecommendationRepository(),
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        final viewAllRecs = find.text('View All Recommendations');
        await tester.ensureVisible(viewAllRecs);
        await tester.tap(viewAllRecs);
        await tester.pumpAndSettle();

        expect(find.text('Recommendations (6)'), findsOneWidget);

        // Open Completed recommendation detail and verify closed/non-actionable state
        await tester.ensureVisible(
          find.text('Private Banking Mean Reversion (Completed)'),
        );
        await tester.tap(
          find.text('Private Banking Mean Reversion (Completed)'),
        );
        await tester.pumpAndSettle();
        expect(find.text('Closed On'), findsOneWidget);
        expect(find.text('YES, ACCEPT'), findsNothing);
        expect(find.text('NO, DECLINE'), findsNothing);
        expect(find.text('Place All'), findsNothing);
        expect(find.text('Close'), findsOneWidget);

        await tester.pageBack();
        await tester.pumpAndSettle();

        // Filter Options category and open NIFTY Bull Call Spread Strategy
        final optionsChip = find.byWidgetPredicate(
          (w) => w is Semantics && w.properties.label == 'Filter by Options',
        );
        await tester.ensureVisible(optionsChip);
        await tester.tap(optionsChip);
        await tester.pumpAndSettle();
        expect(find.text('Recommendations (2)'), findsOneWidget);

        await tester.tap(find.text('NIFTY Bull Call Spread Strategy'));
        await tester.pumpAndSettle();
        expect(find.text('Strategy Legs (2)'), findsOneWidget);
        expect(find.text('Place All'), findsOneWidget);
        expect(find.text('Close'), findsOneWidget);
        expect(find.text('YES, ACCEPT'), findsNothing);
        expect(find.text('NO, DECLINE'), findsNothing);
        expect(tester.takeException(), isNull);
      },
    );

    testWidgets(
      'RecommendationsScreen handles Expired, Cancelled, and Updated suggestion states safely',
      (WidgetTester tester) async {
        final now = DateTime(2026, 11, 30, 10, 0);
        final expiredRec = WiseRecommendation(
          id: 901,
          recommendationCode: 'REC-EXP-901',
          title: 'Expired Nifty Idea',
          description: 'Validity window already elapsed.',
          rationale: 'Sample',
          strategyType: RecommendationStrategyType.bullish,
          category: RecommendationCategory.equity,
          underlyingSymbol: 'RELIANCE',
          exchangeCode: 'NSE',
          riskLevel: RecommendationRiskLevel.low,
          validity: RecommendationValidity.intraday,
          status: RecommendationStatus.active,
          publishedAt: DateTime(2026, 11, 28, 9, 30),
          entryEnd: DateTime(2026, 11, 29, 15, 30),
          version: 1,
          legs: const <RecommendationLegModel>[],
        );
        final cancelledRec = WiseRecommendation(
          id: 902,
          recommendationCode: 'REC-CANC-902',
          title: 'Cancelled Bank Nifty Idea',
          description: 'Cancelled by research desk.',
          rationale: 'Sample',
          strategyType: RecommendationStrategyType.bearish,
          category: RecommendationCategory.options,
          underlyingSymbol: 'BANKNIFTY',
          exchangeCode: 'NFO',
          riskLevel: RecommendationRiskLevel.high,
          validity: RecommendationValidity.swing,
          status: RecommendationStatus.withdrawn,
          publishedAt: DateTime(2026, 11, 29, 9, 30),
          version: 1,
          legs: const <RecommendationLegModel>[],
        );

        final decisionRepo = LocalSuggestionDecisionRepository(
          persistToStorage: false,
          clock: () => now,
        );
        addTearDown(decisionRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: RecommendationsScreen(
              recommendationRepository: _FixedListRecommendationRepository(
                <WiseRecommendation>[expiredRec, cancelledRec],
              ),
              decisionRepository: decisionRepo,
              clock: () => now,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('Recommendations (2)'), findsOneWidget);

        // Expired filter shows expiredRec; opening detail disables Accept/Decline
        await tester.tap(
          find.byWidgetPredicate(
            (w) =>
                w is Semantics &&
                w.properties.label == 'Filter recommendations by Expired',
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Recommendations (1)'), findsOneWidget);
        await tester.tap(find.text('Expired Nifty Idea'));
        await tester.pumpAndSettle();
        expect(find.text('Recommendation Expired'), findsOneWidget);
        expect(find.text('Place All'), findsNothing);
        expect(find.text('Close'), findsOneWidget);
        await tester.pageBack();
        await tester.pumpAndSettle();

        // All filter shows Cancelled status cleanly
        final allChip = find.byWidgetPredicate(
          (w) =>
              w is Semantics &&
              w.properties.label == 'Filter recommendations by All',
        );
        await tester.ensureVisible(allChip);
        await tester.tap(allChip);
        await tester.pumpAndSettle();
        await tester.ensureVisible(find.text('Cancelled Bank Nifty Idea'));
        await tester.tap(find.text('Cancelled Bank Nifty Idea'));
        await tester.pumpAndSettle();
        expect(
          find.text('Recommendation Cancelled by Research Desk'),
          findsOneWidget,
        );
        expect(find.text('Place All'), findsNothing);
        expect(find.text('Close'), findsOneWidget);
      },
    );
  });

  group('Dashboard Market Snapshot & Instrument Detail Cross-Linking', () {
    testWidgets(
      'tapping NIFTY 50 on Dashboard opens InstrumentDetailScreen with related NIFTY suggestions and Markets shortcut works',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(1280, 900);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: UserHomeScreen(
              environmentLabel: 'development',
              authService: FakeAuthService(
                initialSession: FakeAuthService.authenticatedSession(),
              ),
              repository: const MockUserDashboardRepository(),
              marketRepository: const MockMarketRepository(),
              recommendationRepository: const MockRecommendationRepository(),
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        final niftyTile = find.descendant(
          of: find.byType(MarketWatchlistSection),
          matching: find.text('NIFTY 50'),
        );
        await tester.ensureVisible(niftyTile);
        await tester.tap(niftyTile);
        await tester.pumpAndSettle();

        expect(find.byType(InstrumentDetailScreen), findsOneWidget);
        expect(find.text('Related Researcher Recommendations'), findsOneWidget);
        expect(find.text('NIFTY Bull Call Spread Strategy'), findsOneWidget);

        await tester.pageBack();
        await tester.pumpAndSettle();

        final marketsShortcut = find.descendant(
          of: find.byType(MarketWatchlistSection),
          matching: find.text('Market'),
        );
        await tester.ensureVisible(marketsShortcut);
        await tester.tap(marketsShortcut);
        await tester.pumpAndSettle();

        expect(find.byType(MarketsWorkspace), findsOneWidget);
        expect(find.text('Market Indices & Status'), findsOneWidget);
      },
    );
  });

  group('Markets, Watchlist & My Trades Edge States', () {
    testWidgets('MarketsWorkspace handles refresh error with Retry recovery', (
      WidgetTester tester,
    ) async {
      final marketRepo = _FailingThenRecoveringMarketRepository(
        shouldFail: true,
      );
      final watchlistRepo = LocalWatchlistRepository(enablePersistence: false);
      addTearDown(watchlistRepo.dispose);

      await tester.pumpWidget(
        MaterialApp(
          theme: UserTheme.light,
          home: Scaffold(
            body: SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: MarketsWorkspace(
                marketRepository: marketRepo,
                watchlistRepository: watchlistRepo,
                onOpenInstrument: (_) {},
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final refreshButton = find.byTooltip('Refresh simulated quotes');
      await tester.tap(refreshButton);
      await tester.pumpAndSettle();

      expect(find.text('Refresh Unavailable'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);

      marketRepo.shouldFail = false;
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();

      expect(find.text('Refresh Unavailable'), findsNothing);
    });

    testWidgets(
      'WatchlistWorkspace quick-add dialog displays empty state when search has no matches',
      (WidgetTester tester) async {
        const marketRepo = MockMarketRepository();
        final watchlistRepo = LocalWatchlistRepository(
          enablePersistence: false,
        );
        addTearDown(watchlistRepo.dispose);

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
                  onOpenMarkets: () {},
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.ensureVisible(find.text('Add Instrument'));
        await tester.tap(find.text('Add Instrument'));
        await tester.pumpAndSettle();

        await tester.enterText(find.byType(TextField).last, 'ZZZZ_NONE');
        await tester.pumpAndSettle();
        expect(find.text('No Matching Instruments'), findsOneWidget);
      },
    );

    testWidgets(
      'OrdersAndActivityWorkspace dialog fits 360px mobile width cleanly',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(360, 700);

        final now = DateTime(2026, 11, 30, 15, 0);
        final orderRepo = MockOrderRepository(clock: () => now);
        addTearDown(orderRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: OrdersAndActivityWorkspace(
                  orderRepository: orderRepo,
                  clock: () => now,
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        await tester.ensureVisible(find.text('TCS').first);
        await tester.tap(find.text('TCS').first);
        await tester.pumpAndSettle();
        expect(find.text('Order DEMO-ORD-2026-101'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await tester.tap(find.text('Close'));
        await tester.pumpAndSettle();
      },
    );
  });

  group('Global Responsiveness & Theme Matrix (360 / 800 / 1280)', () {
    for (final width in const <double>[360, 800, 1280]) {
      for (final isDark in const <bool>[false, true]) {
        testWidgets(
          'navigates all 6 destinations at ${width.toInt()}px in ${isDark ? "Dark" : "Light"} theme without layout errors',
          (WidgetTester tester) async {
            addTearDown(tester.view.resetPhysicalSize);
            addTearDown(tester.view.resetDevicePixelRatio);
            tester.view.devicePixelRatio = 1.0;
            tester.view.physicalSize = Size(width, 840);

            await tester.pumpWidget(
              MaterialApp(
                theme: isDark ? UserTheme.dark : UserTheme.light,
                home: UserHomeScreen(
                  environmentLabel: 'development',
                  authService: FakeAuthService(
                    initialSession: FakeAuthService.authenticatedSession(),
                  ),
                  clock: () => DateTime(2026, 11, 30, 10, 0),
                ),
              ),
            );
            await tester.pumpAndSettle();

            if (width >= 1024) {
              // Desktop sidebar (7 primary destinations, no Account)
              for (final dest in const <String>[
                'Recommendations',
                'My Trades',
                'Market',
                'Watchlist',
                'Subscription',
                'Help & Support',
                'Dashboard',
              ]) {
                await tester.tap(
                  find.descendant(
                    of: find.byType(AppSidebarNav),
                    matching: find.text(dest),
                  ),
                );
                await tester.pumpAndSettle();
              }
            } else if (width >= 600) {
              // Tablet navigation rail (7 primary destinations, no Account)
              for (final dest in const <String>[
                'Recommendations',
                'My Trades',
                'Market',
                'Watchlist',
                'Subscription',
                'Help & Support',
                'Dashboard',
              ]) {
                await tester.tap(
                  find.descendant(
                    of: find.byType(AppNavigationRailNav),
                    matching: find.text(dest),
                  ),
                );
                await tester.pumpAndSettle();
              }
            } else {
              // Mobile bottom nav + More sheet
              for (final icon in const <IconData>[
                Icons.lightbulb_outline_rounded,
                Icons.receipt_long_outlined,
                Icons.candlestick_chart_outlined,
              ]) {
                await tester.tap(
                  find.descendant(
                    of: find.byType(AppBottomNav),
                    matching: find.byIcon(icon),
                  ),
                );
                await tester.pumpAndSettle();
              }
              for (final overflowDest in const <String>[
                'Watchlist',
                'Subscription',
                'Help & Support',
              ]) {
                await tester.tap(
                  find.descendant(
                    of: find.byType(AppBottomNav),
                    matching: find.text('More'),
                  ),
                );
                await tester.pumpAndSettle();
                await tester.tap(find.text(overflowDest).last);
                await tester.pumpAndSettle();
              }
            }

            // Account Settings is accessed via header Account menu
            await tester.tap(find.byTooltip('Account menu'));
            await tester.pumpAndSettle();
            await tester.tap(find.text('Account Settings'));
            await tester.pumpAndSettle();

            final layoutError = tester.takeException();
            expect(layoutError?.toStringDeep(), isNull);
          },
        );
      }
    }
  });
}

class _FixedListRecommendationRepository implements RecommendationRepository {
  const _FixedListRecommendationRepository(this.items);

  final List<WiseRecommendation> items;

  @override
  Future<WiseRecommendation?> fetchById(int id) async => getById(id);

  @override
  Future<List<WiseRecommendation>> fetchRecommendations() async => items;

  @override
  List<WiseRecommendation> forInstrument(String symbol) =>
      items.where((r) => r.underlyingSymbol == symbol).toList(growable: false);

  @override
  List<WiseRecommendation> forStrategies() => items;

  @override
  WiseRecommendation? getById(int id) {
    for (final item in items) {
      if (item.id == id) return item;
    }
    return null;
  }

  @override
  List<WiseRecommendation> getInitialRecommendations() => items;
}
