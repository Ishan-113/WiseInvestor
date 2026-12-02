import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:wise_investor/apps/user/account/data/broker_repository.dart';
import 'package:wise_investor/apps/user/app/user_theme.dart';
import 'package:wise_investor/apps/user/dashboard/widgets/market_watchlist_section.dart';
import 'package:wise_investor/apps/user/markets/data/market_repository.dart';
import 'package:wise_investor/apps/user/markets/models/market_models.dart';
import 'package:wise_investor/apps/user/markets/screens/instrument_detail_screen.dart';
import 'package:wise_investor/apps/user/markets/screens/markets_workspace.dart';
import 'package:wise_investor/apps/user/recommendations/data/recommendation_repository.dart';
import 'package:wise_investor/apps/user/recommendations/screens/recommendations_screen.dart';
import 'package:wise_investor/apps/user/screens/user_home_screen.dart';
import 'package:wise_investor/apps/user/shared/broker_boundary.dart';
import 'package:wise_investor/apps/user/trading/data/order_repository.dart';
import 'package:wise_investor/apps/user/trading/models/trading_models.dart';
import 'package:wise_investor/apps/user/trading/screens/orders_and_activity_workspace.dart';
import 'package:wise_investor/apps/user/trading/widgets/equity_trade_ticket.dart';
import 'package:wise_investor/apps/user/trading/widgets/strategy_builder_view.dart';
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

class _NoDividendOrderRepository extends MockOrderRepository {
  _NoDividendOrderRepository({required super.clock});

  @override
  List<AccountActivityRecord> get activities => super.activities
      .where((a) => a.category != AccountActivityCategory.dividend)
      .toList(growable: false);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('Recommendations Directory & Historical Detail Handling', () {
    testWidgets(
      'Dashboard View all opens all 6 recommendations, filters historical ideas, and loads active strategy into Trade',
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
              clock: () => DateTime(2026, 11, 30, 10, 0),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // RecommendationsPreviewSection renders View all button next to Demo Research
        final viewAllRecs = find.widgetWithText(AppButton, 'View all').last;
        await tester.ensureVisible(viewAllRecs);
        await tester.tap(viewAllRecs);
        await tester.pumpAndSettle();

        expect(find.byType(RecommendationsScreen), findsOneWidget);
        expect(
          find.text('WiseInvestor Research Directory (6)'),
          findsOneWidget,
        );

        // Filter to Historical / Closed and verify Completed + Withdrawn entries
        final historicalChip = find.byWidgetPredicate(
          (w) =>
              w is Semantics &&
              w.properties.label ==
                  'Filter recommendations by Historical / Closed',
        );
        await tester.ensureVisible(historicalChip);
        await tester.tap(historicalChip);
        await tester.pumpAndSettle();
        expect(
          find.text('WiseInvestor Research Directory (2)'),
          findsOneWidget,
        );
        expect(
          find.text('Private Banking Mean Reversion (Completed)'),
          findsOneWidget,
        );
        expect(
          find.text('Banking Pullback Short Watch (Withdrawn)'),
          findsOneWidget,
        );

        // Open Completed recommendation detail and verify closed date + non-actionable notice
        await tester.tap(
          find.text('Private Banking Mean Reversion (Completed)'),
        );
        await tester.pumpAndSettle();
        expect(find.text('Closed / Archived On'), findsOneWidget);
        expect(
          find.text('Historical / Non-Actionable Status (Completed)'),
          findsOneWidget,
        );
        expect(
          find.text('Draft Simulated Order in Trade (Demo)'),
          findsNothing,
        );

        // Go back to directory, reset to All Ideas, filter Options, and load REC-DEMO-102 into Trade
        await tester.pageBack();
        await tester.pumpAndSettle();

        final allIdeasChip = find.byWidgetPredicate(
          (w) =>
              w is Semantics &&
              w.properties.label == 'Filter recommendations by All Ideas',
        );
        await tester.tap(allIdeasChip);
        await tester.pumpAndSettle();

        final optionsChip = find.byWidgetPredicate(
          (w) =>
              w is Semantics &&
              w.properties.label ==
                  'Filter recommendations by Options category',
        );
        await tester.tap(optionsChip);
        await tester.pumpAndSettle();
        expect(
          find.text('WiseInvestor Research Directory (2)'),
          findsOneWidget,
        );

        await tester.tap(find.text('NIFTY Bull Call Spread Strategy'));
        await tester.pumpAndSettle();

        await tester.ensureVisible(
          find.text('Load Strategy Draft in Trade (Demo)'),
        );
        await tester.tap(find.text('Load Strategy Draft in Trade (Demo)'));
        await tester.pumpAndSettle();

        // Directory should pop cleanly and land on Trade -> Strategy Builder
        expect(find.byType(RecommendationsScreen), findsNothing);
        expect(find.text('Multi-Leg Strategy Builder'), findsOneWidget);
        expect(tester.takeException(), isNull);
      },
    );
  });

  group('Dashboard Market Snapshot & Instrument Detail Cross-Linking', () {
    testWidgets(
      'tapping NIFTY 50 on Dashboard opens InstrumentDetailScreen with related NIFTY recommendations and Markets shortcut works',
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
        expect(find.text('NIFTY Bull Call Spread Strategy'), findsOneWidget);

        await tester.pageBack();
        await tester.pumpAndSettle();

        final marketsShortcut = find.descendant(
          of: find.byType(MarketWatchlistSection),
          matching: find.text('Markets'),
        );
        await tester.ensureVisible(marketsShortcut);
        await tester.tap(marketsShortcut);
        await tester.pumpAndSettle();

        expect(find.byType(MarketsWorkspace), findsOneWidget);
        expect(find.text('Market Discovery'), findsOneWidget);
      },
    );
  });

  group('EquityTradeTicket & StrategyBuilderView Fixes', () {
    testWidgets(
      'EquityTradeTicket Change button is enabled, shows picker empty state, and clears confirmation on new handoff',
      (WidgetTester tester) async {
        const marketRepo = MockMarketRepository();
        final orderRepo = MockOrderRepository(
          clock: () => DateTime(2026, 11, 30, 15, 0),
        );
        final brokerRepo = MockBrokerRepository(
          initialAccounts: <ConnectedBrokerAccount>[
            ConnectedBrokerAccount(
              id: 'brk-1',
              brokerCode: 'ZERODHA',
              brokerName: 'Zerodha Kite',
              brokerClientId: 'DEMO-ZR-01',
              accountAlias: 'Primary Demo Account',
              status: BrokerAccountStatus.connected,
              lastAuthenticatedAt: DateTime(2026, 11, 30, 9, 0),
              lastSyncAt: DateTime(2026, 11, 30, 9, 0),
              availableDemoMargin: 250000,
            ),
          ],
        );
        addTearDown(orderRepo.dispose);
        addTearDown(brokerRepo.dispose);

        final reliance = marketRepo.findBySymbol('RELIANCE')!;
        final infy = marketRepo.findBySymbol('INFY')!;

        Widget buildTicket(MarketInstrument initial, TradeSide side) {
          return MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: EquityTradeTicket(
                  marketRepository: marketRepo,
                  orderRepository: orderRepo,
                  brokerGateway: const SimulatedBrokerGateway(),
                  brokerRepository: brokerRepo,
                  initialInstrument: initial,
                  initialSide: side,
                ),
              ),
            ),
          );
        }

        await tester.pumpWidget(buildTicket(reliance, TradeSide.buy));
        await tester.pumpAndSettle();

        // Change button must have a live callback
        final changeButton = tester.widget<AppButton>(
          find.widgetWithText(AppButton, 'Change'),
        );
        expect(changeButton.onPressed, isNotNull);

        await tester.ensureVisible(find.text('Change'));
        await tester.tap(find.text('Change'));
        await tester.pumpAndSettle();

        expect(find.text('Select Instrument'), findsOneWidget);
        await tester.enterText(find.byType(TextField).last, 'ZZZZ_NONE');
        await tester.pumpAndSettle();
        expect(find.text('No Matching Instruments'), findsOneWidget);

        await tester.tap(find.text('Cancel'));
        await tester.pumpAndSettle();

        // Submit an order to show DEMONSTRATION ORDER confirmation banner
        await tester.ensureVisible(find.text('Review Buy Order'));
        await tester.tap(find.text('Review Buy Order'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Submit Demo Order'));
        await tester.pumpAndSettle();
        expect(find.text('DEMONSTRATION ORDER'), findsOneWidget);

        // External trade handoff with new instrument clears stale confirmation banner
        await tester.pumpWidget(buildTicket(infy, TradeSide.sell));
        await tester.pumpAndSettle();
        expect(find.text('DEMONSTRATION ORDER'), findsNothing);
        expect(find.textContaining('INFY — Infosys Ltd.'), findsOneWidget);
      },
    );

    testWidgets(
      'StrategyBuilderView prefills leg limit prices and refreshes them cleanly on preset and underlying switches',
      (WidgetTester tester) async {
        final orderRepo = MockOrderRepository(
          clock: () => DateTime(2026, 11, 30, 15, 0),
        );
        const recRepo = MockRecommendationRepository();
        addTearDown(orderRepo.dispose);

        await tester.pumpWidget(
          MaterialApp(
            theme: UserTheme.light,
            home: Scaffold(
              body: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: StrategyBuilderView(
                  orderRepository: orderRepo,
                  recommendationRepository: recRepo,
                  onSelectRecommendation: (_) {},
                ),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();

        // Leg #1 (NIFTY 24200 CE) prefilled limit price should be visible as controller text
        final leg1LimitField = find
            .widgetWithText(AppTextField, 'Limit Price')
            .first;
        final initialText = tester
            .widget<AppTextField>(leg1LimitField)
            .controller
            ?.text;
        expect(initialText, isNotNull);
        expect(initialText, isNotEmpty);

        // Edit Leg #1 limit price manually
        await tester.enterText(leg1LimitField, '999.00');
        await tester.pumpAndSettle();
        expect(
          tester.widget<AppTextField>(leg1LimitField).controller?.text,
          '999.00',
        );

        // Switching preset must overwrite stale edited text with new leg's simulated premium
        await tester.ensureVisible(find.text('Bear Put Spread'));
        await tester.tap(find.text('Bear Put Spread'));
        await tester.pumpAndSettle();

        final updatedText = tester
            .widget<AppTextField>(leg1LimitField)
            .controller
            ?.text;
        expect(updatedText, isNotNull);
        expect(updatedText, isNot('999.00'));
        expect(updatedText, isNotEmpty);
      },
    );
  });

  group('Markets, Watchlist & Orders Edge States', () {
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
      'OrdersAndActivityWorkspace dialog fits 360px mobile width and activity empty state can reset filter',
      (WidgetTester tester) async {
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        tester.view.devicePixelRatio = 1.0;
        tester.view.physicalSize = const Size(360, 700);

        final now = DateTime(2026, 11, 30, 15, 0);
        final orderRepo = _NoDividendOrderRepository(clock: () => now);
        addTearDown(orderRepo.dispose);

        // Open an order details dialog on 360px mobile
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

        // Filter Account Activity by Dividend (0 items) and verify Show All Activity reset button
        final dividendFilter = find.byWidgetPredicate(
          (w) =>
              w is Semantics &&
              w.properties.label == 'Filter account activity by Dividend',
        );
        await tester.ensureVisible(dividendFilter);
        await tester.tap(dividendFilter);
        await tester.pumpAndSettle();
        expect(find.text('No Account Activity'), findsOneWidget);
        expect(find.text('Show All Activity'), findsOneWidget);

        await tester.ensureVisible(find.text('Show All Activity'));
        await tester.tap(find.text('Show All Activity'));
        await tester.pumpAndSettle();
        expect(find.text('No Account Activity'), findsNothing);
      },
    );
  });

  group('Global Responsiveness & Theme Matrix (360 / 800 / 1280)', () {
    for (final width in const <double>[360, 800, 1280]) {
      for (final isDark in const <bool>[false, true]) {
        testWidgets(
          'navigates all destinations at ${width.toInt()}px in ${isDark ? "Dark" : "Light"} theme without layout errors',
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
              // Desktop sidebar
              for (final dest in const <String>[
                'Allocation',
                'Markets',
                'Watchlist',
                'Trade',
                'Activity',
                'Account',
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
              // Tablet navigation rail
              for (final dest in const <String>[
                'Allocation',
                'Markets',
                'Watchlist',
                'Trade',
                'Activity',
                'Account',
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
              for (final dest in const <String>[
                'Markets',
                'Watchlist',
                'Trade',
              ]) {
                await tester.tap(
                  find.descendant(
                    of: find.byType(AppBottomNav),
                    matching: find.text(dest),
                  ),
                );
                await tester.pumpAndSettle();
              }
              for (final overflowDest in const <String>[
                'Allocation',
                'Activity',
                'Account',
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

            expect(tester.takeException(), isNull);
          },
        );
      }
    }
  });
}
